"""A fresh check needs current official evidence. Saved originals are always local."""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker, scan_schedule, scans_worker
from critical_app.database import database_engine
from critical_app.documents import document_path
from critical_app.verification_recovery import record_barrier, stage_outcome, stale_refresh_eligible
from tests.test_auto_verify import GEM, REF, pdf, run_to_finish, seed
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_refresh_requires_an_exact_supported_bid_with_a_qualifying_line_and_no_hold():
    now = datetime.now(timezone.utc)
    tender = SimpleNamespace(id=REF, primary_disposition="awaiting_verification", official_status="open",
                             deadline_verification="exact", deadline=now + timedelta(days=2), evaluated_at=now,
                             active_gaps=[],
                             effective_procurement_status="awaiting_verification", legal_holds=[],
                             confirmed_category_keys=["INFUSION_PUMPS"], candidate_category_keys=[])
    assert stale_refresh_eligible(tender)
    tender.active_gaps = ["extraction_failed"]
    assert not stale_refresh_eligible(tender)
    tender.active_gaps = []
    tender.deadline = now
    assert not stale_refresh_eligible(tender)
    tender.deadline = now + timedelta(days=2)
    tender.official_status = "unknown"
    assert not stale_refresh_eligible(tender)
    assert stale_refresh_eligible(tender, recovered_clock=True)
    tender.primary_disposition = tender.effective_procurement_status = "likely_active"
    tender.confirmed_category_keys = []
    assert not stale_refresh_eligible(tender)
    tender.candidate_category_keys = ["INFUSION_PUMPS"]
    assert stale_refresh_eligible(tender)
    tender.id = REF.replace("/B/", "/R/")
    assert not stale_refresh_eligible(tender)
    tender.id = REF
    tender.legal_holds = ["listing_change_pending"]
    assert not stale_refresh_eligible(tender)
    tender.legal_holds = []
    for disposition in ("outside_target", "human_review", "external_blocked", "cancelled", "verified_upcoming"):
        tender.primary_disposition = disposition
        assert not stale_refresh_eligible(tender)


def test_scheduler_refreshes_on_idle_interval_without_a_scan(monkeypatch):
    ticks = 0

    def advance(seconds):
        nonlocal ticks
        ticks += seconds

    refresh = Mock()
    monkeypatch.setattr(scans_worker, "monotonic", lambda: ticks)
    monkeypatch.setattr(scans_worker, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext("db")))
    monkeypatch.setattr(scan_schedule, "enqueue_due_scan", lambda: None)
    monkeypatch.setattr(worker, "reconcile_unverified_candidates", lambda conn: None)
    monkeypatch.setattr(worker, "queue_stale_refresh", refresh)
    scans_worker.scheduled_work(SimpleNamespace(is_set=lambda: ticks > 30 + scans_worker.REFRESH_INTERVAL_SECONDS,
                                               wait=advance))
    assert refresh.call_count == 2
    refresh.assert_called_with("db", limit=scans_worker.REFRESH_BATCH)


def test_replay_modes_do_not_enqueue_unbudgeted_work(monkeypatch):
    conn = Mock()
    conn.execute.return_value.mappings.return_value.first.return_value = None
    monkeypatch.setattr(worker, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(conn)))
    monkeypatch.setattr(worker, "enqueue_due_checks", lambda *_: pytest.fail("Unexpected queue additions"))
    assert not worker.run_one_verification(saved_only=True)
    query, params = conn.execute.call_args.args
    assert params == {"saved_only": True, "public_only": False}
    assert "NOT :saved_only OR action='reprocess_saved'" in str(query)
    assert not worker.run_one_verification(public_only=True)
    query, params = conn.execute.call_args.args
    assert params == {"saved_only": False, "public_only": True}
    assert "NOT :public_only OR action<>'reprocess_saved'" in str(query)
    with pytest.raises(ValueError):
        worker.run_one_verification(saved_only=True, public_only=True)
    for queue in worker.queue_saved_originals, worker.queue_stale_refresh:
        assert queue(None, limit=0) == {"eligible": 0, "queued": 0}


def test_original_batch_action_rejects_tender_and_passes_limit(monkeypatch):
    with pytest.raises(ValueError, match="batch action"):
        worker.VerificationRequest(action="reprocess_originals", tender_id=uuid4())
    assert worker.VerificationRequest(action="reprocess_saved", tender_id=uuid4()).tender_id
    conn = Mock()
    queue = Mock(return_value={"eligible": 10, "queued": 3})
    monkeypatch.setattr(worker, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(conn)))
    monkeypatch.setattr(worker, "queue_saved_originals", queue)
    assert worker.enqueue(worker.VerificationRequest(action="reprocess_originals", limit=3)) == queue.return_value
    queue.assert_called_once_with(conn, limit=3)


def test_refresh_with_missing_corrigendum_cannot_advance_status(monkeypatch):
    monkeypatch.setattr(worker, "evidence", Mock())
    task = {"refresh": True, "job": {}, "step": {"kind": "gem_status", "url": worker.gem.LISTING}}
    result = worker.process_listing(None, task, {"verified_reference": REF, "source_key": "gem"},
                                    [{"reference": REF}], "a" * 64, None)
    assert result[:2] == ("partial", "AMENDMENT_REVIEW")


def stale_bid():
    tender = seed("gem", GEM)
    with database_engine().begin() as conn:
        conn.execute(text("""
            UPDATE tenders SET procurement_status='open',verification_at=now()-interval '8 days',
                review_state='confirmed',deadline_verified=true,deadline_date='2099-12-01',
                deadline='2099-12-01T17:00:00+05:30' WHERE id=:id
        """), {"id": tender})
        conn.execute(text("""
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            VALUES (:id,'pump','Syringe pump','INFUSION_PUMPS','confirmed','Page 1',:url)
        """), {"id": tender, "url": GEM})
        conn.execute(text("""
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
            VALUES (:id,'punjab','Delivery address',:url)
        """), {"id": tender, "url": GEM})
    return tender


def confirmed_listing(*args):
    return [{"reference": REF, "url": GEM, "source_end_timestamp": "2099-12-01T17:00:00Z",
             "gem_amendment": {"state": "none", "url": worker.gem.LISTING, "digest": "b" * 64}}], "a" * 64


def test_refresh_uses_only_current_status_to_restore_an_otherwise_verified_bid(test_schema, client, monkeypatch):
    migrate()
    tender = stale_bid()
    payload = {"action": "refresh_stale", "tender_id": str(tender), "limit": 1}
    assert client.post("/verification/jobs", json=payload).json() == {"eligible": 1, "queued": 1}
    assert client.post("/verification/jobs", json=payload).json()["queued"] == 0
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
        assert conn.exec_driver_sql("SELECT action FROM verification_jobs").scalar_one() == "refresh_stale"
    monkeypatch.setattr(worker, "fetch_listing", confirmed_listing)
    monkeypatch.setattr(worker, "retrieve_document", lambda *_: pytest.fail("Unexpected original download"))
    assert worker.run_one_verification(public_only=True)
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT id FROM active_tenders").scalar_one() == tender
        assert conn.exec_driver_sql("SELECT state FROM verification_jobs").scalar_one() == "complete"
        assert worker.queue_stale_refresh(conn, limit=1)["queued"] == 0


def test_refresh_checks_age_manual_decisions_cooldown_and_listing_change(test_schema):
    migrate()
    stale_bid()
    with database_engine().begin() as conn:
        def blocked():
            assert worker.queue_stale_refresh(conn, limit=1) == {"eligible": 0, "queued": 0}

        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()-interval '6 days'")
        blocked()
        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()-interval '6 days 1 hour'")
        conn.exec_driver_sql("UPDATE sources SET status='manual_only'")
        blocked()
        conn.exec_driver_sql("UPDATE sources SET status='unscanned'")
        conn.exec_driver_sql("INSERT INTO scan_hosts(host,next_allowed) VALUES ('bidplus.gem.gov.in',now()+interval '1 day')")
        blocked()
        conn.exec_driver_sql("UPDATE scan_hosts SET next_allowed=NULL")
        conn.exec_driver_sql("UPDATE source_observations SET legal_change_at=clock_timestamp()")
        blocked()
        conn.exec_driver_sql("UPDATE source_observations SET legal_change_at=NULL")
        conn.exec_driver_sql("INSERT INTO manual_review_decisions(tender_id,decision,note) SELECT id,'review','Hold' FROM tenders")
        blocked()
        conn.exec_driver_sql("DELETE FROM manual_review_decisions")
        assert worker.queue_stale_refresh(conn, limit=1)["queued"] == 1


def test_changed_listing_needs_fresh_original_and_listing_in_full_job(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed("gem", GEM)
    body = pdf(["Bid Number: " + REF, "Item Category: Syringe Pump", "Consignee Address: Hospital, Punjab",
                "Closing Date: 01-12-2099 17:00:00"])
    original = Mock(return_value=(body, "pdf"))
    listing = Mock(side_effect=confirmed_listing)
    monkeypatch.setattr(worker, "retrieve_document", original)
    monkeypatch.setattr(worker, "fetch_listing", listing)
    worker.enqueue(worker.VerificationRequest(action="verify", tender_id=tender))
    run_to_finish(tender)
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE source_observations SET legal_change_at=clock_timestamp()")
        assert conn.exec_driver_sql("SELECT kind FROM pending_tender_legal_review").scalar_one() == "listing_change"
    worker.enqueue(worker.VerificationRequest(action="verify_closest", tender_id=tender))
    run_to_finish(tender)
    assert original.call_count == listing.call_count == 2
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM pending_tender_legal_review").scalar_one() == 0


@pytest.mark.parametrize("corrupt", [True, False])
def test_parser_replay_is_local_and_idempotent_even_on_failed_digest(test_schema, monkeypatch, tmp_path, corrupt):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed("gem", GEM)
    body = pdf(["Bid Number: " + REF, "Item Category: Syringe Pump", "Consignee Address: Hospital, Punjab",
                "Closing Date: 01-12-2099 17:00:00"])
    digest = sha256(body).hexdigest()
    path = document_path(digest)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"corrupt" if corrupt else body)
    with database_engine().begin() as conn:
        conn.execute(text("INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:hash,'pdf',:n,'{}')"),
                     {"hash": digest, "n": len(body)})
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:id,:hash,'saved.pdf',:url,'official_retrieval')"""), {"id": tender, "hash": digest, "url": GEM})
        conn.exec_driver_sql("""UPDATE tenders SET deadline_date='2099-12-01',procurement_status='open',
                               verification_at=now()-interval '1 day'""")
        assert worker.queue_saved_originals(conn, limit=1) == {"eligible": 1, "queued": 1}
        assert worker.queue_saved_originals(conn, limit=1)["queued"] == 0
    monkeypatch.setattr(worker, "retrieve_document", lambda *_: pytest.fail("Unexpected request"))
    monkeypatch.setattr(worker, "fetch_listing", lambda *_: pytest.fail("Unexpected request"))
    assert not worker.run_one_verification(public_only=True)
    assert worker.run_one_verification(saved_only=True)
    assert not worker.run_one_verification(saved_only=True)
    with database_engine().begin() as conn:
        if corrupt:
            assert conn.exec_driver_sql("SELECT code FROM verification_steps").scalar_one() == "DOCUMENT_ERROR"
        else:
            assert conn.exec_driver_sql("SELECT findings->>'parser_version' FROM document_files").scalar_one() == worker.PARSER_VERSION
            assert conn.exec_driver_sql("SELECT verification_at FROM tenders").scalar_one() is None
            assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
        assert worker.queue_saved_originals(conn, limit=1)["queued"] == 0
        if not corrupt:
            assert worker.queue_stale_refresh(conn, limit=1)["queued"] == 1
    if not corrupt:
        monkeypatch.setattr(worker, "fetch_listing", confirmed_listing)
        assert worker.run_one_verification(public_only=True)
        with database_engine().connect() as conn:
            assert conn.exec_driver_sql("SELECT id FROM active_tenders").scalar_one() == tender


@pytest.mark.parametrize("targeted", [True, False])
def test_general_retries_cannot_bypass_the_stale_refresh_cooldown(targeted):
    stage = {"kind": "gem_status", "url": worker.gem.LISTING, "state": "failed",
             "code": "NETWORK_ERROR", "action": "refresh_stale", "transient_attempts": 1}
    eligible, code, _ = stage_outcome({}, stage, barrier=None, block_code=None, cooldown={}, legal=False,
                                      targeted=targeted, include_unreached=True, route_hold_elapsed=False)
    assert not eligible and code == "REFRESH_PENDING"


def test_new_manual_decision_ends_queued_status_refresh(test_schema, monkeypatch):
    migrate()
    stale_bid()
    with database_engine().begin() as conn:
        assert worker.queue_stale_refresh(conn, limit=1)["queued"] == 1
        conn.exec_driver_sql("INSERT INTO manual_review_decisions(tender_id,decision,note) SELECT id,'review','Hold' FROM tenders")
    monkeypatch.setattr(worker, "fetch_listing", lambda *_: pytest.fail("Unexpected public request"))
    assert worker.run_one_verification(public_only=True)
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT code FROM verification_steps").scalar_one() == "REFRESH_INELIGIBLE"
        assert worker.reconcile_unverified_candidates(conn, limit=1)["queued"] == 0


def test_unchanged_scan_respects_recent_refresh_failure(test_schema):
    from critical_app.scans import transaction

    migrate()
    tender = stale_bid()
    with transaction() as conn:
        conn.execute("""UPDATE tenders SET deadline=now()+interval '2 days',
            deadline_date=(now() AT TIME ZONE 'Asia/Kolkata')::date+2""")
        conn.execute("""INSERT INTO verification_jobs(tender_id,action,state,error_code,finished_at)
            VALUES(%s,'refresh_stale','failed','NETWORK_ERROR',now())""", (tender,))
        assert scans_worker.queue_listing_verification(conn, "gem", [str(tender)]) == 0
        conn.execute("UPDATE verification_jobs SET finished_at=now()-interval '13 hours'")
        assert scans_worker.queue_listing_verification(conn, "gem", [str(tender)]) == 1


@pytest.mark.parametrize("targeted", [False, True])
def test_operator_hold_precedes_recovery_of_unattempted_originals(targeted):
    row = dict(excluded=False, in_progress=False, terminal=False, current_window=True, changed=True,
               manual_decision="review", error_code="REFRESH_INELIGIBLE", active=False, upcoming=False,
               outside=False, non_qualifying=False, auction=False, automatic=True, history=[])
    assert record_barrier(row, targeted=targeted)[0] == "OPERATOR_HOLD"
    for decision in (None, "confirm"):
        assert record_barrier({**row, "manual_decision": decision}, targeted=targeted) is None
