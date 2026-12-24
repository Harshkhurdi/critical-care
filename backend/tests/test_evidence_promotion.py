"""Regression checks for evidence that can and cannot promote a saved tender."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json

import pymupdf
import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app import auto_verify_evidence as writer
from critical_app.auto_verify_outcomes import listing_deadline_agrees
from critical_app.database import database_engine
from critical_app.document_extract import delivery_record, extract_sections
from critical_app.gte_deadlines import gte_deadline_conflicts
from critical_app.overview import read_tender_register
from tests.test_auto_verify import GEM, REF, run_to_finish, seed
from tests.test_foundation import migrate, test_schema


COVER = f"Bid Number: {REF}\nItem Category: Syringe Pump\nClosing Date: 31-12-2099"
DELIVERY = "Delivery Address: Central Stores, Punjab"
CLOCK = "Submission Deadline: 31 December 2099 at 17:00 IST"


@pytest.mark.parametrize("order", [True, False])
def test_unique_purchase_across_pages_keeps_exact_deadline_and_provenance(order):
    pages = [("Page 1", COVER), ("Page 2", f"{DELIVERY}\n{CLOCK}")]
    result = extract_sections(pages if order else pages[::-1], [])
    assert not result["notes"]
    assert result["fields"]["submission_deadline"] == {"value": "31-12-2099 17:00", "location": "Page 2"}
    assert "17:00 IST" in result["field_excerpts"]["submission_deadline"]
    delivery, = result["destinations"]
    assert delivery["item_description"] == "Syringe Pump"
    assert (delivery["item_location"], delivery["location"]) == ("Page 1", "Page 2")
    assert delivery["geography"]["region_key"] == "punjab"
    assert result["items"][0]["quantity"] is None


@pytest.mark.parametrize("extra,notes", [
    ("Item Category: Oxygen mask", []),
    ("Item Category: Patient monitor", []),
    ("Related bid: GEM/2026/B/1234567", []),
    ("Consignee Address: Additional stores, Haryana", []),
    ("Revised Closing Date: 01-01-2100", []),
    ("", ["Text review was capped at 160,000 characters."]),
    ("", ["Page 3 has very little extractable text."]),
])
def test_cross_page_inference_requires_one_complete_purchase_and_destination(extra, notes):
    result = extract_sections([("Page 1", COVER), ("Page 2", f"{DELIVERY}\n{extra}")], notes)
    assert all("item_description" not in row for row in result["destinations"])


@pytest.mark.parametrize("details", [
    {"quantity_kind": "service_equipment", "quantity": 2},
    {"quantity": 3},
    {"quantity": 2, "reported_item": "Ventilator"},
])
def test_service_conflicting_quantity_and_unrelated_schedule_are_not_bound(details):
    schedule = delivery_record("Central Stores, Punjab", "Page 2", **details)
    result = extract_sections([("Page 1", COVER + "\nTotal Quantity\n2")], [], layout_destinations=[schedule])
    assert "item_description" not in result["destinations"][0]


@pytest.mark.parametrize("closing,conflict", [
    ("31/12/2099 05:00 PM", False),
    ("31-12-2099 17:00:00", False),
    ("31-12-2099 17:00:01", True),
    ("31-12-2099 16:30", True),
    ("30-12-2099", True),
])
def test_clock_conflicts_are_checked_only_at_shared_precision(closing, conflict):
    result = extract_sections([("Page 1", CLOCK), ("Page 3", f"Closing Date: {closing}")], [])
    assert bool(result["notes"]) == conflict


@pytest.mark.parametrize("listed,conflict", [
    ("2099-12-31", False), ("2099-12-30", True), ("2099-12-31 00:15 IST", False),
    ("2099-12-31 00:16 IST", True), ("2099-12-31 00:15 UTC", True),
])
def test_gte_date_only_uses_indian_calendar_day(listed, conflict):
    official = datetime(2099, 12, 30, 18, 45, tzinfo=timezone.utc)
    assert gte_deadline_conflicts(listed, official, date(2099, 12, 31)) == conflict


@pytest.mark.parametrize("listed,match", [
    ("31-12-2099", True), ("2099-12-31 00:15 IST", True), ("2099-12-30T18:45:00Z", True),
    ("2099-12-30T18:46:00Z", False), ("2099-12-30", False), ("unpublished", False),
])
def test_mirror_comparison_preserves_an_official_clock(listed, match):
    official = datetime(2099, 12, 30, 18, 45, tzinfo=timezone.utc)
    assert listing_deadline_agrees(listed, date(2099, 12, 31), official) == match


def test_same_day_amendment_does_not_erase_a_verified_clock_or_override_a_conflict():
    class Connection:
        def __init__(self):
            self.commands = []

        def scalar(self, statement, params):
            return "2019-01-01"

        def execute(self, statement, params):
            self.commands.append(str(statement))

    conn = Connection()
    job = {"action": "verify", "id": 1, "tender_id": 1}
    tender = {"id": 1, "manual_legal": False, "deadline_date": date(2099, 12, 31),
              "deadline": datetime(2099, 12, 30, 18, 45, tzinfo=timezone.utc), "deadline_verified": True}
    issued = {"value": "01-01-2019", "location": "Page 1"}
    closing = {"value": "31-12-2099", "location": "Page 1"}
    assert writer.explicit_deadline(conn, job, tender, closing, GEM, "b"*64, issued)
    assert all("UPDATE tenders" not in sql for sql in conn.commands)
    closing["value"] += " 00:16"
    assert not writer.explicit_deadline(conn, job, tender, closing, GEM, "b"*64, issued)
    assert any("auto_verification_conflict=true" in sql for sql in conn.commands)


def test_replay_cannot_freshen_or_override_a_terminal_check():
    job = {"action": "reprocess_saved"}
    tender = {"procurement_status": "open", "verification_at": datetime(2020, 1, 1, tzinfo=timezone.utc)}
    assert not writer.explicit_terminal(None, job, tender, "withdrawn", {"value": "01-01-2019"}, True, GEM, "a"*64)


def saved_pdf(cover):
    with pymupdf.open() as doc:
        for content in (cover, f"{DELIVERY}\n{CLOCK}"):
            doc.new_page().insert_text((35, 42), content)
        return doc.tobytes()


@pytest.mark.parametrize("condition", ["clear", "manual", "mixed", "changed", "stale", "mismatch", "conflict"])
def test_protected_original_replay_updates_only_supported_evidence(test_schema, monkeypatch, tmp_path, condition):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed("gem", GEM)
    cover = COVER + ("\nItem Category: Oxygen Mask" if condition == "mixed" else "")
    body = saved_pdf(cover.replace(REF, "GEM/2026/B/1234567") if condition == "mismatch" else cover)
    digest = sha256(body).hexdigest()
    writer.keep_original(writer.document_path(digest), body)
    with database_engine().begin() as conn:
        checked = conn.scalar(text("""UPDATE tenders SET procurement_status='open',
            verification_at=now() - CASE WHEN :stale THEN interval '9 days' ELSE interval '1 hour' END,
            deadline='2099-12-31 17:00+05:30',deadline_date='2099-12-31',deadline_verified=true,
            auto_verification_conflict=:conflict RETURNING verification_at"""),
            {"stale": condition == "stale", "conflict": condition == "conflict"})
        conn.execute(text("""INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES (:digest,'pdf',:length,CAST(:old AS jsonb))"""),
            {"digest": digest, "length": len(body), "old": json.dumps({"parser_version": "old", "notes": []})})
        acquired = conn.scalar(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance,imported_at)
            VALUES (:id,:digest,'original.pdf',:url,'official_retrieval',now()-interval '10 days') RETURNING imported_at"""),
            {"id": tender, "digest": digest, "url": GEM})
        if condition == "clear":
            assert read_tender_register(conn)[0].primary_disposition == "likely_active"
        if condition == "manual":
            conn.execute(text("""INSERT INTO manual_review_decisions(tender_id,decision,note,item_ids)
                VALUES (:id,'review','Inspect the purchase scope','{}')"""), {"id": tender})
        if condition == "changed":
            conn.exec_driver_sql("UPDATE source_observations SET legal_change_at=clock_timestamp()")

    def no_network(*args, **kwargs):
        pytest.fail("Local replay attempted a public request")

    monkeypatch.setattr(worker, "retrieve_document", no_network)
    monkeypatch.setattr(worker, "fetch_listing", no_network)
    request = worker.VerificationRequest(tender_id=tender, action="reprocess_saved")
    assert worker.enqueue(request)["queued"] == 1
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT verification_at FROM tenders").scalar_one() == checked
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == int(condition == "clear")
        if condition in {"manual", "mismatch"}:
            assert conn.exec_driver_sql("SELECT review_state FROM tenders").scalar_one() == "review"
        if condition in {"manual", "mixed", "mismatch"}:
            assert conn.exec_driver_sql("SELECT count(*) FROM verified_equipment_destinations").scalar_one() == 0
        if condition == "clear":
            assert read_tender_register(conn)[0].primary_disposition == "verified_active"
            assert conn.exec_driver_sql("SELECT review_state FROM tenders").scalar_one() == "confirmed"
            assert conn.exec_driver_sql("SELECT region_key FROM verified_equipment_destinations").scalar_one() == "punjab"
            assert conn.exec_driver_sql("""SELECT observed_at FROM verification_evidence
                WHERE field='delivery_item_binding'""").scalar_one() == acquired
            assert conn.exec_driver_sql("SELECT findings->>'parser_version' FROM document_files").scalar_one() == worker.PARSER_VERSION
    assert writer.read_protected_original(digest) == body


def test_gte_supersession_requires_later_matched_verified_extension(test_schema):
    migrate()
    from tests.test_stale_refresh import stale_bid

    tender = stale_bid()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""UPDATE tenders SET procurement_status='open',verification_at=now(),
            deadline='2099-12-31 17:00+05:30',deadline_date='2099-12-31',deadline_verified=true""")
        job = conn.execute(text("""INSERT INTO verification_jobs(tender_id,action)
            VALUES (:id,'verify') RETURNING id,tender_id"""), {"id": tender}).mappings().one()
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,state,url)
            VALUES (:id,'gem_status','complete',:url)"""), {"id": job["id"], "url": worker.gem.LISTING})
        now = conn.exec_driver_sql("SELECT now()").scalar_one()
        for field, value in (("gte_listed_end", "2099-12-29 17:00 IST"), ("ongoing_listing", REF),
                             ("effective_amendment_date", "2020-01-01"), ("gem_corrigendum_result", "extension"),
                             ("amended_deadline", "2099-12-31 17:00:00+05:30")):
            writer.evidence(conn, job, field, value, "Official row", value, worker.gem.LISTING, "d"*64, now)

        def check(active):
            assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == int(active)
            assert (read_tender_register(conn)[0].primary_disposition == "verified_active") == active

        check(False)
        conn.exec_driver_sql("UPDATE verification_evidence SET observed_at=now()-interval '1 day' WHERE field='gte_listed_end'")
        check(True)
        conn.exec_driver_sql("UPDATE verification_steps SET state='partial' WHERE kind='gem_status'")
        check(False)
        conn.exec_driver_sql("UPDATE verification_evidence SET value='2099-12-31' WHERE field='gte_listed_end'")
        check(True)
        conn.exec_driver_sql("UPDATE verification_evidence SET value='2099-12-31 17:01 IST' WHERE field='gte_listed_end'")
        check(False)


@pytest.mark.parametrize("totals", ["Total Quantity\n2\nTotal Quantity\n9", "Total Quantity: 9",
                                     "Total Quantity / कुल मात्रा: 9", "Total Quantity 9"])
def test_disagreeing_total_prevents_single_item_binding(totals):
    schedule = delivery_record("Stores, Punjab", "Page 3", quantity=2)
    result = extract_sections([("Page 1", COVER), ("Page 2", totals)], [], layout_destinations=[schedule])
    assert "item_description" not in result["destinations"][0]
    assert result["items"][0]["quantity"] is None
    if totals.startswith("Total Quantity\n2"):
        assert "Conflicting values for total_quantity in the same document." in result["notes"]
    else:
        assert result["fields"]["total_quantity"]["value"] == "9"
