"""Offline worker checks. All queue and publisher operations are replaced."""

import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from critical_app import auto_verify, database, operations, scan_schedule
from critical_app import scans_worker as worker


@pytest.mark.parametrize("setting,default,maximum", [
    ("CRITICALCARE_VERIFY_WORKERS", 2, 3),
    ("CRITICALCARE_MAX_CONCURRENT_HOSTS", 8, 16),
])
def test_worker_limits(monkeypatch, setting, default, maximum):
    monkeypatch.delenv(setting, raising=False)
    assert database._worker_limit(setting, default, maximum) == default
    for value in (1, maximum):
        monkeypatch.setenv(setting, str(value))
        assert database._worker_limit(setting, default, maximum) == value
    for invalid in ("", "0", "-1", "1.5", "many", str(maximum + 1)):
        monkeypatch.setenv(setting, invalid)
        with pytest.raises(ValueError, match=setting):
            database._worker_limit(setting, default, maximum)


def test_dispatch_bounds_claims_and_drains_inflight_pages_on_shutdown(monkeypatch):
    stop, release, started = threading.Event(), threading.Event(), threading.Event()
    worker_id = uuid4()
    claimed, completed = [], []
    running = set()
    lock = threading.Lock()

    def claim(owner):
        assert owner == worker_id
        token = uuid4()
        claimed.append(token)
        return SimpleNamespace(token=token)

    def process(page):
        with lock:
            running.add(page.token)
            if len(running) == 2:
                started.set()
        release.wait(5)
        with lock:
            running.remove(page.token)
            completed.append(page.token)

    monkeypatch.setattr(worker, "MAX_CONCURRENT_HOSTS", 2)
    monkeypatch.setattr(worker, "claim_page", claim)
    monkeypatch.setattr(worker, "process_page", process)
    monkeypatch.setattr(worker, "renew_claims", Mock())
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(worker.dispatch_scans, worker_id, stop)
        try:
            assert started.wait(3)
            stop.set()
            assert len(claimed) == 2 and set(claimed) == running
            assert not task.done()
        finally:
            stop.set()
            release.set()
        task.result(timeout=5)
    assert set(completed) == set(claimed) and len(completed) == 2


class SingleTick(threading.Event):
    def wait(self, timeout=None):
        self.timeout = timeout
        self.set()
        return True


def test_schedule_and_reconciliation_share_one_timer(monkeypatch):
    stop = SingleTick()
    enqueue, reconcile, connection = Mock(), Mock(), object()
    monkeypatch.setattr(scan_schedule, "enqueue_due_scan", enqueue)
    monkeypatch.setattr(auto_verify, "reconcile_unverified_candidates", reconcile)
    monkeypatch.setattr(worker, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(connection)))
    worker.scheduled_work(stop)
    enqueue.assert_called_once_with()
    reconcile.assert_called_once_with(connection)
    assert stop.timeout == 30


def test_canary_failure_isolated_from_maintenance(monkeypatch, caplog):
    stop = SingleTick()
    maintenance = Mock()
    canary = Mock(side_effect=RuntimeError("health check unavailable"))
    monkeypatch.setattr(operations, "maintenance_tick", maintenance)
    monkeypatch.setitem(sys.modules, "critical_app.canary_health", SimpleNamespace(canary_tick=canary))
    worker.maintain(stop)
    maintenance.assert_called_once_with()
    canary.assert_called_once_with()
    assert stop.timeout == 60
    assert "Ordinary scans remain available" in caplog.text


def test_main_runs_one_scheduler_and_independent_verifiers(monkeypatch):
    handlers = {}
    connection = Mock()
    pulse = threading.Event()
    seen = []
    lock = threading.Lock()
    ready = threading.Event()

    def run(stop):
        with lock:
            seen.append(threading.current_thread().name)
            if len(seen) == 5:
                ready.set()
        stop.wait(5)

    def dispatch(owner, stop):
        assert ready.wait(3) and pulse.wait(3)
        handlers[signal.SIGTERM]()
        assert stop.is_set()
        connection.execute.assert_not_called()

    monkeypatch.setattr(worker, "VERIFY_WORKERS", 3)
    monkeypatch.setattr(signal, "signal", handlers.__setitem__)
    monkeypatch.setattr(worker, "transaction", lambda: nullcontext(connection))
    monkeypatch.setattr(worker, "heartbeat", lambda owner: pulse.set())
    for name in ("scheduled_work", "verify", "maintain"):
        monkeypatch.setattr(worker, name, run)
    monkeypatch.setattr(worker, "dispatch_scans", dispatch)
    worker.main()
    assert sorted(seen) == [
        "official-verification-1", "official-verification-2", "official-verification-3",
        "scan-schedule", "storage-maintenance",
    ]
    connection.execute.assert_called_once()
    assert "DELETE FROM scan_workers" in connection.execute.call_args.args[0]
