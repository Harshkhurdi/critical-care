from urllib.parse import urlsplit
from unittest.mock import Mock
from uuid import uuid4

import pytest

from critical_app import scans, scans_worker
from critical_app.canary_health import TARGETS, access_plan
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_canary_reports_unreviewed_direct_listings_as_unprobed():
    keys = {"gmc-doon", "nhm-uttarakhand", "uttarakhand-health", "bbmb-nangal"}
    cursor = Mock()
    cursor.execute.return_value = [
        {"key": key, "status": "manual_only", "direct_opt_in": False, "detail": "Earlier source observation"}
        for key in keys
    ]

    pages, exclusions = access_plan(cursor)

    assert pages == {}
    for key in keys:
        state, detail = exclusions[key]
        assert state == "not_probed"
        assert "No reviewed direct canary" in detail
        assert TARGETS[key].mirrors


@pytest.mark.parametrize("hold", ["host", "exact_route", "sibling_route", None])
def test_canary_respects_listing_holds_and_keeps_eligible_retry_priority(test_schema, client, hold):
    migrate()
    hmscl = TARGETS["hmscl"].page
    hnbumu = TARGETS["hnbumu"].page
    host = urlsplit(hmscl.url).hostname
    with scans.transaction() as conn:
        conn.execute("""INSERT INTO sources(key,name,url) VALUES
            ('hmscl','HMSCL',%s),('hnbumu','HNBUMU',%s)""", (hmscl.url, hnbumu.url))
        old_scan = scans.start_scan(conn, page_plan={"hmscl": [hmscl]})
        conn.execute("""UPDATE scan_pages SET status='failed',retryable=true,attempts=1,
            error_code='RATE_LIMITED',http_status=429,retry_at=now()+interval '1 hour'
            WHERE scan_id=%s""", (old_scan,))
        scans.settle(conn, old_scan, "queued")
        if hold == "host":
            conn.execute("UPDATE scan_hosts SET block_code='ROBOTS_DISALLOWED' WHERE host=%s", (host,))
        elif hold in {"exact_route", "sibling_route"}:
            url = hmscl.url if hold == "exact_route" else hmscl.url + "&sibling=1"
            conn.execute("""INSERT INTO portal_listing_holds
                (host,source_key,page_key,url,method,block_code,cooldown_until)
                VALUES (%s,'hmscl',%s,%s,'GET','ACCESS_DENIED',now()+interval '1 day')""",
                (host, hmscl.key, url))

    response = client.post("/coverage/canaries/check", json={})
    if hold in {"host", "exact_route"}:
        assert response.status_code == 202, response.text
        assert response.json()["sources"] == ["hnbumu"]
        claim = scans_worker.claim_page(uuid4())
        assert claim is not None and claim.source_key == "hnbumu"
        with scans.transaction() as conn:
            page = conn.execute("""SELECT error_code,retryable,attempts FROM scan_pages
                WHERE scan_id=%s AND source_key='hmscl'""", (old_scan,)).fetchone()
            assert page == ("RATE_LIMITED", True, 1)
            if hold == "host":
                assert conn.execute("SELECT block_code FROM scan_hosts WHERE host=%s", (host,)).fetchone() == (
                    "ROBOTS_DISALLOWED",)
            else:
                assert conn.execute("SELECT cleared_at FROM portal_listing_holds WHERE host=%s", (host,)).fetchone() == (None,)
    else:
        assert response.status_code == 409, response.text
        assert "automatic retry work" in response.json()["detail"]
