"""Cross-workstream contracts that can be checked without a publisher or database."""
from datetime import datetime, timezone
from http.client import RemoteDisconnected
from urllib.request import Request
from uuid import uuid4

import pytest

from critical_app.adapters import ADAPTERS, FetchError, gem, public_http
from critical_app.canary_health import TARGETS, observation_state, outcome_alerts
from critical_app.source_capabilities import DIRECT_OPT_IN_SOURCES, SOURCE_REGISTRY, alternative_routes
from critical_app.source_requirements import REQUIRED


def test_canonical_registry_and_all_publication_checkpoints():
    required = [key for group in REQUIRED.values() for key, _ in group]
    assert len(required) == len(set(required)) == len(SOURCE_REGISTRY) == 91
    assert len(DIRECT_OPT_IN_SOURCES) == 10
    now = datetime.now(timezone.utc)
    for key, entry in SOURCE_REGISTRY.items():
        assert entry["url"].startswith("https://")
        assert entry["provenance"]
        for route in alternative_routes(key, {}, {}, {}, {}, now):
            assert route["publisher"] in SOURCE_REGISTRY
            assert route["url"].startswith("https://")
            assert route["last_successful_check"] is None


def test_canaries_are_bounded_and_do_not_invent_unreviewed_routes():
    assert set(TARGETS) == {
        "gmc-doon", "nhm-uttarakhand", "uttarakhand-health", "hnbumu",
        "hmscl", "gmsh-sector16", "bbmb-nangal",
    }
    for key, target in TARGETS.items():
        if target.page is not None:
            assert target.page in ADAPTERS[key].plan()
            assert target.page.number == 1
        else:
            assert target.mirrors


def test_canary_recovery_alert_and_listing_scope():
    target = TARGETS["hnbumu"]
    timestamp = datetime.now(timezone.utc)
    newest = {
        "status": "completed", "observation_count": 2, "added": [{"key": "new"}, {"key": "new"}],
        "completed_at": timestamp, "scan_id": uuid4(),
    }
    older = {"status": "failed", "attempts": 1, "error_code": "NETWORK_ERROR"}
    assert observation_state(newest, target)[0] == "reachable"
    recovered, alerts = outcome_alerts("hnbumu", target, [newest, older])
    assert recovered
    assert [a["kind"] for a in alerts] == ["recovered", "new_notices"]
    assert alerts[1]["count"] == 1
    assert outcome_alerts("hnbumu", target, [newest, dict(older, error_code="ADAPTER_ERROR")])[0] is False


@pytest.mark.parametrize("url", [gem.SEARCH, gem.ADVANCED_SEARCH])
def test_raw_gem_post_has_no_session_reset_to_retry(monkeypatch, url):
    waits, requests = [], []
    monkeypatch.setattr(public_http, "sleep", waits.append)

    class DroppedConnection:
        def open(self, request, timeout):
            requests.append(request)
            raise RemoteDisconnected("stale socket")

    with pytest.raises(FetchError) as error:
        gem.request_body(DroppedConnection(), Request(url, data=b"payload=test"), {"application/json"})
    assert error.value.error_code == "NETWORK_ERROR"
    assert waits == []
    assert len(requests) == 1
    if url == gem.SEARCH:
        assert requests[0].get_header("Connection") == "close"


@pytest.mark.parametrize("status,code", [(403, "ACCESS_DENIED"), (302, "REDIRECT_DISALLOWED")])
def test_gem_refusal_and_redirect_keep_publisher_pause(status, code):
    from email.message import Message
    from io import BytesIO
    from urllib.error import HTTPError

    headers = Message()
    headers["Retry-After"] = "900"

    class Refused:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, status, "Fixture refusal", headers, BytesIO())

    with pytest.raises(FetchError) as error:
        gem.request_body(Refused(), Request(gem.SEARCH, data=b"payload=test"), {"application/json"})
    assert error.value.error_code == code
    assert error.value.retry_after_seconds == 900


def test_canary_does_not_supersede_latest_automatic_retry():
    from unittest.mock import MagicMock

    from critical_app.canary_health import queue_canary
    from critical_app.scans import ScanConflict

    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.execute.return_value.fetchone.side_effect = [{"locked": True}, None, {"waiting": True}]
    with pytest.raises(ScanConflict, match="automatic retry work"):
        queue_canary(conn)
    assert cursor.execute.call_count == 3
    assert "retry_at IS NOT NULL" in cursor.execute.call_args.args[0]
