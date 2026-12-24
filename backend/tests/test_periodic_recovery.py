import socket
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import SQLAlchemyError

from critical_app import attachment_recovery, auto_verify, documents, scan_schedule, scans_worker


def test_local_recovery_has_independent_cadence_and_survives_database_error(monkeypatch, caplog):
    ticks = 0
    attempts = []

    def advance(seconds):
        nonlocal ticks
        ticks += seconds

    def recover():
        attempts.append(ticks)
        if len(attempts) == 1:
            raise SQLAlchemyError("database unavailable")

    refresh = Mock()
    monkeypatch.setattr(scans_worker, "monotonic", lambda: ticks)
    monkeypatch.setattr(scans_worker, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(None)))
    monkeypatch.setattr(scan_schedule, "enqueue_due_scan", lambda: None)
    monkeypatch.setattr(auto_verify, "reconcile_unverified_candidates", lambda conn: None)
    monkeypatch.setattr(auto_verify, "queue_stale_refresh", refresh)
    monkeypatch.setattr(scans_worker, "queue_idle_local_recovery", recover)
    scans_worker.scheduled_work(SimpleNamespace(is_set=lambda: ticks > 4800, wait=advance))
    assert attempts == [1200, 4800]
    assert "Local replay scheduling unavailable" in caplog.text
    assert refresh.call_count == 6


@pytest.mark.parametrize("space,locked,busy,ocr,limits", [
    (False, True, False, True, []),
    (True, False, False, True, []),
    (True, True, True, True, []),
    (True, True, False, False, [4, 8]),
    (True, True, False, True, [4, 8, 4]),
])
def test_idle_pass_runs_only_protected_queue_sql(monkeypatch, space, locked, busy, ocr, limits):
    def forbidden(*args, **kwargs):
        pytest.fail("The local scheduler must not connect externally or execute a worker")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(auto_verify, "run_one_verification", forbidden)
    monkeypatch.setattr(auto_verify, "queue_stale_refresh", forbidden)
    monkeypatch.setattr(attachment_recovery, "local_ocr_recovery_ready", lambda: ocr)
    monkeypatch.setattr(documents, "document_space_available", lambda: space)
    conn = Mock()
    conn.scalar.side_effect = [locked, busy]
    conn.execute.return_value.mappings.return_value.one.return_value = {"eligible": 0, "queued": 0}
    engine = Mock()
    engine.begin.return_value = nullcontext(conn)
    monkeypatch.setattr(scans_worker, "database_engine", lambda: engine)
    scans_worker.queue_idle_local_recovery()
    if not space:
        engine.begin.assert_not_called()
    else:
        assert "pg_try_advisory_xact_lock(712054303)" in str(conn.scalar.call_args_list[0].args[0])
        if locked:
            idle_sql = str(conn.scalar.call_args.args[0])
            assert all(table in idle_sql for table in ("scans", "verification_jobs", "attachment_inspections"))
    calls = [call.args for call in conn.execute.call_args_list if len(call.args) == 2]
    assert [params["limit"] for _, params in calls] == limits
    if limits:
        original, manual = (str(query) for query, _ in calls[:2])
        assert "'reprocess_saved'" in original and "manual_review_decisions" in original
        assert "parser_version" in original and "e.digest" in original
        assert calls[1][1]["version"] == attachment_recovery.MANUAL_REPLAY_VERSION
        for query, _ in calls[1:]:
            assert "a.digest IS NOT NULL" in str(query) and "attachment_review_decisions" in str(query)
            assert "SKIP LOCKED" in str(query)
        if ocr:
            assert calls[2][1]["ocr"] == attachment_recovery.BILINGUAL_OCR_RECOVERY_VERSION
