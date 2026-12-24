from io import BytesIO
from types import SimpleNamespace

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import browser_session, public_http
from tests.test_nic_organisation_listings import SOURCE, notice


def test_assisted_organisation_keeps_issuer_identity_and_published_count():
    adapter = ADAPTERS[SOURCE]
    page = adapter.plan_deep()[0]
    body = notice().replace('<table id="table">', '<table id="table" data-published-count="1">').encode()
    result = adapter.parse_assisted_listing(page, body)
    assert result.page == page and result.followups == () and result.reported_results == 1
    assert [row["reference"] for row in result.data] == ["2026_GMCC_148679_1"]

    with pytest.raises(FetchError, match="did not contain the selected official listing"):
        adapter.parse_assisted_listing(page, body.replace(b'data-published-count="1"', b'data-published-count="2"'))
    with pytest.raises(FetchError, match="did not contain the selected official listing"):
        adapter.parse_assisted_listing(page, body.replace(b"Directorate of Medical Education and Research", b"Wrong buyer"))
    cancelled_url = page.url.replace("FrontEndTendersByOrganisation", "WebCancelledTenderLists")
    assert not adapter.supports_assisted_listing(PageSpec(page.key, page.number, cancelled_url))


def test_assisted_robots_cannot_use_a_configured_fallback(monkeypatch):
    page = ADAPTERS[SOURCE].plan_deep()[0]
    monkeypatch.setenv("CRITICALCARE_ROBOTS_FALLBACK_HOSTS", "hptenders.gov.in")
    monkeypatch.setattr(public_http, "_last_policy", {"hptenders.gov.in": ""})
    monkeypatch.setattr(public_http, "public_get", lambda *args, **kwargs: b"<html>Publisher maintenance</html>")
    robots_url = "https://hptenders.gov.in/robots.txt"
    assert public_http.check_robots(page.url, robots_url) == ""
    with pytest.raises(FetchError) as error:
        public_http.check_robots(page.url, robots_url, strict=True)
    assert error.value.error_code == "ROBOTS_UNVERIFIED"
    assert error.value.host_restriction


def test_assisted_organisation_requires_review_if_robots_contains_path_exclusions():
    adapter = ADAPTERS[SOURCE]
    page = adapter.plan_deep()[0]
    with pytest.raises(FetchError) as error:
        browser_session.start("hptenders.gov.in", page, "User-agent: *\nDisallow: /private\n", None,
                              organisation=adapter.assisted_organisation(page))
    assert error.value.error_code == "ROBOTS_UNVERIFIED"


def test_assisted_legal_denial_keeps_the_publisher_status():
    process = SimpleNamespace(stdout=BytesIO(b'{"error":"denied","status":451}\n'))
    with pytest.raises(FetchError) as error:
        browser_session._read_message(process)
    assert (error.value.error_code, error.value.http_status) == ("LEGAL_ACCESS_DENIED", 451)


@pytest.mark.parametrize("status,code,kind", [(401, "AUTH_REQUIRED", "auth"), (407, "AUTH_REQUIRED", "auth"),
                                              (451, "LEGAL_ACCESS_DENIED", "denied"), (403, "ACCESS_DENIED", "denied")])
def test_assisted_access_restriction_retains_publisher_delay(status, code, kind):
    import json
    process = SimpleNamespace(stdout=BytesIO((json.dumps({"error": kind, "status": status, "delay": 180}) + "\n").encode()))
    with pytest.raises(FetchError) as error:
        browser_session._read_message(process)
    assert (error.value.error_code, error.value.http_status, error.value.retry_after_seconds) == (code, status, 180)


def test_reviewed_robots_fallback_needs_prior_rules_and_preserves_exclusions(monkeypatch):
    url = "https://chdpr.gov.in/advertisments/tenders"
    robots = "https://chdpr.gov.in/robots.txt"
    monkeypatch.setenv("CRITICALCARE_ROBOTS_FALLBACK_HOSTS", "chdpr.gov.in")
    monkeypatch.setattr(public_http, "_last_policy", {})

    def unavailable(*args, **kwargs):
        raise FetchError("HTTP_ERROR", "Server error", http_status=500)

    monkeypatch.setattr(public_http, "public_get", unavailable)
    with pytest.raises(FetchError, match=r"robots.txt \(HTTP 500\)") as caught:
        public_http.check_robots(url, robots)
    assert caught.value.http_status == 500 and caught.value.host_restriction
    monkeypatch.setattr(public_http, "public_get", lambda *a, **kw: b"User-agent: *\nDisallow: /advertisments")
    public_http.check_robots("https://chdpr.gov.in/", robots, strict=True)
    monkeypatch.setattr(public_http, "public_get", unavailable)
    with pytest.raises(FetchError) as caught:
        public_http.check_robots(url, robots)
    assert caught.value.error_code == "ROBOTS_DISALLOWED"


def test_assisted_ca_is_exact_host_pinned_and_fail_closed(monkeypatch, tmp_path):
    import json
    import re
    import ssl
    from hashlib import sha256
    from pathlib import Path

    url = "https://hptenders.gov.in/nicgep/app"
    path = tmp_path / "reviewed.pem"
    roots = Path(ssl.get_default_verify_paths().cafile or "/etc/ssl/cert.pem").read_bytes()
    pem = re.search(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", roots, re.S)[0]
    path.write_bytes(pem)
    monkeypatch.setenv("CRITICALCARE_CA_BUNDLES", json.dumps({
        "hptenders.gov.in": {"path": str(path), "sha256": sha256(pem).hexdigest()},
    }))
    assert public_http.publisher_ca_pem("https://other.invalid/") is None
    ctx = public_http.tls_context_for(url)
    assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
    captured = []
    monkeypatch.setattr(browser_session, "_sessions", {})
    monkeypatch.setattr(browser_session.threading, "Thread", lambda **kw: SimpleNamespace(
        start=lambda: captured.append(kw["args"][1])))
    page = PageSpec("latest-home", 1, url)
    browser_session.start("hptenders.gov.in", page, "", None)
    assert captured[0]["publisherCA"] == {"host": "hptenders.gov.in", "pem": pem.decode()}
    path.write_bytes(pem + b"\n")
    with pytest.raises(FetchError) as error:
        browser_session.start("hptenders.gov.in", page, "", None)
    assert error.value.error_code == "TLS_VERIFICATION_FAILED" and len(captured) == 1
