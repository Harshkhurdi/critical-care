"""Check the exact decision at one transaction time, including overlapping gaps."""

from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from critical_app.backlog_replay import diagnostic_counts, tender_counts
from critical_app.database import database_engine
from critical_app.document_extract import PARSER_VERSION
from critical_app.overview import read_tender_register
from critical_app.overview_adjudication import describe_tender
from tests.test_foundation import migrate, test_schema  # noqa: F401

NOW = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)
END = NOW + timedelta(days=2)


def adjudicate(**overrides):
    row = dict(
        key=uuid4(), id="GEM/2026/B/9000123", title="Ventilator", source="GeM", published=None,
        deadline=END, deadline_date=END.date(), deadline_verified=True, url="https://bidplus.gem.gov.in/showbidDocument/123",
        review_state="confirmed", procurement_status="open", checked=NOW, is_active=True,
        outside_target=False, region="Punjab", region_keys=["punjab"], category="Ventilators",
        confirmed_category_keys=["VENTILATORS"], candidate_category_keys=[],
        verified_equipment_regions={"VENTILATORS": ["punjab"]}, unresolved_amendment=False,
        listing_change_pending=False, date_conflict=False, recently_discovered=False, recently_extended=False,
        listing_evidence=[], last_gem_sighting=None, listing_reference_only=False,
        synthesized_title=False, buyer=None, institution=None, quantity=None,
    )
    return describe_tender(row | overrides, NOW)


def test_refresh_buffer_never_changes_the_seven_day_gate():
    at_limit = NOW - timedelta(days=7)
    assert adjudicate(checked=at_limit).primary_disposition == "verified_active"
    stale = adjudicate(checked=at_limit - timedelta(microseconds=1))
    assert stale.primary_disposition == "awaiting_verification"
    assert stale.active_gaps == ["stale_status"]
    assert adjudicate(checked=NOW).active_gaps == []
    assert adjudicate(checked=NOW + timedelta(seconds=1)).active_gaps == ["future_status"]
    assert adjudicate(checked=None).active_gaps == ["missing_open_status"]
    assert adjudicate(is_active=False).primary_disposition != "verified_active"


@pytest.mark.parametrize("flag", ["date_conflict", "listing_change_pending", "unresolved_amendment",
                                 "has_buyer_clarification_evidence", "unresolved_legal_stage"])
def test_fresh_status_cannot_override_a_legal_hold(flag):
    tender = adjudicate(**{flag: True})
    assert tender.primary_disposition in {"human_review", "buyer_clarification"}
    assert "legal_or_amendment_hold" in tender.active_gaps


def test_diagnostics_count_overlapping_requirements_and_only_linked_equipment():
    candidate = adjudicate(deadline_verified=False, verified_equipment_regions={}, region=None, ocr_required=True)
    assert candidate.primary_disposition == "likely_active"
    assert candidate.deadline_verification == "date_only"
    assert tender_counts([candidate])["unresolved_tenders"] == 1
    blocked = adjudicate(confirmed_category_keys=[], host_blocked=True)
    assert blocked.primary_disposition == "external_blocked"
    expired = adjudicate(deadline=NOW)
    assert expired.primary_disposition == "expired"
    counts = diagnostic_counts([candidate, blocked, expired, adjudicate()])
    assert counts == dict(missing_equipment=1, missing_target_delivery=2, missing_exact_deadline=1,
                          expired_or_closed=1, portal_blocked=1, ocr_required=1, stale_status=0,
                          legal_or_amendment_hold=0)


def test_recent_listing_uses_ist_calendar_day_but_cannot_establish_exact_status():
    tender = adjudicate(is_active=False, procurement_status="unknown", checked=None, deadline=None,
                        deadline_verified=False, deadline_date=None, listing_evidence=[{
                            "payload": {"listed_end_date": "2026-12-21T19:00:00Z"},
                            "observed_at": NOW.isoformat(), "source": "gem",
                            "listing_url": "https://bidplus.gem.gov.in/all-bids",
                        }])
    assert tender.reported_deadline_date == NOW.date()
    assert tender.primary_disposition == "likely_active"
    assert tender.active_gaps == ["missing_exact_deadline", "missing_open_status"]


def test_only_successful_same_digest_replay_retires_an_extraction_failure(test_schema):
    migrate()
    with database_engine().begin() as conn:
        p = {"url": "https://bidplus.gem.gov.in/showbidDocument/123", "digest": "a" * 64,
             "version": PARSER_VERSION, "findings": json.dumps({"parser_version": PARSER_VERSION})}
        conn.execute(text("INSERT INTO sources(key,name,url) VALUES('gem','GeM',:url)"), p)
        p["id"] = conn.scalar(text("""INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('gem','GEM/2026/B/9000123','Ventilator','gem',:url) RETURNING id"""), p)
        conn.execute(text("""INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES(:digest,'pdf',100,CAST(:findings AS jsonb))"""), p)
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES(:id,:digest,'notice.pdf',:url,'official_retrieval')"""), p)
        p["old"] = conn.scalar(text("""INSERT INTO verification_jobs(tender_id,action,state,error_code)
            VALUES(:id,'verify','partial','EXTRACTION_FAILED') RETURNING id"""), p)
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,code,digest,finished_at)
            VALUES(:old,'document',:url,'partial','EXTRACTION_FAILED',:digest,now()-interval '1 day')"""), p)
        p["new"] = conn.scalar(text("""INSERT INTO verification_jobs(tender_id,action,state)
            VALUES(:id,'reprocess_saved','partial') RETURNING id"""), p)
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,digest,finished_at)
            VALUES(:new,'document',:url,'complete',repeat('b',64),now())"""), p)
        conn.execute(text("""INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,
            source_url,document_hash,parser_version) VALUES(:new,:id,'bid_reference','GEM/2026/B/9000123',
            'p1','Tender',:url,:digest,:version)"""), p)
        assert read_tender_register(conn)[0].primary_disposition == "human_review"
        conn.execute(text("UPDATE verification_steps SET digest=:digest WHERE job_id=:new"), p)
        row = read_tender_register(conn)[0]
        assert row.primary_disposition == "awaiting_verification" and row.checked is None
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,code)
            VALUES(:old,'related',:url,'partial','MATERIAL_AMENDMENT_REVIEW')"""), p)
        assert read_tender_register(conn)[0].primary_disposition == "human_review"


def test_local_replay_can_reveal_but_cannot_dismiss_a_legal_hold(test_schema):
    from tests.test_stale_refresh import stale_bid
    from tests.test_auto_verify import GEM

    migrate()
    tender_id = stale_bid()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()")
        assert read_tender_register(conn)[0].primary_disposition == "verified_active"
        for state, code in [("partial", "AMENDMENT_DATE_UNVERIFIED"), ("complete", None)]:
            job = conn.scalar(text("""INSERT INTO verification_jobs(tender_id,action,state,error_code)
                VALUES(:id,'reprocess_saved',:state,:code) RETURNING id"""),
                {"id": tender_id, "state": state, "code": code})
            conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,code,finished_at)
                VALUES(:job,'document',:url,:state,:code,clock_timestamp())"""),
                {"job": job, "url": GEM, "state": state, "code": code})
            assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
            row = read_tender_register(conn)[0]
            assert row.primary_disposition == "human_review"
            assert "legal_or_amendment_hold" in row.active_gaps


def test_gap_report_rejects_future_observation_and_open_buyer_question(test_schema):
    from critical_app.verification_recovery import gap_report
    from tests.test_stale_refresh import stale_bid

    migrate()
    stale_bid()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()+interval '1 minute'")
        assert "fresh_status" in gap_report(conn)["candidates"][0]["missing_active_requirements"]
        conn.exec_driver_sql("UPDATE tenders SET verification_at=now()")
        conn.exec_driver_sql("""WITH job AS (
            INSERT INTO verification_jobs(tender_id,action,state) SELECT id,'verify','partial' FROM tenders
            RETURNING id,tender_id
        ) INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version)
          SELECT id,tender_id,'buyer_clarification','Required','1','Conflicting terms','https://example.gov.in', 'test'
          FROM job""")
        assert "pending_legal_review" in gap_report(conn)["candidates"][0]["missing_active_requirements"]
        assert read_tender_register(conn)[0].primary_disposition == "buyer_clarification"
