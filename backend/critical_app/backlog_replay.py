"""Operator-invoked bounded replay using the normal, fenced verification queues.

Run with the normal worker stopped, after an isolated release verification.
Without --run, this command only reads the database.
"""
import argparse
import json
import sys
from collections import Counter
from contextlib import redirect_stdout
from functools import partial
from time import monotonic

from sqlalchemy import text

from critical_app.database import database_engine
from critical_app.overview import read_tender_register
from critical_app.readiness import schema_ready

UNRESOLVED_DISPOSITIONS = frozenset({
    "awaiting_verification", "human_review", "buyer_clarification", "external_blocked",
    "historical_unverified", "likely_active",
})


def tender_counts(tenders):
    """Match the register's adjudication rather than raw or inferred legal status."""
    included = [tender for tender in tenders if tender.primary_disposition != "excluded"]
    return {
        "included_tenders": len(included),
        "unresolved_tenders": sum(t.primary_disposition in UNRESOLVED_DISPOSITIONS for t in included),
        "unverified_delivery": sum(t.geography_verification == "unverified" for t in included),
        "unknown_deadline": sum(t.deadline_verification == "unknown" for t in included),
        "verified_active": sum(t.effective_procurement_status == "verified_active" for t in included),
        "dispositions": dict(Counter(t.primary_disposition for t in included)),
    }


REQUIRED_REASONS = (
    "missing_equipment", "missing_target_delivery", "missing_exact_deadline", "stale_status",
    "expired_or_closed", "portal_blocked", "legal_or_amendment_hold",
)


def diagnostic_counts(tenders):
    """Count each requirement once per tender. A tender can have several gaps."""
    counts = Counter(dict.fromkeys(REQUIRED_REASONS, 0))
    for tender in tenders:
        counts.update(set(tender.active_gaps))
    return dict(counts)


def snapshot():
    with database_engine().begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if not schema_ready(conn):
            raise RuntimeError("The installed database schema has not reached the current migration head.")
        at = conn.scalar(text("SELECT transaction_timestamp()"))
        tenders = read_tender_register(conn, evaluated_at=at)
        result = tender_counts(tenders)
        result["unresolved_by_reason"] = diagnostic_counts(
            t for t in tenders if t.primary_disposition in UNRESOLVED_DISPOSITIONS
        )
        result["included_by_reason"] = diagnostic_counts(t for t in tenders if t.primary_disposition != "excluded")
        result["measured_at"] = at.isoformat()
        result["manual_attachments"] = conn.scalar(text("SELECT count(*) FROM attachment_inspections WHERE state='manual'"))
        result["manual_attachments_by_extraction"] = dict(conn.execute(text("""
            SELECT extraction_state,count(*) FROM attachment_inspections WHERE state='manual' GROUP BY extraction_state
        """)).all())
        result["verification_jobs"] = dict(conn.execute(text(
            "SELECT state,count(*) FROM verification_jobs GROUP BY state")).all())
        result["attachment_states"] = dict(conn.execute(text(
            "SELECT state,count(*) FROM attachment_inspections GROUP BY state")).all())
        return result


def check_quiescent(conn):
    """Avoid mixing measurement with an ordinary worker or a running scan."""
    busy = conn.scalar(text("""
        SELECT EXISTS (SELECT FROM scan_workers WHERE seen_at>now()-interval '45 seconds')
          OR EXISTS (SELECT FROM scans WHERE status IN ('queued','running','paused'))
          OR EXISTS (SELECT FROM scan_hosts WHERE lease_until>clock_timestamp())
          OR EXISTS (SELECT FROM verification_jobs WHERE state='running' AND lease_until>clock_timestamp())
          OR EXISTS (SELECT FROM attachment_inspections WHERE state='running' AND lease_until>clock_timestamp())
    """))
    if busy:
        raise RuntimeError("A worker, active scan or request lease is present. Stop the worker, settle the scan, and wait for live leases.")


def bounded_replay(verification_limit, attachment_limit, seconds, *, original_limit=0, manual_limit=0):
    from critical_app import attachment_recovery, auto_verify
    from critical_app.attachments import process_one_attachment, queue_local_ocr_recovery

    before = snapshot()
    started = monotonic()
    ocr_ready = bool(attachment_limit and attachment_recovery.local_ocr_recovery_ready())
    with database_engine().begin() as conn:
        check_quiescent(conn)
        originals = auto_verify.queue_saved_originals(conn, limit=original_limit) if original_limit else {}
        manual = attachment_recovery.queue_attributable_manual(conn, limit=manual_limit) if manual_limit else 0

    attempts = {"verification": 0, "attachment": 0}

    def run_units(name, limit, handler):
        attempts[name] = 0
        while attempts[name] < limit and monotonic() - started < seconds:
            if not handler():
                break
            attempts[name] += 1

    # Release the one-live-job constraint before selecting public rechecks.
    # Neither local lane can claim arbitrary network work.
    if original_limit:
        run_units("original", original_limit, partial(auto_verify.run_one_verification, saved_only=True))
    if manual_limit:
        run_units("manual", manual_limit, partial(process_one_attachment, local_manual_only=True))
    stale, queued = {}, {}
    if verification_limit and monotonic() - started < seconds:
        with database_engine().begin() as conn:
            check_quiescent(conn)
            stale = auto_verify.queue_stale_refresh(conn, limit=verification_limit)
            remaining = verification_limit - stale["queued"]
            if remaining:
                queued = auto_verify.reconcile_unverified_candidates(conn, limit=remaining, prioritize_closing=True)
        run_units("verification", verification_limit, partial(auto_verify.run_one_verification, public_only=True))
    # Queue local OCR after saved-original and manual replay so newly
    # reclassified ocr_required attachments are picked up in the same pass.
    queued_ocr = 0
    if ocr_ready and monotonic() - started < seconds:
        with database_engine().begin() as conn:
            check_quiescent(conn)
            queued_ocr = queue_local_ocr_recovery(conn, limit=attachment_limit)
        run_units("attachment", attachment_limit, partial(process_one_attachment, local_ocr_only=True))
    after = snapshot()
    fields = ("unresolved_tenders", "manual_attachments", "unverified_delivery", "unknown_deadline", "verified_active")
    return {
        "before": before, "after": after,
        "delta": {field: after[field] - before[field] for field in fields},
        "unresolved_delta_by_reason": {
            key: after["unresolved_by_reason"].get(key, 0) - before["unresolved_by_reason"].get(key, 0)
            for key in before.get("unresolved_by_reason", {}).keys() | after.get("unresolved_by_reason", {}).keys()
        },
        "queued_saved_originals": originals, "queued_manual_replay": manual, "queued_stale_refresh": stale,
        "queued_verification": queued, "queued_local_ocr": queued_ocr,
        "local_ocr_replay_ready": ocr_ready if attachment_limit else None,
        "worker_invocations": attempts,
        "elapsed_seconds": round(monotonic() - started, 2),
        "note": "An in-flight request or OCR unit may finish after the soft time budget. Unfinished queued work is retained.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Permit bounded work on existing official records, including reviewed public requests.")
    parser.add_argument("--verification-limit", type=int, default=12)
    parser.add_argument("--original-limit", type=int, default=0, help="Protected original replay steps (default: off).")
    parser.add_argument("--manual-limit", type=int, default=0, help="Attributable extracted attachment steps (default: off).")
    parser.add_argument("--attachment-limit", type=int, default=48,
                        help="Maximum protected PDFs to queue and local OCR worker invocations to run (default: 48).")
    parser.add_argument("--seconds", type=int, default=300)
    args = parser.parse_args()
    limits = (args.verification_limit, args.original_limit, args.manual_limit, args.attachment_limit)
    if not all(0 <= limit <= 100 for limit in limits) or not 1 <= args.seconds <= 900:
        parser.error("Limits must be 0–100 and time budget 1–900 seconds.")
    # Some local extraction libraries print startup notes. Preserve JSON stdout.
    with redirect_stdout(sys.stderr):
        result = bounded_replay(
            args.verification_limit, args.attachment_limit, args.seconds,
            original_limit=args.original_limit, manual_limit=args.manual_limit,
        ) if args.run else snapshot()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
