from datetime import timedelta

from sqlalchemy import text

from critical_app.database import database_engine
from critical_app.document_extract import extract_document
from critical_app.submission_windows import record_submission_window
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_original_submission_start_is_distinct_from_bid_opening():
    findings = extract_document(b"<h1>Bid Details</h1><p>Bid Start Date / Time: 04-12-2026 17:30:00</p>"
                                b"<p>Bid End Date/Time: 17-12-2026 12:00:00</p>"
                                b"<p>Bid Opening Date: 17-12-2026 12:30:00</p>", "html")
    assert findings["fields"]["submission_start"]["value"] == "04-12-2026 17:30:00"
    assert findings["fields"]["submission_deadline"]["value"] == "17-12-2026 12:00:00"
    assert findings["fields"]["bid_opening"]["value"] == "17-12-2026 12:30:00"


def test_window_requires_same_tender_and_fresh_status_after_submissions_open(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('hp-etenders','HP eTenders','https://hptenders.gov.in/nicgep/app')")
        tender = conn.execute(text("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,deadline,deadline_verified,verification_at)
            VALUES('hp-etenders:test','2026_GMCC_148679_1','C-arm supply','hp-etenders',
                   'https://hptenders.gov.in/nicgep/app','review','open',now()+interval '2 days',true,now()-interval '2 hours')
            RETURNING *
        """)).mappings().one()
        dates = dict(observed_at=conn.scalar(text("SELECT now()")), closes_at=tender["deadline"])
        dates["opens_at"] = dates["observed_at"] + timedelta(days=1)
        fn = lambda reference: record_submission_window(conn, tender, reference=reference, source_url=tender["url"],
                                                         digest="a"*64, location="Critical Dates", **dates)
        assert not fn("2026_GMCC_148679_2")
        assert fn(tender["official_id"])
        assert fn(tender["official_id"])
        assert conn.scalar(text("SELECT count(*) FROM tender_submission_windows")) == 1
    data = client.get("/overview").json()
    assert data["buckets"]["published_upcoming"] == 1
    assert data["buckets"]["deadline_unknown"] == 0
    assert data["tenders"][0]["deadline_verification"] == "exact"
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE tenders SET deadline_verified=false, deadline=NULL"))
    data = client.get("/overview").json()
    assert data["buckets"]["published_upcoming"] == 1
    assert data["buckets"]["deadline_unknown"] == 0
    assert data["tenders"][0]["deadline_verification"] == "published_window"
    assert data["buckets"]["verified_upcoming"] == data["buckets"]["verified_active"] == 0
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE tenders SET deadline_verified=true, deadline=:deadline"),
                     {"deadline": dates["closes_at"]})
        conn.exec_driver_sql("""
            UPDATE tenders SET review_state='confirmed',procurement_status='unknown';
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,'exact','C-arm imaging systems','C_ARM','confirmed','Official line',url FROM tenders;
            INSERT INTO tender_regions(tender_id, region_key, evidence, evidence_url)
                SELECT id,'himachal-pradesh','Sourced consignee',url FROM tenders;
        """)
    data = client.get("/overview").json()
    assert data["buckets"]["published_upcoming"] == 1 and data["buckets"]["verified_upcoming"] == 0
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenders SET procurement_status='open'")
    data = client.get("/overview").json()
    assert data["buckets"]["verified_upcoming"] == 1 and data["buckets"]["verified_active"] == 0
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tender_submission_windows SET opens_at=now()-interval '1 hour'")
    data = client.get("/overview").json()
    assert data["buckets"]["verified_upcoming"] == data["buckets"]["verified_active"] == 0
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()")
    data = client.get("/overview").json()
    assert data["buckets"]["verified_upcoming"] == 0 and data["buckets"]["verified_active"] == 1
