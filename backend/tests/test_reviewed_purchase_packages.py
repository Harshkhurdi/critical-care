from io import BytesIO
from json import dumps

from sqlalchemy import text
from openpyxl import load_workbook

from critical_app.database import database_engine
from critical_app.reviewed_purchase_packages import (
    VIJAYPUR_ITEM, VIJAYPUR_ORIGINAL, VIJAYPUR_REFERENCE, VIJAYPUR_SPECIFICATION, VIJAYPUR_SPEC_URLS,
    vijaypur_purchase, without_package_binding,
)
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_vijaypur_requires_both_official_specifications_and_keeps_central_stations_separate():
    address = "181134, All India Institute Of Medical Science, Vijaypur, Jammu"
    row = {"row": 1, "location": "Page 6", "quantity": 21, "delivery_days": 90,
           "pin_code": "181134", "address": address, "excerpt": address}
    findings = {"items": [], "destinations": [row, {**row, "location": "Page 7", "quantity": 3}]}
    context = {"reference": VIJAYPUR_REFERENCE, "original_digest": VIJAYPUR_ORIGINAL}
    urls = dict.fromkeys(VIJAYPUR_SPEC_URLS, VIJAYPUR_SPECIFICATION)
    assert vijaypur_purchase(findings, **context, specifications={VIJAYPUR_SPEC_URLS[0]: VIJAYPUR_SPECIFICATION}) is None
    assert vijaypur_purchase(findings, **{**context, "original_digest": "1" * 64}, specifications=urls) is None
    result = vijaypur_purchase(findings, **context, specifications=urls)
    assert result["items"][0]["quantity"] == 21
    assert result["destinations"][0]["item_description"] == VIJAYPUR_ITEM
    assert "item_description" not in result["destinations"][1]
    assert findings["items"] == []
    assert without_package_binding(result) == findings
    assert vijaypur_purchase(without_package_binding(result), **context, specifications={}) is None


def test_auction_and_gte_only_evidence_cannot_enter_ordinary_active_register(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES
                ('gem','GeM','https://bidplus.gem.gov.in/all-bids'),
                ('gem-global','GeM Global','https://bidplus-global.gem.gov.in/');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,deadline,deadline_verified,verification_at) VALUES
                ('test:auction','GEM/2026/R/775309','Auction','gem',
                 'https://bidplus.gem.gov.in/showradocumentPdf/10202852','confirmed','open',now()+interval '2 days',true,now()),
                ('test:global','GEM/2026/B/7942368','GTE','gem-global',
                 'https://bidplus-global.gem.gov.in/showbidDocument/9784325/AugQ326/3','confirmed','open',now()+interval '2 days',true,now()),
                ('test:standard','GEM/2026/B/9999999','Standard bid','gem',
                 'https://bidplus.gem.gov.in/showbidDocument/9999999','confirmed','open',now()+interval '2 days',true,now());
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,'official','C-arm imaging system','C_ARM','confirmed','Printed purchase line',url FROM tenders;
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
                SELECT id,'punjab','Official printed consignee',url FROM tenders;
        """)
        assert conn.execute(text("SELECT official_id FROM active_tenders")).scalars().all() == ["GEM/2026/B/9999999"]
        job = conn.scalar(text("""
            INSERT INTO verification_jobs(tender_id,action,state)
            SELECT id,'recheck_status','partial' FROM tenders WHERE source_key='gem-global' RETURNING id
        """))
        params = {"job": job, "url": "https://bidplus.gem.gov.in/all-bids"}
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,state) VALUES (:job,'gem_status',:url,'partial');
        """), params)
        conn.execute(text("""
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version,observed_at)
            SELECT :job,id,'ongoing_listing',official_id,'Official result','Same ID',:url,'test',now()
            FROM tenders WHERE source_key='gem-global'
        """), params)
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 1
        conn.execute(text("UPDATE verification_steps SET state='complete' WHERE job_id=:job"), params)
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 1
        conn.execute(text("""
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version,observed_at)
            SELECT :job,id,'gem_corrigendum_result','none','Official corrigenda','No corrigendum',:url,'test',now()
            FROM tenders WHERE source_key='gem-global'
        """), params)
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 2
        conn.exec_driver_sql("""
            INSERT INTO verification_jobs(tender_id,action,state)
                SELECT id,'verify','queued' FROM tenders WHERE identity_namespace='test:standard';
            INSERT INTO verification_jobs(tender_id,action,state)
                SELECT id,'recheck_status','queued' FROM tenders WHERE identity_namespace='test:standard'
                ON CONFLICT DO NOTHING;
        """)
        assert conn.scalar(text("SELECT count(*) FROM verification_jobs WHERE state='queued'")) == 1
        held = conn.scalar(text("SELECT id FROM tenders WHERE source_key='gem-global'"))
        conn.execute(text("""
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version,observed_at)
            VALUES (:job,:id,'gte_listed_end','2027-01-01 12:00 IST','Official result',
                'Conflicting clock','https://bidplus-global.gem.gov.in/','test',now()-interval '8 days')
        """), {"job": job, "id": held})
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 1
    overview = client.get("/overview").json()
    row = next(item for item in overview["tenders"] if item["key"] == str(held))
    assert row["deadline"] is None and row["deadline_verification"] == "conflicting"
    assert row["original_closing_under_review"] and row["gte_reported_closing"]
    gap = next(item for item in client.get("/verification/gaps").json()["candidates"] if item["key"] == str(held))
    assert gap["contradictory_evidence"] and "consistent_evidence" in gap["missing_active_requirements"]
    export = client.post("/tenders/export", json={"ids": [str(held)]})
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.content), read_only=True)
    header, tender = list(workbook.active.values)
    assert tender[header.index("Deadline with time")] is None
    assert tender[header.index("GTE listing closing time")] == "2027-01-01 12:00 IST"
    with database_engine().begin() as conn:
        conn.execute(text("""
            UPDATE tenders SET deadline=now()-interval '1 day'
            WHERE id=:id
        """), {"id": held})
    row = next(item for item in client.get("/overview").json()["tenders"] if item["key"] == str(held))
    assert row["status"] == "unverified" and "expired" not in row["buckets"]
    with database_engine().begin() as conn:
        conn.execute(text("""
            UPDATE tenders SET deadline=NULL, deadline_verified=false, deadline_date=DATE '2027-01-02'
            WHERE id=:id
        """), {"id": held})
    overview = client.get("/overview").json()
    row = next(item for item in overview["tenders"] if item["key"] == str(held))
    assert row["deadline"] is None and row["deadline_date"] is None
    assert row["original_closing_under_review"] == "2027-01-02"


def test_cached_purchase_package_needs_both_linked_parent_associations(test_schema):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,deadline,deadline_verified,verification_at)
                VALUES ('test:package','GEM/2026/B/8249367','Monitor package','gem',
                 'https://bidplus.gem.gov.in/showbidDocument/10137208','confirmed','open',now()+interval '2 days',true,now());
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,automatically_verified)
                SELECT id,'jammu-and-kashmir','Official printed consignee',url,true FROM tenders;
            INSERT INTO scan_hosts(host) VALUES ('mkp.gem.gov.in');
        """)
        specification_map = dict.fromkeys(VIJAYPUR_SPEC_URLS, VIJAYPUR_SPECIFICATION)
        findings = {"items": [{"description": VIJAYPUR_ITEM}], "destinations": [{"item_description": VIJAYPUR_ITEM,
                    "geography": {"status": "verified", "region_key": "jammu-and-kashmir"}}],
                    "matched_purchase_specifications": specification_map}
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES (:original,'pdf',17,CAST(:findings AS jsonb)),(:specification,'pdf',17,'{}');
        """), {"original": VIJAYPUR_ORIGINAL, "findings": dumps(findings), "specification": VIJAYPUR_SPECIFICATION})
        original = conn.scalar(text("""
            INSERT INTO tender_documents(tender_id,digest,source_url,filename,provenance)
                SELECT id,:digest,url,'original.pdf','official_retrieval' FROM tenders RETURNING id
        """), {"digest": VIJAYPUR_ORIGINAL})
        conn.execute(text("""
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,:key,:item,'PATIENT_MONITORS','confirmed','Printed monitoring package',url FROM tenders
        """), {"key": f"doc:{VIJAYPUR_ORIGINAL}:0", "item": VIJAYPUR_ITEM})
        for url, digest in specification_map.items():
            conn.execute(text("""
                INSERT INTO tender_documents(tender_id,digest,source_url,filename,provenance)
                    SELECT id,:digest,:url,'specification.pdf','official_retrieval' FROM tenders
            """), {"digest": digest, "url": url})
            attachment = conn.scalar(text("""
                INSERT INTO attachment_inspections(url,host,kind,role,priority,state,access_requirement,digest)
                VALUES (:url,'mkp.gem.gov.in','pdf','product_specification',0,'manual','public_robots_required',:digest)
                RETURNING id
            """), {"url": url, "digest": digest})
            conn.execute(text("""
                INSERT INTO attachment_parents(attachment_id,parent_document_id,page_number,priority)
                VALUES (:attachment,:original,6,0)
            """), {"attachment": attachment, "original": original})
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 1
        conn.execute(text("DELETE FROM attachment_parents WHERE attachment_id=:id"), {"id": attachment})
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 0
