from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from critical_app import attachment_recovery, attachments, auto_verify, backlog_replay
from critical_app.attachment_ocr import BILINGUAL_OCR_RECOVERY_VERSION
from critical_app.backlog_replay import tender_counts


def notice(disposition, *, geography="unverified", deadline="unknown", status="unknown"):
    return SimpleNamespace(primary_disposition=disposition, geography_verification=geography,
                           deadline_verification=deadline, effective_procurement_status=status)


def test_register_backlog_counts_use_adjudicated_nonexcluded_records():
    result = tender_counts([
        notice("awaiting_verification"),
        notice("external_blocked", deadline="date_only"),
        notice("verified_active", geography="verified", deadline="exact", status="verified_active"),
        notice("outside_target", geography="outside_target", deadline="exact"),
        notice("excluded"),
    ])
    assert result == {
        "included_tenders": 4, "unresolved_tenders": 2, "unverified_delivery": 2,
        "unknown_deadline": 1, "verified_active": 1,
        "dispositions": {"awaiting_verification": 1, "external_blocked": 1,
                         "verified_active": 1, "outside_target": 1},
    }


def test_queue_local_ocr_requires_models_and_space_and_limits_protected_candidates(monkeypatch):
    ready = False
    space = True
    calls = []

    def execute(query, parameters):
        calls.append((str(query), parameters))
        return SimpleNamespace(rowcount=3)

    conn = SimpleNamespace(execute=execute)
    monkeypatch.setattr(attachment_recovery, "bilingual_ocr_ready", lambda: ready)
    monkeypatch.setattr(attachment_recovery, "document_space_available", lambda: space)
    assert attachment_recovery.queue_local_ocr_recovery(conn, limit=3) == 0
    ready, space = True, False
    assert attachment_recovery.queue_local_ocr_recovery(conn, limit=3) == 0
    space = True
    assert attachment_recovery.queue_local_ocr_recovery(conn, limit=0) == 0
    assert calls == []
    assert attachment_recovery.queue_local_ocr_recovery(conn, limit=3) == 3
    (query, parameters), = calls
    assert parameters == {"limit": 3, "ocr": BILINGUAL_OCR_RECOVERY_VERSION}
    assert "JOIN document_files f ON f.digest=a.digest" in query
    assert "attachment_review_decisions" in query and "a.duplicate_of IS NULL" in query
    assert "LIMIT :limit FOR UPDATE OF a SKIP LOCKED" in query


def test_bounded_replay_spends_attachment_budget_only_on_local_ocr(monkeypatch):
    counts = {field: 0 for field in ("unresolved_tenders", "manual_attachments", "unverified_delivery",
                                     "unknown_deadline", "verified_active")}
    monkeypatch.setattr(backlog_replay, "snapshot", lambda: counts)
    monkeypatch.setattr(backlog_replay, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext("conn")))
    monkeypatch.setattr(backlog_replay, "check_quiescent", lambda conn: None)
    monkeypatch.setattr(backlog_replay, "monotonic", lambda: 0)
    monkeypatch.setattr(auto_verify, "run_one_verification", lambda: False)
    monkeypatch.setattr(attachments, "queue_local_ocr_recovery", lambda conn, limit: limit)
    monkeypatch.setattr(attachment_recovery, "local_ocr_recovery_ready", lambda: True)
    claims = []

    def process(*, local_ocr_only=False):
        claims.append(local_ocr_only)
        return True

    monkeypatch.setattr(attachments, "process_one_attachment", process)
    result = backlog_replay.bounded_replay(verification_limit=0, attachment_limit=3, seconds=1)
    assert result["queued_local_ocr"] == 3
    assert result["local_ocr_replay_ready"] is True
    assert result["worker_invocations"] == {"verification": 0, "attachment": 3}
    assert claims == [True, True, True]

    claims.clear()
    monkeypatch.setattr(attachment_recovery, "local_ocr_recovery_ready", lambda: False)
    result = backlog_replay.bounded_replay(verification_limit=0, attachment_limit=3, seconds=1)
    assert result["local_ocr_replay_ready"] is False
    assert result["queued_local_ocr"] == result["worker_invocations"]["attachment"] == 0
    assert claims == []


@pytest.mark.parametrize(("available", "unit_seconds", "expected_work", "expected_polls"), [
    (0, 0, 0, 1),  # Empty on first poll.
    (2, 0, 2, 3),  # Drained before the cap.
    (5, 0, 3, 3),  # More work remains at the cap.
    (5, 1, 2, 2),  # No new claim at the exact deadline.
])
def test_replay_counts_only_work_within_limits(monkeypatch, available, unit_seconds, expected_work, expected_polls):
    counts = {field: 0 for field in ("unresolved_tenders", "manual_attachments", "unverified_delivery",
                                     "unknown_deadline", "verified_active")}
    monkeypatch.setattr(backlog_replay, "snapshot", lambda: counts)
    monkeypatch.setattr(backlog_replay, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext("conn")))
    monkeypatch.setattr(backlog_replay, "check_quiescent", lambda conn: None)
    monkeypatch.setattr(auto_verify, "queue_saved_originals", lambda conn, limit: {"queued": min(limit, available)})
    polls = 0
    monkeypatch.setattr(backlog_replay, "monotonic", lambda: polls * unit_seconds)

    def process(*, saved_only):
        nonlocal polls
        assert saved_only
        polls += 1
        return polls <= available

    monkeypatch.setattr(auto_verify, "run_one_verification", process)
    result = backlog_replay.bounded_replay(verification_limit=0, attachment_limit=0, seconds=2, original_limit=3)
    assert result["worker_invocations"] == {"original": expected_work, "verification": 0, "attachment": 0}
    assert polls == expected_polls


def test_local_ocr_claim_excludes_other_queued_jobs_and_skips_host_slot(monkeypatch):
    queries = []

    def execute(query, parameters):
        queries.append((str(query), parameters))
        return SimpleNamespace(rowcount=0, mappings=lambda: SimpleNamespace(one_or_none=lambda: None))

    conn = SimpleNamespace(execute=execute)
    monkeypatch.setattr(attachments, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(conn)))
    assert attachments.claim_attachment(local_ocr_only=True) is None
    (_, expired), (query, candidates) = queries
    assert expired["ocr_only"]
    assert candidates == {"can_fetch": False, "ocr_only": True, "bilingual": BILINGUAL_OCR_RECOVERY_VERSION}
    assert "a.digest IS NOT NULL AND a.recovery_method=:bilingual" in query


def test_bounded_replay_runs_saved_first_and_shares_public_budget(monkeypatch):
    base = {field: 0 for field in ("unresolved_tenders", "manual_attachments", "unverified_delivery",
                                   "unknown_deadline", "verified_active")}
    snapshots = iter([base | {"unresolved_by_reason": {"stale_status": 2}},
                      base | {"unresolved_by_reason": {"stale_status": 1, "ocr_required": 1}}])
    calls = []
    monkeypatch.setattr(backlog_replay, "snapshot", lambda: next(snapshots))
    monkeypatch.setattr(backlog_replay, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext("conn")))
    monkeypatch.setattr(backlog_replay, "check_quiescent", lambda conn: None)
    monkeypatch.setattr(attachment_recovery, "local_ocr_recovery_ready", lambda: True)
    monkeypatch.setattr(attachments, "queue_local_ocr_recovery", lambda conn, limit: limit)
    monkeypatch.setattr(attachment_recovery, "queue_attributable_manual", lambda conn, limit: limit)
    monkeypatch.setattr(auto_verify, "queue_saved_originals", lambda conn, limit: {"queued": limit})
    monkeypatch.setattr(auto_verify, "run_one_verification", lambda **flags: calls.append(flags) is None)
    monkeypatch.setattr(attachments, "process_one_attachment", lambda **flags: calls.append(flags) is None)

    def stale(conn, limit):
        assert calls == [{"saved_only": True}, {"local_manual_only": True}]
        assert limit == 3
        return {"eligible": 2, "queued": 2}

    monkeypatch.setattr(auto_verify, "queue_stale_refresh", stale)
    monkeypatch.setattr(auto_verify, "reconcile_unverified_candidates",
                        lambda conn, limit, prioritize_closing: {"queued": limit})
    result = backlog_replay.bounded_replay(3, 2, 60, original_limit=1, manual_limit=1)
    assert result["queued_verification"] == {"queued": 1}
    assert result["unresolved_delta_by_reason"] == {"stale_status": -1, "ocr_required": 1}
    assert calls[2:] == [{"public_only": True}] * 3 + [{"local_ocr_only": True}] * 2
    assert result["worker_invocations"] == {"original": 1, "manual": 1, "verification": 3, "attachment": 2}


def test_bounded_replay_queues_local_ocr_after_original_and_manual_replay(monkeypatch):
    counts = {field: 0 for field in ("unresolved_tenders", "manual_attachments", "unverified_delivery",
                                     "unknown_deadline", "verified_active")}
    events = []
    monkeypatch.setattr(backlog_replay, "snapshot", lambda: counts)
    monkeypatch.setattr(backlog_replay, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext("conn")))
    monkeypatch.setattr(backlog_replay, "check_quiescent", lambda conn: None)
    monkeypatch.setattr(backlog_replay, "monotonic", lambda: 0)
    monkeypatch.setattr(attachment_recovery, "local_ocr_recovery_ready", lambda: True)
    monkeypatch.setattr(auto_verify, "queue_saved_originals", lambda conn, limit: {"queued": 1})
    monkeypatch.setattr(attachment_recovery, "queue_attributable_manual", lambda conn, limit: 1)

    def queue_ocr(conn, limit):
        events.append("queue_ocr")
        return 2

    def run_verify(**flags):
        events.append(("verify", flags))
        return True

    def run_attachment(**flags):
        events.append(("attachment", flags))
        return True

    monkeypatch.setattr(attachments, "queue_local_ocr_recovery", queue_ocr)
    monkeypatch.setattr(auto_verify, "run_one_verification", run_verify)
    monkeypatch.setattr(attachments, "process_one_attachment", run_attachment)

    result = backlog_replay.bounded_replay(0, 2, 60, original_limit=1, manual_limit=1)

    assert events == [
        ("verify", {"saved_only": True}),
        ("attachment", {"local_manual_only": True}),
        "queue_ocr",
        ("attachment", {"local_ocr_only": True}),
        ("attachment", {"local_ocr_only": True}),
    ]
    assert result["queued_local_ocr"] == 2
    assert result["worker_invocations"] == {"original": 1, "manual": 1, "verification": 0, "attachment": 2}
