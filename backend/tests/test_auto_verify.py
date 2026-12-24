from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json

import pymupdf
import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app.auto_verify_sources import document_route, indian_deadline
from critical_app.adapters.bilaspur import CPPP as BILASPUR_CPPP
from critical_app.adapters.gem_corrigenda import AmendmentLookupError
from critical_app.adapters.types import FetchError
from critical_app.database import database_engine
from critical_app.document_extract import extract_document, extract_sections
from tests.test_foundation import client, migrate, test_schema

BASE="https://aiimsbilaspur.edu.in/sites/default/files/"
GEM="https://bidplus.gem.gov.in/showbidDocument/12345"
REF="GEM/2026/B/8049724"
BID=BASE+"example%20bid.pdf"
LIST="https://aiimsbilaspur.edu.in/index.php/procurement/tender/gem"


@pytest.mark.parametrize("url",[
    "http://aiimsbilaspur.edu.in/sites/default/files/a.pdf", "https://aiimsbilaspur.edu.in.evil.invalid/sites/default/files/a.pdf",
    BASE+"%2e%2e/private.pdf", BASE+"%252e%252e/private.pdf",BASE+"a.pdf?url=evil",BASE+"%00notice.pdf",
    "https://bidplus.gem.gov.in/showbidDocument/../action", "https://aiimsjammu.edu.in/a.pdf",
    "https://user@bidplus.gem.gov.in/showbidDocument/123","https://127.0.0.1/sites/default/files/a.pdf",
])
def test_exact_document_route(url):
    assert document_route(url) is None


def test_bilaspur_document_regression():
    path=Path(__file__).resolve().parents[2]/".runtime/bilaspur-syringe-evidence.pdf"
    if not path.is_file():
        pytest.skip("The optional retained official regression original is unavailable.")
    findings=extract_document(path.read_bytes(),"pdf")
    assert [(i["category"],i["quantity"]) for i in findings["items"]]==[("INFUSION_PUMPS",43)]
    assert findings["fields"]["bid_reference"]["value"]==REF
    assert indian_deadline(findings["fields"]["submission_deadline"]["value"])[1].isoformat()=="2026-10-24T17:00:00+05:30"
    assert findings["destinations"][0]["location"]=="Page 6"


def test_mixed_total_and_suggestions_never_assigned_to_one_device():
    result=extract_sections([("Page 1","Total Quantity\n43\nItem Category: Syringe Pump\nItem Category: Oxygen Mask\n"
        "Searched strings in GeMARPTS\nItem Category: C-Arm\nConsignee Address: Punjab")],[])
    assert [item["category"] for item in result["items"]]==["INFUSION_PUMPS"]
    assert result["items"][0]["quantity"] is None
    assert indian_deadline("24-10-2026")[1] is None


def test_confirmed_rishikesh_item_label_and_delivery_address():
    result=extract_sections([("Page 1","Item Category\nC Arm Fluoroscope X - Ray Machine (V2) (Q2)")],[])
    assert [item["category"] for item in result["items"]] == ["C_ARM"]
    from critical_app.auto_verify_sources import delivery_region
    assert delivery_region("249203 Central Store, AIIMS Rishikesh, Virbhadra Road") == "uttarakhand"
    assert delivery_region("249203 Rishikesh Road, local branch") is None


def pdf(lines):
    with pymupdf.open() as document:
        page=document.new_page()
        page.insert_text((35,40),"\n".join(lines))
        return document.tobytes()


def seed(source="aiims-bilaspur",url=BID):
    with database_engine().begin() as conn:
        conn.execute(text("INSERT INTO sources(key,name,url) VALUES(:s,:s,:url)"),
                     {"s":source,"url":"https://aiimsbilaspur.edu.in"})
        tid=conn.scalar(text("""INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES (:s,:ref,'Test candidate',:s,:url) RETURNING id"""),{"s":source,"ref":REF,"url":url})
        notice={"key":"known","reference":REF,"url":url,"linked_notices":[]}
        conn.execute(text("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES (:s,:listing,'known',CAST(:payload AS jsonb),'entry',:id)"""),
            {"s":source,"listing":LIST if source=="aiims-bilaspur" else worker.gem.LISTING,
             "payload":json.dumps(notice),"id":tid})
        return tid


def test_verify_all_counts_and_queues_only_safe_backlog(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.execute(text("INSERT INTO sources(key,name,url) VALUES('gem','GeM',:url)"), {"url": worker.gem.LISTING})

        def tender(suffix, *, url=GEM):
            return conn.scalar(text("""
                INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
                VALUES ('gem',:ref,'Verification fixture','gem',:url) RETURNING id
            """), {"ref": f"GEM/2026/B/90000{suffix}", "url": url})

        def job(tid, state="partial", code="TIMEOUT"):
            return conn.scalar(text("""
                INSERT INTO verification_jobs(tender_id,action,state,error_code,finished_at)
                VALUES (:id,'verify',:state,:code,now()) RETURNING id
            """), {"id": tid, "state": state, "code": code})

        def step(job_id, kind="gem_status", url=worker.gem.LISTING, state="failed", code="TIMEOUT"):
            conn.execute(text("""
                INSERT INTO verification_steps(job_id,kind,url,state,code)
                VALUES (:job,:kind,:url,:state,:code)
            """), {"job": job_id, "kind": kind, "url": url, "state": state, "code": code})

        stranded = tender(1)
        retry = tender(2)
        prior = job(retry)
        step(prior)
        step(prior, "document", GEM, "complete", None)
        step(prior, "ra_status")
        job(tender(3), "complete", None)
        expired = tender(4)
        conn.execute(text("UPDATE tenders SET deadline_date=current_date-1 WHERE id=:id"), {"id": expired})
        pending = tender(5)
        conn.execute(text("INSERT INTO verification_jobs(tender_id,action) VALUES (:id,'verify')"), {"id": pending})
        held = tender(6)
        step(job(held))
        job(held, "blocked", "CAPTCHA_REQUIRED")
        conn.execute(text("INSERT INTO verification_listing_changes VALUES (:id,clock_timestamp())"), {"id": held})
        mixed = tender(7)
        protected_original = "https://bidplus-global.gem.gov.in/showbidDocument/12345/DecQ426/0"
        prior = job(mixed, "partial", "AUTH_REQUIRED")
        step(prior, "document", protected_original, "blocked", "AUTH_REQUIRED")
        step(prior)
        step(prior, "gte_status", worker.GTE_LISTING)
        conn.execute(text("""
            INSERT INTO scan_hosts(host,block_code) VALUES ('bidplus-global.gem.gov.in','AUTH_REQUIRED')
        """))
        exhausted = tender(8)
        for _ in range(3):
            step(job(exhausted))
        legal = tender(9)
        step(job(legal), "related", BID, "blocked", "MATERIAL_AMENDMENT_REVIEW")
        tender(10, url=BID)
        conn.execute(text("INSERT INTO scan_hosts(host,block_code) VALUES ('aiimsbilaspur.edu.in','ROBOTS_DISALLOWED')"))
        outside = tender(11)
        prior = job(outside)
        step(prior)
        conn.execute(text("""
            INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version)
            VALUES (:job,:id,'delivery_outside','Kerala','Page 1','Delivered to Kerala',:url,'test')
        """), {"job": prior, "id": outside, "url": GEM})

    result = client.get("/verification/jobs", params={"tender_id": str(mixed)})
    assert result.status_code == 200, result.text
    assert {stage["kind"]: (stage["reason"], stage["retry_eligible"])
            for stage in result.json()["recovery_stages"]} == {
        "document": ("AUTH_REQUIRED", False),
        "gem_status": ("TRANSIENT_FAILURE", True),
        "gte_status": ("AUTH_REQUIRED", False),
    }

    result = client.get("/verification/jobs", params={"limit": 1})
    assert result.status_code == 200, result.text
    assert result.json()["summary"] == {"eligible": 3, "pending": 1, "running": 0}
    result = client.post("/verification/jobs", json={"action": "verify_eligible", "limit": 1})
    assert result.status_code == 200, result.text
    assert result.json() == {"eligible": 3, "queued": 1}

    with database_engine().begin() as conn:
        assert worker.reconcile_unverified_candidates(conn) == {"eligible": 2, "queued": 2}
        assert worker.reconcile_unverified_candidates(conn) == {"eligible": 0, "queued": 0}
        queued = conn.execute(text("""
            SELECT j.tender_id,j.action,j.initialized,s.kind,s.url
            FROM verification_jobs j LEFT JOIN verification_steps s ON s.job_id=j.id WHERE j.state='queued'
        """)).all()
        assert set(queued) == {
            (pending, "verify", False, None, None),
            (stranded, "verify", False, None, None),
            (retry, "retry_failures", True, "gem_status", worker.gem.LISTING),
            (mixed, "retry_failures", True, "gem_status", worker.gem.LISTING),
        }
    assert client.get("/verification/jobs").json()["summary"] == {"eligible": 0, "pending": 4, "running": 0}
    assert client.post("/verification/jobs", json={"action": "retry_failures"}).json() == {"eligible": 0, "queued": 0}
    assert client.post("/verification/jobs", json={
        "action": "retry_failures", "tender_id": str(held),
    }).json() == {"eligible": 1, "queued": 1}
    with database_engine().connect() as conn:
        assert conn.execute(text("""
            SELECT s.kind,s.url FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE j.tender_id=:id AND j.state='queued'
        """), {"id": held}).all() == [("gem_status", worker.gem.LISTING)]


def run_to_finish(tid):
    for _ in range(24):
        with database_engine().begin() as conn:
            conn.execute(text("UPDATE scan_hosts SET next_allowed=NULL WHERE block_code IS NULL"))
            conn.execute(text("UPDATE verification_jobs SET not_before=clock_timestamp() WHERE tender_id=:id"),{"id":tid})
        if not worker.run_one_verification():
            return
    pytest.fail("Verification failed to settle within the stage bound.")


def test_job_persists_original_and_consignee_and_blocks_uncertain_status(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    with database_engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            SELECT source_key,:sibling,observation_key,
                payload || '{"listed_end_date":"2099-10-24"}'::jsonb,'sibling',tender_id
            FROM source_observations WHERE tender_id=:id AND listing_url=:challenged
        """), {"sibling": BILASPUR_CPPP, "id": tid, "challenged": LIST})
    body=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Consignee Address: Test Hospital, Punjab",
              "Closing Date: 24-10-2099","Organisation Name: Test buyer"])
    monkeypatch.setattr(worker,"retrieve_document",lambda url:(body,"pdf"))
    listing_calls = []

    def fetch_listing(kind, url, reference):
        assert (kind, reference) == ("bilaspur_listing", REF)
        listing_calls.append(url)
        if url == LIST:
            raise FetchError("CAPTCHA_REQUIRED", "Official form requested a CAPTCHA.")
        assert url == BILASPUR_CPPP
        return [{"reference": REF, "url": BID, "listed_end_date": "2099-10-24", "linked_notices": []}], "a" * 64

    monkeypatch.setattr(worker,"fetch_listing",fetch_listing)
    request=worker.VerificationRequest(tender_id=tid,action="verify")
    assert worker.enqueue(request)=={"eligible":1,"queued":1}
    assert worker.enqueue(request)["queued"]==0
    run_to_finish(tid)
    assert listing_calls == [LIST, BILASPUR_CPPP]
    with database_engine().connect() as conn:
        row=conn.execute(text("SELECT * FROM tenders WHERE id=:id"),{"id":tid}).mappings().one()
        assert str(row["deadline_date"])=="2099-10-24" and row["deadline"] is None
        assert row["procurement_status"]=="unknown" and row["verification_at"] is None
        assert row["buyer"]=="Test buyer" and row["review_state"]=="confirmed"
        assert conn.exec_driver_sql("SELECT region_key FROM tender_regions").scalar_one()=="punjab"
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0
        assert conn.exec_driver_sql("SELECT state FROM verification_jobs").scalar_one()=="partial"
        assert conn.exec_driver_sql("SELECT host,block_code FROM scan_hosts").one() == ("aiimsbilaspur.edu.in", None)
        assert conn.exec_driver_sql("""
            SELECT host,source_key,page_key,url,method,block_code,
                cleared_at IS NULL AND cooldown_until > clock_timestamp() AS active
            FROM portal_listing_holds
        """).all() == [
            ("aiimsbilaspur.edu.in", "aiims-bilaspur", "verification:bilaspur_listing", LIST, "GET",
             "CAPTCHA_REQUIRED", True),
        ]
        assert set(conn.exec_driver_sql("""
            SELECT url,state,code FROM verification_steps WHERE kind='bilaspur_listing'
        """).all()) == {(LIST, "blocked", "CAPTCHA_REQUIRED"), (BILASPUR_CPPP, "complete", None)}
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_evidence").scalar_one()>=5
        assert conn.exec_driver_sql("SELECT provenance FROM tender_documents").scalar_one()=="official_retrieval"
    assert worker.enqueue(worker.VerificationRequest(tender_id=tid,action="retry_failures")) == {
        "eligible": 0, "queued": 0,
    }
    monkeypatch.setattr(worker,"retrieve_document",lambda _:pytest.fail("Re-downloaded completed original"))
    assert worker.enqueue(worker.VerificationRequest(tender_id=tid,action="retry_incomplete")) == {
        "eligible": 1, "queued": 1,
    }
    run_to_finish(tid)
    assert listing_calls == [LIST, BILASPUR_CPPP]
    with database_engine().connect() as conn:
        assert conn.execute(text("""
            SELECT s.state,s.code,s.measured_attempts
            FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE j.action='retry_incomplete' AND s.url=:url
        """), {"url": LIST}).one() == ("blocked", "CAPTCHA_REQUIRED", 0)
    assert (tmp_path/"documents"/sha256(body).hexdigest()[:2]/sha256(body).hexdigest()).read_bytes()==body


def test_newer_amendment_and_manual_priority(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    related=BASE+"Corrigendum.pdf"
    original=pdf(["Bid Number: "+REF,"Item Category: ICU Ventilator","Bid End Date/Time: 29-11-2026 13:30"])
    amendment=pdf(["Bid Number: "+REF,"Corrigendum Date: 20-11-2026","Revised Bid End Date/Time: 02-12-2026 16:30"])
    monkeypatch.setattr(worker,"retrieve_document",lambda url: (original if url==BID else amendment,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([{"reference":REF,"key":"known","url":BID,
        "listed_extension_date":"2026-12-02",
        "linked_notices":[{"label":"Related notice","url":related}]}],"d"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().begin() as conn:
        assert str(conn.exec_driver_sql("SELECT deadline_date FROM tenders").scalar_one())=="2026-12-02"
        assert conn.exec_driver_sql("SELECT auto_verification_conflict FROM tenders").scalar_one() is False
        assert conn.exec_driver_sql("SELECT count(*) FROM tender_items WHERE classification='confirmed'").scalar_one()==1
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_evidence WHERE field='deadline_extended'").scalar_one()==1
        assert {"original_deadline","amended_deadline"}<=set(conn.exec_driver_sql("SELECT field FROM verification_evidence").scalars())
        conn.exec_driver_sql("""UPDATE tenders SET procurement_status='withdrawn',deadline=NULL,deadline_verified=false;
            INSERT INTO tender_verifications(tender_id,status,source_url,notes) SELECT id,'withdrawn',url,'Official review' FROM tenders;""")
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status,deadline FROM tenders").one()==("withdrawn",None)


def test_current_gem_requires_document_and_exact_current_filtered_status(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed("gem",GEM)
    body=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Consignee Address: Hospital, Punjab",
              "Closing Date: 01-12-2099 17:00:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (body,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([{"reference":REF,"url":GEM,
        "source_end_timestamp":"2099-12-01T17:00:00Z"}],"a"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==1
        job = conn.exec_driver_sql("SELECT state,reason FROM verification_jobs").one()
        assert job.state=="partial" and "amendment coverage" in job.reason
    def blocked_amendment(*args):
        raise AmendmentLookupError(FetchError("RATE_LIMITED","Portal asked to wait.",retry_after_seconds=10),
                                   worker.gem.LISTING,"c"*64)
    monkeypatch.setattr(worker,"fetch_listing",blocked_amendment)
    with database_engine().begin() as conn:
        conn.exec_driver_sql("TRUNCATE verification_source_cache")
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="recheck_corrigenda"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0
        assert conn.exec_driver_sql("SELECT value FROM verification_evidence WHERE field='gem_corrigendum_pending'").scalar_one()=="Unresolved"
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([],"b"*64))
    with database_engine().begin() as conn:
        conn.exec_driver_sql("TRUNCATE verification_source_cache")
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="recheck_status"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0
        assert conn.exec_driver_sql("SELECT procurement_status FROM tenders").scalar_one()=="unknown"


def test_corrigendum_rechecks_the_new_deadline_before_restoring_open(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    related=BASE+"corrigendum.pdf"
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids')")
        conn.execute(text("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES ('gem',:listing,'gem',CAST(:payload AS jsonb),'gem-observation',:id)"""),
            {"listing":worker.gem.LISTING,"payload":json.dumps({"reference":REF,"url":GEM}),"id":tid})
        conn.execute(text("""UPDATE tenders SET procurement_status='open',deadline='2099-12-01 17:00:00+05:30',
            deadline_date='2099-12-01',deadline_verified=true,verification_at=now() WHERE id=:id"""),{"id":tid})
    changed=pdf(["Bid Number: "+REF,"Corrigendum Date: 20-11-2020","Revised Submission Deadline: 03-12-2099 10:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda url: (changed,"pdf") if url==related else pytest.fail(url))
    def status(kind, *_):
        if kind == "bilaspur_listing":
            return [{"reference":REF,"url":BID,"listed_extension_date":"2099-12-03",
                     "linked_notices":[{"url":related}]}],"b"*64
        with database_engine().connect() as conn:
            assert conn.exec_driver_sql("SELECT procurement_status FROM tenders").scalar_one()=="unknown"
        return [{"reference":REF,"url":GEM,"source_end_timestamp":"2099-12-03T10:00:00Z"}],"a"*64
    monkeypatch.setattr(worker,"fetch_listing",status)
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="recheck_corrigenda"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status,auto_verification_conflict FROM tenders").one()==("open",False)
        assert str(conn.exec_driver_sql("SELECT deadline_date FROM tenders").scalar_one())=="2099-12-03"


def test_live_gem_amendment_can_corroborate_a_revised_submission_time(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed("gem",GEM)
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('aiims-bilaspur','Bilaspur','https://aiimsbilaspur.edu.in')")
        conn.execute(text("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES ('aiims-bilaspur',:listing,'mirror',CAST(:payload AS jsonb),'mirror-old',:id)"""),
            {"listing":LIST,"payload":json.dumps({"reference":REF,"url":GEM}),"id":tid})
    original=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Consignee Address: Hospital, Punjab",
                  "Closing Date: 01-12-2099 17:00:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (original,"pdf"))
    def status(kind, *_):
        if kind == "bilaspur_listing":
            return [{"reference":REF,"url":GEM,"listed_end_date":"2099-12-01"}],"b"*64
        return [{"reference":REF,"url":GEM,"source_end_timestamp":"2099-12-03T10:00:00Z",
                 "gem_amendment":{"state":"extension",
                  "url":"https://bidplus.gem.gov.in/bidding/bid/viewCorrigendum/12345", "digest":"a"*64,
                  "issued":"2020-11-23 15:01:11", "closing":"2099-12-03 10:00:00", "opening":"2099-12-04 10:00:00"}}],"d"*64
    monkeypatch.setattr(worker,"fetch_listing",status)
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==1
        assert conn.exec_driver_sql("SELECT state FROM verification_jobs").scalar_one()=="complete"
        assert conn.exec_driver_sql("SELECT value FROM verification_evidence WHERE field='gem_corrigendum_result'").scalar_one()=="extension"
        assert conn.exec_driver_sql("SELECT value FROM verification_evidence WHERE field='revised_opening'").scalar_one()=="2099-12-04 10:00:00"
        assert str(conn.exec_driver_sql("SELECT deadline_date FROM tenders").scalar_one())=="2099-12-03"


def test_retry_redownloads_a_corrupted_original(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    body=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump"])
    downloads=[]
    def retrieve(url):
        downloads.append(url)
        return body,"pdf"
    monkeypatch.setattr(worker,"retrieve_document",retrieve)
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([],"b"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    digest=sha256(body).hexdigest()
    path=tmp_path/"documents"/digest[:2]/digest
    path.write_bytes(b"invalid original")
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="retry_incomplete"))
    run_to_finish(tid)
    assert downloads == [BID,BID]
    assert path.read_bytes() == body


def test_mismatched_institutional_id_does_not_apply_document_fields(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenders SET official_id='NIQ-1234'")
    body=pdf(["Tender ID: NIQ-5678","Item Category: Syringe Pump","Closing Date: 01-12-2099 17:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda url: (body,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([],"b"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT review_state,deadline FROM tenders").one()==("review",None)
        assert conn.exec_driver_sql("SELECT code FROM verification_steps WHERE kind='document'").scalar_one()=="IDENTITY_MISMATCH"


def test_rishikesh_overlap_does_not_confirm_duplicate_equipment(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    seed("gem",GEM)
    mirror="https://aiimsrishikesh.edu.in/images/upload_documents/notice.pdf"
    tid=seed("aiims-rishikesh",mirror)
    body=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Closing Date: 01-12-2099 17:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (body,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([],"b"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.execute(text("SELECT review_state FROM tenders WHERE id=:id"),{"id":tid}).scalar_one()=="review"
        assert conn.exec_driver_sql("SELECT code FROM verification_steps WHERE kind='document'").scalar_one()=="DUPLICATE_REFERENCE"


@pytest.mark.parametrize(("dated","closing","expected_code"),[
    ("02-04-2099","01-12-2099 10:00","AMENDMENT_DATE_UNVERIFIED"),
    ("not a date","01-12-2099 10:00","AMENDMENT_DATE_UNVERIFIED"),
    ("15-10-2020","pending","AMENDMENT_DEADLINE_UNVERIFIED"),
])
def test_unusable_amendment_keeps_original_deadline(test_schema, monkeypatch, tmp_path, dated, closing, expected_code):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid=seed()
    related=BASE+"amendment.pdf"
    original=pdf(["Bid Number: "+REF,"Item Category: Syringe Pump","Closing Date: 24-10-2026"])
    changed=pdf(["Bid Number: "+REF,"Corrigendum Date: "+dated,"Revised Submission Deadline: "+closing])
    monkeypatch.setattr(worker, "retrieve_document", lambda url: (original if url==BID else changed,"pdf"))
    monkeypatch.setattr(worker, "fetch_listing", lambda *args: ([{"reference":REF,"key":"known","url":BID,
        "linked_notices":[{"label":"Related notice","url":related}]}],"d"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert str(conn.exec_driver_sql("SELECT deadline_date FROM tenders").scalar_one())=="2026-10-24"
        assert conn.exec_driver_sql("SELECT code FROM verification_steps WHERE kind='related'").scalar_one()==expected_code
        assert not conn.exec_driver_sql("SELECT 1 FROM verification_evidence WHERE field='deadline_extended'").first()


def test_primary_document_terminal_state_survives_ongoing_listing(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed("gem",GEM)
    original=pdf(["Bid Number: "+REF,"Dated: 22-10-2020","Tender Status: Cancelled","Item Category: Syringe Pump",
                  "Consignee Address: Hospital, Punjab","Closing Date: 01-12-2099 17:00:00"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (original,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([{"reference":REF,"url":GEM,
        "source_end_timestamp":"2099-12-01T17:00:00Z"}],"a"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status FROM tenders").scalar_one()=="cancelled"
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()==0


def test_mismatched_attachment_never_excludes_candidate(test_schema,monkeypatch,tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR",str(tmp_path))
    tid=seed()
    body=pdf(["Bid Number: GEM/2020/B/2","Office Name: AIIMS Jammu","Item Category: ICU Ventilator"])
    monkeypatch.setattr(worker,"retrieve_document",lambda _: (body,"pdf"))
    monkeypatch.setattr(worker,"fetch_listing",lambda *args: ([],"c"*64))
    worker.enqueue(worker.VerificationRequest(tender_id=tid,action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_steps WHERE code='INSTITUTION_EXCLUDED'").scalar_one()==0
        assert conn.exec_driver_sql("SELECT count(*) FROM tender_documents").scalar_one()==0


@pytest.mark.parametrize(("address","region"),[
    ("Punjab National Bank, New Delhi, Delhi 110001",None),
    ("Chandigarh Road, Dehradun 248001","uttarakhand"),
    ("District Hospital, Ludhiana, Punjab 141001","punjab"),
    ("District Hospital, Dehradun, Uttarakhand","uttarakhand"),
])
def test_address_state_requires_explicit_component(address,region):
    from critical_app.auto_verify_sources import delivery_region
    assert delivery_region(address) == region
