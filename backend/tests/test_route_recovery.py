"""Route-specific verification and legal isolation, using disposable PostgreSQL schemas."""

from hashlib import sha256
import json
from uuid import uuid4

from sqlalchemy import text

from critical_app import auto_verify, scans, scans_worker
from critical_app.database import database_engine
from critical_app.documents import read_protected_original
from critical_app.verification_recovery import MAX_RETRY_ATTEMPTS, eligible_stages
from tests.test_auto_verify import BASE, BID, GEM, LIST, REF, pdf, run_to_finish, seed
from tests.test_foundation import client, migrate, test_schema  # noqa: F401
from tests.test_scans import catalog, start  # noqa: F401


def add_publication(conn, tender, source, listing, original, **fields):
    conn.execute(text("INSERT INTO sources(key,name,url) VALUES(:key,:key,:listing) ON CONFLICT DO NOTHING"),
                 {"key": source, "listing": listing})
    conn.execute(text("""
        INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
        VALUES (:source,:listing,:key,CAST(:payload AS jsonb),:key,:id)
    """), {"source": source, "listing": listing, "key": str(uuid4()), "id": tender,
           "payload": json.dumps({"reference": REF, "url": original, **fields})})


def prior_attempt(conn, tender, *steps):
    job_id = conn.scalar(text("""
        INSERT INTO verification_jobs(tender_id,action,state,error_code,finished_at)
        VALUES (:tender,'verify','partial',:code,now()) RETURNING id
    """), {"tender": tender, "code": steps[0][-1]})
    for kind, url, state, code in steps:
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,state,code,finished_at)
            VALUES (:job,:kind,:url,:state,:code,now())
        """), {"job": job_id, "kind": kind, "url": url, "state": state, "code": code})
    return job_id


def test_amendment_hold_and_blocked_mirror_allow_only_independent_equipment_recovery(
    test_schema, client, monkeypatch, tmp_path,
):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed()
    amendment = BASE + "amendment.pdf"
    with database_engine().begin() as conn:
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM)
        held_job = prior_attempt(
            conn, tender,
            ("document", BID, "blocked", "CAPTCHA_REQUIRED"),
            ("related", amendment, "partial", "MATERIAL_AMENDMENT_REVIEW"),
            ("document", GEM, "failed", "TIMEOUT"),
            ("gem_status", auto_verify.gem.LISTING, "failed", "TIMEOUT"),
        )
        conn.exec_driver_sql("""
            INSERT INTO scan_hosts(host,block_code) VALUES ('aiimsbilaspur.edu.in','CAPTCHA_REQUIRED')
        """)
    [gap] = client.get("/verification/gaps").json()["candidates"]
    assert gap["amendments"] == "unresolved" and gap["recovery_state"] == "retryable_stage"
    by_code = {(stage["kind"], stage["host"]): stage for stage in gap["recovery_stages"]}
    blocked = by_code["document", "aiimsbilaspur.edu.in"]
    assert blocked["job_id"] == held_job and blocked["reason"] == "CAPTCHA_REQUIRED"
    assert blocked["alternative_hosts"] == ["bidplus.gem.gov.in"] and not blocked["retry_eligible"]
    assert by_code["document", "bidplus.gem.gov.in"]["retry_eligible"]
    assert by_code["gem_status", "bidplus.gem.gov.in"]["reason"] == "LEGAL_REVIEW"
    assert all(stage["required_action"] for stage in gap["recovery_stages"])
    assert client.post("/verification/jobs", json={"action": "verify_closest"}).json() == {"eligible": 1, "queued": 1}
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("""
            SELECT s.kind,s.url FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id WHERE j.state='queued'
        """).all() == [("document", GEM)]
    calls = []
    body = pdf(["Bid Number: " + REF, "Item Category: Syringe Pump", "Delivery Address: Test Hospital, Chandigarh",
                "Closing Date: 31-12-2099 17:00:00"])
    monkeypatch.setattr(auto_verify, "retrieve_document", lambda url: (calls.append(url) or body, "pdf"))
    monkeypatch.setattr(auto_verify, "fetch_listing", lambda *args: calls.append("unexpected listing"))
    run_to_finish(tender)
    assert calls == [GEM]
    assert read_protected_original(sha256(body).hexdigest()) == body
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT kind,url FROM pending_tender_legal_review").all() == [("amendment", amendment)]
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM current_tender_regions").scalar_one() == 1
        assert conn.exec_driver_sql("SELECT count(*) FROM tender_items WHERE classification='confirmed'").scalar_one() == 1
        assert conn.exec_driver_sql("SELECT source_url,provenance FROM tender_documents").one() == (GEM, "official_retrieval")
        assert auto_verify.reconcile_unverified_candidates(conn) == {"eligible": 0, "queued": 0}
    [gap] = client.get("/verification/gaps", params={"include_inventory": True}).json()["candidates"]
    assert gap["equipment"] and gap["geography"] == "target" and gap["exact_future_deadline"]
    assert gap["amendments"] == "unresolved" and "pending_legal_review" in gap["missing_active_requirements"]
    assert len(gap["local_originals"]) == 1 and gap["attachments"] == []
    assert {"original_deadline", "delivery_address"} <= {entry["field"] for entry in gap["evidence_history"]}


def test_new_official_file_has_its_own_retry_budget_and_no_supplemental_is_promoted(test_schema, client):
    migrate()
    tender = seed()
    with database_engine().begin() as conn:
        for _ in range(MAX_RETRY_ATTEMPTS):
            prior_attempt(conn, tender, ("document", BID, "failed", "NETWORK_ERROR"))
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM, legal_notice=True)
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM, kind="supplemental")
        assert auto_verify.reconcile_unverified_candidates(conn)["queued"] == 0
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM)
        assert eligible_stages(conn, include_unreached=True) == [{"tender_id": tender, "kind": "document", "url": GEM}]
        conn.exec_driver_sql("INSERT INTO scan_hosts(host,next_allowed) VALUES ('bidplus.gem.gov.in',now()+interval '1 hour')")
        assert auto_verify.reconcile_unverified_candidates(conn)["queued"] == 0
    [gap] = client.get("/verification/gaps").json()["candidates"]
    assert {entry["reason"] for entry in gap["recovery_stages"]} == {"RETRY_LIMIT", "COOLDOWN"}
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'")
        assert auto_verify.reconcile_unverified_candidates(conn)["queued"] == 1
        assert auto_verify.reconcile_unverified_candidates(conn)["queued"] == 0
        assert conn.exec_driver_sql("SELECT url FROM verification_steps WHERE state='queued'").all() == [(GEM,)]


def test_full_discovery_with_a_held_primary_still_queues_accessible_mirror(test_schema):
    migrate()
    tender = seed()
    with database_engine().begin() as conn:
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM)
        conn.exec_driver_sql("INSERT INTO scan_hosts(host,block_code) VALUES ('aiimsbilaspur.edu.in','ACCESS_DENIED')")
    with scans.transaction() as conn:
        assert scans_worker.queue_listing_verification(conn, "gem", [str(tender)]) == 1
    assert auto_verify.claim() == {}
    task = auto_verify.claim()
    assert task["step"]["kind"] == "document" and task["step"]["url"] == GEM
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT code,measured_attempts FROM verification_steps WHERE state='blocked'").one() == (
            "ACCESS_DENIED", 0,
        )


def test_pending_independent_check_is_not_deferred_by_other_publishers_interval(test_schema):
    migrate()
    tender = seed()
    with database_engine().begin() as conn:
        add_publication(conn, tender, "gem", auto_verify.gem.LISTING, GEM)
        conn.exec_driver_sql("INSERT INTO scan_hosts(host,next_allowed) VALUES ('aiimsbilaspur.edu.in',now()+interval '1 hour')")
        assert auto_verify.reconcile_unverified_candidates(conn)["queued"] == 1
    task = auto_verify.claim()
    assert task["step"]["url"] == GEM


def test_old_jammu_job_cannot_request_the_disabled_institution(test_schema):
    migrate()
    tender = seed("gem", GEM)
    with database_engine().begin() as conn:
        job_id = conn.scalar(text("""
            INSERT INTO verification_jobs(tender_id,action,initialized) VALUES (:id,'verify',true) RETURNING id
        """), {"id": tender})
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url)
            VALUES (:id,'jammu_listing','https://www.aiimsjammu.edu.in/tenders-new/')
        """), {"id": job_id})
    assert auto_verify.claim() == {}
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT code,measured_attempts FROM verification_steps").one() == ("USER_DISABLED", 0)
        assert conn.exec_driver_sql("SELECT count(*) FROM scan_hosts").scalar_one() == 0


def test_authorized_listing_access_is_revoked_after_another_challenge(catalog, client):
    catalog("one", 2)
    scan_id = start(client)
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET block_code='CAPTCHA_REQUIRED'")
        conn.execute("""
            INSERT INTO portal_route_revalidations(id,host,scan_id,source_key,page_key,url,original_block_code,
                permission_url,permission_summary,state,checked_at,expires_at,fingerprint)
            SELECT gen_random_uuid(),host,scan_id,source_key,page_key,url,'CAPTCHA_REQUIRED',
                'https://one.invalid/permission','Only listing 2','validated',now(),now()+interval '1 hour',repeat('a',64)
            FROM scan_pages WHERE scan_id=%s AND page_number=2
        """, (scan_id,))
    claim = scans_worker.claim_page(uuid4())
    assert claim.number == 2
    scans_worker.fail_page(claim, "CAPTCHA_REQUIRED", "The official publisher requested human verification.")
    with scans.transaction() as conn:
        assert conn.execute("SELECT state FROM portal_route_revalidations").fetchone() == ("revoked",)
        assert conn.execute("SELECT block_code FROM scan_hosts").fetchone() == ("CAPTCHA_REQUIRED",)
        assert conn.execute("SELECT attempts FROM scan_pages ORDER BY page_number").fetchall() == [(0,), (1,)]
