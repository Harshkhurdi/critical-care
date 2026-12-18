"""Compare the dashboard with actual downloaded files using isolated procurement records."""

import csv
from datetime import datetime, timedelta, timezone
from io import BytesIO, StringIO
import json

from openpyxl import load_workbook
import pytest
from sqlalchemy import text

from critical_app.auto_verify import apply_reviewed_postcodes
from critical_app.database import database_engine
from critical_app.overview import IST, read_tender_register
from critical_app.reviewed_gem_packages import puducherry_delivery
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_reviewed_postcode_adds_only_geography_to_saved_consignee():
    saved = {"address": "180001, SMGS Hospital, Shalamar Road, Jammu", "location": "Page 7", "quantity": 5,
             "item_description": "Circuit", "geography": {"status": "unknown", "pin_code": "180001"}}
    inconsistent = {**saved, "reported_state": "Punjab"}
    original = {"destinations": [saved, inconsistent], "items": [], "parser_version": "saved"}
    replayed = apply_reviewed_postcodes(original)
    destination, unresolved = replayed["destinations"]
    assert destination["geography"]["region_key"] == "jammu-and-kashmir"
    assert (destination["address"], destination["location"], destination["quantity"]) == (
        saved["address"], saved["location"], 5,
    )
    assert replayed["items"] == [] and replayed["parser_version"] == "saved"
    assert saved["geography"]["status"] == "unknown" and unresolved == inconsistent


def test_puducherry_delivery_keeps_both_reported_allocations():
    karaikal = {"location": "Page 5", "pin_code": "609602", "quantity": 3, "geography": {"status": "outside"}}
    kathirkamam = {**karaikal, "pin_code": "605009", "quantity": 4}
    heading = {"location": "Page 3", "address": "मा�ा /", "quantity": None}
    line = {"description": "Volumetric Infusion Pump (Q2)", "category": "INFUSION_PUMPS", "quantity": None}
    original = {"destinations": [karaikal, kathirkamam, heading], "items": [line]}
    corrected = puducherry_delivery(original)
    assert [(d["pin_code"], d["quantity"]) for d in corrected["destinations"]] == [("609602", 3), ("605009", 4)]
    assert corrected["items"][0]["quantity"] == 7 and original["items"][0]["quantity"] is None
    incomplete = {"destinations": [karaikal, heading]}
    assert puducherry_delivery(incomplete) is incomplete


def select_rows(overview):
    return {
        "ids": [row["key"] for row in reversed(overview["tenders"])],
        "snapshot_tokens": {row["key"]: row["snapshot_token"] for row in overview["tenders"]},
        "evaluated_at": overview["evaluated_at"],
    }


def read_exports(client, overview):
    selection = select_rows(overview)
    response = client.post("/tenders/export", json={**selection, "format": "csv"})
    assert response.status_code == 200, response.text
    csv_rows = list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))
    response = client.post("/tenders/export", json={**selection, "format": "xlsx"})
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        header, *records = list(workbook.active.values)
        excel_rows = [dict(zip(header, ("" if value is None else str(value) for value in record), strict=True))
                      for record in records]
    finally:
        workbook.close()
    assert csv_rows == excel_rows
    assert [row["Tender ID / listing reference"] for row in csv_rows] == [
        item["id"] for item in reversed(overview["tenders"])
    ]
    return {row["Tender ID / listing reference"]: row for row in csv_rows}


def test_dashboard_and_files_separate_effective_status_from_official_observation(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('test','Official source','https://example.invalid/');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,verification_at,deadline_verified,deadline)
            SELECT 'test',id,'=Notice, "quoted"','test','https://example.invalid/',state,raw,
                now()-interval '1 hour',true,now()+days*interval '1 day'
            FROM (VALUES ('expired','confirmed','open',-2),('review','review','open',-1),
                  ('cancelled','confirmed','cancelled',-1),('withdrawn','confirmed','withdrawn',2),
                  ('ended','confirmed','closed',2),('active','confirmed','open',3),
                  ('amended','confirmed','open',4),('held','confirmed','open',-2),
                  ('GEM/2026/R/101','confirmed','open',-2)) AS samples(id,state,raw,days);
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,'line','Ventilator','VENTILATORS','confirmed','Official line',url FROM tenders;
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
                SELECT id,'punjab','Verified consignee',url FROM tenders;
            INSERT INTO verification_jobs(tender_id,action,state)
                SELECT id,'verify','partial' FROM tenders WHERE official_id IN ('amended','held');
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version)
                SELECT j.id,t.id,'effective_terminal_status','withdrawn','Notice','Withdrawal',t.url,'fixture'
                FROM verification_jobs j JOIN tenders t ON t.id=j.tender_id WHERE t.official_id='amended';
            INSERT INTO verification_steps(job_id,kind,url,state)
                SELECT j.id,'related',t.url,'blocked' FROM verification_jobs j JOIN tenders t ON t.id=j.tender_id
                WHERE t.official_id='held';
        """)
    overview = client.get("/overview").json()
    files = read_exports(client, overview)
    assert overview["counts"]["active"] == overview["buckets"]["verified_active"] == 1
    assert overview["buckets"]["expired"] == 2
    assert overview["procurement_status_counts"]["withdrawn"] == 2
    assert sum(overview["procurement_status_counts"].values()) == overview["buckets"]["discovered"]
    for tender in overview["tenders"]:
        row = files[tender["id"]]
        assert row["Procurement status"] == tender["effective_procurement_status"] == tender["dimensions"]["lifecycle"]
        assert row["Verification status"] == tender["status"]
        assert row["Last observed official status"] == tender["official_status"]
        assert datetime.fromisoformat(row["Official status observed at"]) == datetime.fromisoformat(tender["checked"])
        assert datetime.fromisoformat(row["Evaluated at"]) == datetime.fromisoformat(overview["evaluated_at"])
        assert row["Title or listing label"] == "'=Notice, \"quoted\""
        if "expired" in tender["buckets"]:
            assert row["Procurement status"] == "expired"
            assert row["Last observed official status"] == "open"
            assert row["Deadline with time"].endswith("+05:30")
    assert files["review"]["Verification status"] == "review"
    assert files["active"]["Procurement status"] == "verified_active"
    assert files["cancelled"]["Procurement status"] == "cancelled"
    assert files["withdrawn"]["Procurement status"] == "withdrawn"
    assert files["ended"]["Procurement status"] == "submission_closed"
    assert files["amended"]["Procurement status"] == "withdrawn"
    gaps = client.get("/verification/gaps").json()
    assert gaps["summary"]["verified_active"] == overview["counts"]["active"]
    withdrawn = next(item for item in gaps["candidates"] if item["official_id"] == "amended")
    assert not withdrawn["verified_active"]
    assert withdrawn["procurement_status"] == "withdrawn" and withdrawn["raw_procurement_status"] == "open"
    assert files["amended"]["Last observed official status"] == "open"
    assert files["held"]["Procurement status"] == "awaiting_verification"
    assert files["held"]["Legal holds"] == "amendment_review"
    assert files["GEM/2026/R/101"]["Procurement status"] == "reverse_auction"

    with database_engine().begin() as conn:
        assert conn.scalar(text("SELECT procurement_status FROM tenders WHERE official_id='expired'")) == "open"
        conn.exec_driver_sql("UPDATE tenders SET procurement_status='cancelled' WHERE official_id='active'")
    for fmt in ("xlsx", "csv"):
        assert client.post("/tenders/export", json={**select_rows(overview), "format": fmt}).status_code == 409


def test_failed_retry_preserves_legal_hold_and_amendment_preserves_opening(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('test','Source','https://example.invalid/');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,verification_at,deadline_verified,deadline)
            SELECT 'test',sample,'Ventilator','test','https://example.invalid/notice','confirmed',
                'open',now()-interval '1 hour',true,now()+interval '4 days'
            FROM (VALUES ('held'), ('future'), ('conflicting-window')) samples(sample);
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                SELECT id,'line','Ventilator','VENTILATORS','confirmed','Official line',url FROM tenders;
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
                SELECT id,'punjab','Verified consignee',url FROM tenders;
            INSERT INTO tender_submission_windows(tender_id,source_url,observed_at,opens_at,closes_at,document_hash,evidence_location)
                SELECT id,url,now()-interval '2 hours',
                    CASE WHEN official_id='future' THEN now()+interval '1 day' ELSE now()-interval '1 day' END,
                    now()+interval '3 days',repeat('a',64),'Page 1'
                FROM tenders WHERE official_id IN ('future','conflicting-window');
            INSERT INTO verification_jobs(tender_id,action,state,finished_at)
                SELECT id,'verify','partial',now()-interval '1 hour' FROM tenders WHERE official_id IN ('held','future');
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version,observed_at)
                SELECT j.id,t.id,'amended_deadline',t.deadline::text,'Page 1','Closing date only',t.url,'fixture',now()
                FROM verification_jobs j JOIN tenders t ON t.id=j.tender_id WHERE t.official_id='future';
            INSERT INTO verification_steps(job_id,kind,url,state,code,finished_at)
                SELECT j.id,'document',t.url,'failed','IDENTITY_MISMATCH',now()-interval '1 hour'
                FROM verification_jobs j JOIN tenders t ON t.id=j.tender_id WHERE t.official_id='held';
            WITH retry AS (
                INSERT INTO verification_jobs(tender_id,action,state,finished_at)
                SELECT id,'verify','failed',now() FROM tenders WHERE official_id='held' RETURNING id,tender_id
            )
            INSERT INTO verification_steps(job_id,kind,url,state,code,finished_at)
                SELECT r.id,'document',t.url,'failed','NETWORK_ERROR',now() FROM retry r JOIN tenders t ON t.id=r.tender_id;
        """)
        assert not conn.exec_driver_sql("SELECT * FROM active_tenders").all()
        assert conn.scalar(text("SELECT code FROM unresolved_verification_legal_stages")) == "IDENTITY_MISMATCH"
        assert conn.scalar(text("SELECT count(*) FROM upcoming_tenders")) == 1
    report = client.get("/overview").json()
    rows = {item["id"]: item for item in report["tenders"]}
    assert rows["held"]["effective_procurement_status"] == "awaiting_verification"
    assert rows["held"]["dimensions"]["legal"] == "evidence_review"
    assert rows["future"]["effective_procurement_status"] == "verified_upcoming"
    assert rows["conflicting-window"]["effective_procurement_status"] != "verified_active"
    gaps = {item["official_id"]: item for item in client.get("/verification/gaps").json()["candidates"]}
    assert gaps["conflicting-window"]["deadline_precision"] == "conflicting"
    assert gaps["conflicting-window"]["deadline"] is None


def test_exact_close_and_date_only_boundaries_are_evaluated_in_india(test_schema):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('test','Official source','https://example.invalid/');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,verification_at,deadline_verified,deadline,deadline_date)
            VALUES ('test','date','Date','test','https://example.invalid/','review','open',
                    '2026-12-12 10:00+05:30',false,NULL,'2026-12-12'),
                   ('test','exact','Exact','test','https://example.invalid/','review','open',
                    '2026-12-12 10:00+05:30',true,'2026-12-12 17:00+05:30','2026-12-12');
        """)
        def status(at):
            return {item.id: item.effective_procurement_status for item in read_tender_register(conn, at)}

        close = datetime(2026, 12, 12, 17, tzinfo=IST).astimezone(timezone.utc)
        midnight = datetime(2026, 12, 13, tzinfo=IST).astimezone(timezone.utc)
        assert status(close - timedelta(microseconds=1))["exact"] == "likely_active"
        assert status(close)["exact"] == "expired"
        assert status(midnight - timedelta(microseconds=1))["date"] == "likely_active"
        assert status(midnight)["date"] == "expired"
        with pytest.raises(ValueError, match="timezone-aware"):
            read_tender_register(conn, close.replace(tzinfo=None))


def test_mixed_equipment_delivery_and_multiple_consignees_match_only_linked_lines(test_schema, client):
    migrate()
    digest = "b" * 64
    url = "https://example.invalid/original"

    def delivery(item, region, row, quantity):
        return {
            "item_description": item, "address": f"Store {row}", "location": "Page 3", "row": row,
            "quantity": quantity, "quantity_unit": "units",
            "geography": {"status": "verified" if region else "outside", "region_key": region},
        }

    findings = {
        "items": [{"description": "Ventilator"}, {"description": "Defibrillator"}, {"description": "Mattress"}],
        "destinations": [delivery("Ventilator", None, 1, 5), delivery("Mattress", "punjab", 2, 7)],
    }
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('test','Official source','https://example.invalid/')")
        tender_id = conn.execute(text("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,deadline,deadline_verified,verification_at)
            VALUES ('test','mixed','Mixed equipment','test',:url,'confirmed','open',now()+interval '1 day',true,now())
            RETURNING id
        """), {"url": url}).scalar_one()
        params = {"id": tender_id, "url": url, "digest": digest, "findings": json.dumps(findings)}
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,'pdf',100,CAST(:findings AS jsonb))
        """), params)
        conn.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES(:id,:digest,'notice.pdf',:url,'official_retrieval')
        """), params)
        conn.execute(text("""
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,automatically_verified)
            SELECT :id,key,'Printed consignee',:url,true FROM regions WHERE key IN ('punjab','haryana')
        """), params)
        conn.execute(text("""
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,
                evidence,evidence_url,quantity,quantity_unit)
            SELECT :id,'doc:' || :digest || ':' || n,description,key,'confirmed','Schedule',:url,quantity,'units'
            FROM (VALUES ('0','Ventilator','VENTILATORS',5),('1','Defibrillator','DEFIBRILLATORS',10))
                AS lines(n,description,key,quantity)
        """), params)
    overview = client.get("/overview").json()
    assert overview["confirmed_equipment"] == 1
    assert overview["target_region_confirmed"] == overview["counts"]["active"] == 0
    row = overview["tenders"][0]
    assert not row["target_region_confirmed"] and not row["verified_equipment_regions"]
    assert row["region"] is None and row["region_keys"] == []
    assert row["recorded_region"] == "Punjab, Haryana"
    exported = read_exports(client, overview)["mixed"]
    assert exported["Confirmed target delivery"] == "No" and not exported["Delivery region"]
    assert not exported["Regional quantities by equipment"]

    findings["destinations"].extend([
        delivery("Defibrillator", "punjab", 3, 2), delivery("Defibrillator", "punjab", 4, 1),
        delivery("Defibrillator", "haryana", 5, 7),
    ])
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE document_files SET findings=CAST(:findings AS jsonb) WHERE digest=:digest"),
                     {"findings": json.dumps(findings), "digest": digest})
    overview = client.get("/overview").json()
    assert overview["target_region_confirmed"] == overview["counts"]["active"] == 1
    categories = {item["key"]: item for item in overview["categories"]}
    assert categories["VENTILATORS"]["target_region_confirmed"] == categories["VENTILATORS"]["active"] == 0
    assert categories["DEFIBRILLATORS"]["target_region_confirmed"] == categories["DEFIBRILLATORS"]["active"] == 1
    row = overview["tenders"][0]
    assert row["verified_equipment_regions"] == {"DEFIBRILLATORS": ["haryana", "punjab"]}
    assert row["regional_quantities"] == [
        {"category_key": "DEFIBRILLATORS", "unit": "units", "item": "Defibrillator", "by_region": {"haryana": 7, "punjab": 3}}
    ]
    evidence = client.get(f"/tenders/{tender_id}/evidence").json()["regional_quantities"]
    assert evidence[0]["by_region"] == {}
    assert evidence[1]["by_region"] == row["regional_quantities"][0]["by_region"]
    exported = read_exports(client, overview)["mixed"]
    assert exported["Confirmed target delivery"] == "Yes"
    assert exported["Equipment and verified delivery regions"] == "DEFIBRILLATORS → haryana, punjab"
    assert "punjab = 3 units" in exported["Regional quantities by equipment"]
    assert "haryana = 7 units" in exported["Regional quantities by equipment"]
    assert "Ventilator" not in exported["Regional quantities by equipment"]
