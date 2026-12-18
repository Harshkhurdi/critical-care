from email.message import Message
from hashlib import sha256
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener
from urllib.response import addinfourl

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import listings, public_http
from critical_app.adapters.bilaspur import HEADERS, parse_bilaspur
from critical_app.adapters.nic_portal import parse_nic_home
from critical_app.database import database_engine
from tests.test_foundation import migrate, test_schema  # noqa: F401


BILASPUR_HTML = (
    '<table id="procurementTable"><thead><tr>'
    + "".join(f"<th>{column}</th>" for column in HEADERS)
    + "</tr></thead><tbody><tr><td>1</td><td>AIIMBL/EXAMPLE/01</td>"
    "<td>Ventilator GEM/2026/B/1234</td><td>-</td><td>01-11-2026</td>"
    "<td>04-11-2026</td><td>06-11-2026</td><td>"
    '<a href="/sites/default/files/2026-11/specification.pdf">Notice</a>'
    '<a href="/sites/default/files/2026-11/corrigendum.pdf">Amendment</a>'
    '<a href="https://other.invalid/a.pdf">Unverified host</a>'
    "</td><td></td></tr></tbody></table>"
)


def listing_table(table_id, title, ref, token):
    return (
        f'<table id="{table_id}"><tr>'
        f'<td><a href="?session=T&amp;sp={token}">{title}</a></td><td>{ref}</td>'
        "<td>01-Dec-2026 02:00 PM</td><td>02-Dec-2026 05:30 PM</td></tr></table>"
    )


def test_bilaspur_uses_public_pagination_and_keeps_unverified_listing_dates():
    adapter = ADAPTERS["aiims-bilaspur"]
    assert len(adapter.plan()) == 3
    assert adapter.plan_deep()[:3] == adapter.plan()
    assert [page.url.split("?")[1] for page in adapter.plan_deep()[3:]] == ["page=1", "page=1"]
    first, = parse_bilaspur(BILASPUR_HTML, adapter.plan()[0])
    second, = parse_bilaspur(BILASPUR_HTML, adapter.plan_deep()[3])
    assert first["key"] == second["key"]
    assert first["reference"] == "GEM/2026/B/1234"
    assert first["categories"] == ["VENTILATORS"]
    assert first["listed_end_date"] == "2026-11-04"
    assert first["listed_extension_date"] == "2026-11-06"
    assert first["url"].endswith("specification.pdf")
    assert [link["url"].rsplit("/", 1)[-1] for link in first["linked_notices"]] == ["corrigendum.pdf"]
    assert "title" not in first
    with pytest.raises(ValueError):
        parse_bilaspur(BILASPUR_HTML.replace("End Date", "Deadline"), adapter.plan()[0])


def test_nic_rolling_sample_ignores_session_keys_and_row_ordinal():
    page = ADAPTERS["punjab-eproc"].plan()[0]
    html = listing_table("activeTenders", "1. Syringe pumps", "REF/001", "ephemeral")
    html += listing_table("activeCorrigendums", "1. Ventilator amendment", "REF/002", "ec1")
    first, correction = parse_nic_home(html, page)
    reordered, _ = parse_nic_home(html.replace("1. Syringe", "9. Syringe").replace("ephemeral", "new"), page)
    assert first == reordered
    assert first["reference"] == "REF/001"
    assert first["categories"] == ["INFUSION_PUMPS"]
    assert first["listed_closing"] == "2026-12-01T14:00:00+05:30"
    assert first["url"] == page.url
    assert correction["kind"] == "corrigendum"
    assert correction["categories"] == []


def test_nic_rolling_sample_keeps_jammu_equipment_and_generic_purchase_candidates():
    page = ADAPTERS["jk-etenders"].plan()[0]
    html = listing_table("activeTenders", "1. Supply of medical equipment for AIIMS Vijaypur, Jammu", "REF/001", "t1")
    html += listing_table("activeCorrigendums", "1. Supply of medical equipment", "REF/002", "c1")
    original, correction = parse_nic_home(html, page)
    assert original["potential_medical"] is True
    assert correction["categories"] == [] and "potential_medical" not in correction


def test_registry_limits_fetch_to_verified_urls(monkeypatch):
    assert "aiims-jammu" not in ADAPTERS
    assert "gem" in ADAPTERS
    assert "aiims-bathinda" not in ADAPTERS
    adapter = ADAPTERS["aiims-bilaspur"]
    page = adapter.plan()[0]
    calls = []
    monkeypatch.setattr(listings, "check_robots", lambda url, robots_url: calls.append(robots_url))
    def listing_get(url, **_):
        calls.append(url)
        return BILASPUR_HTML.encode()
    monkeypatch.setattr(listings, "public_get", listing_get)
    with pytest.raises(FetchError) as error:
        adapter.fetch(PageSpec(page.key, page.number, "https://other.invalid/"))
    assert error.value.error_code == "UNSUPPORTED_PAGE"
    assert calls == []
    fetched = adapter.fetch(page)
    assert fetched.content_fingerprint == sha256(BILASPUR_HTML.encode()).hexdigest()
    assert fetched.byte_length == len(BILASPUR_HTML.encode())
    assert calls == ["https://aiimsbilaspur.edu.in/robots.txt", page.url]


@pytest.mark.parametrize(("html", "code"), [
    ("<h1>Form changed</h1>", "PARSE_ERROR"),
    ('<input type="hidden" name="captcha_token">', "PARSE_ERROR"),
    ('<input name="captcha" placeholder="Enter CAPTCHA">', "CAPTCHA_REQUIRED"),
])
def test_distinguishes_layout_failures_from_captcha(monkeypatch, html, code):
    adapter = ADAPTERS["aiims-bilaspur"]
    monkeypatch.setattr(listings, "check_robots", lambda *args: None)
    monkeypatch.setattr(listings, "public_get", lambda *args, **kwargs: html.encode())
    with pytest.raises(FetchError) as error:
        adapter.fetch(adapter.plan()[0])
    assert error.value.error_code == code


def test_robots_merges_groups_and_honors_query_match(monkeypatch):
    robots = b"User-agent: *\nAllow: /\n\nUser-agent: *\nDisallow: /listing?page=1$\n"
    monkeypatch.setattr(public_http, "public_get", lambda *args, **kwargs: robots)
    public_http.check_robots("https://example.invalid/listing", "https://example.invalid/robots.txt")
    with pytest.raises(FetchError) as error:
        public_http.check_robots("https://example.invalid/listing?page=1", "https://example.invalid/robots.txt")
    assert error.value.error_code == "ROBOTS_DISALLOWED"


@pytest.mark.parametrize(("status", "error_code"), [(404, None), (401, "ROBOTS_UNVERIFIED"), (503, "HTTP_ERROR")])
def test_robots_only_allows_observed_missing_file(monkeypatch, status, error_code):
    def get_missing(*args, **kwargs):
        raise FetchError("HTTP_ERROR", "test", http_status=status)
    monkeypatch.setattr(public_http, "public_get", get_missing)
    if error_code is None:
        public_http.check_robots("https://example.invalid/listing", "https://example.invalid/robots.txt")
    else:
        with pytest.raises(FetchError) as error:
            public_http.check_robots("https://example.invalid/listing", "https://example.invalid/robots.txt")
        assert error.value.error_code == error_code


@pytest.mark.parametrize(("status", "html", "code"), [
    (429, "Rate limits", "RATE_LIMITED"),
    (403, "Access denied", "ACCESS_DENIED"),
    (403, '<input name="captcha">', "CAPTCHA_REQUIRED"),
    (302, "Redirect", "REDIRECT_DISALLOWED"),
])
def test_public_fetch_reports_status_without_retry_or_redirect(monkeypatch, status, html, code):
    calls = []
    class Opener:
        def open(self, request, *, timeout):
            calls.append((request.get_method(), request.get_header("User-agent"), timeout))
            headers = Message()
            headers["Content-Type"] = "text/html"
            if status == 429:
                headers["Retry-After"] = "61"
            raise HTTPError(request.full_url, status, "test", headers, BytesIO(html.encode()))
    monkeypatch.setattr(public_http, "build_opener", lambda *handlers: Opener())
    with pytest.raises(FetchError) as error:
        public_http.public_get("https://example.invalid/listing", content_type="text/html", limit=2_000)
    assert error.value.error_code == code
    assert error.value.http_status == status
    if status == 429:
        assert error.value.retry_after_seconds == 61
    assert calls == [("GET", public_http.USER_AGENT, public_http.SOCKET_TIMEOUT)]


@pytest.mark.parametrize(("endpoint", "status", "location", "maintenance"), [
    ("hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page", 302, "/Announcement.html", True),
    ("eprocure.gov.in/eprocure/app", 302, "https://EPROCURE.GOV.IN/Announcement.html", True),
    ("eprocure.gov.in/epublish/app", 307, "/Announcement.html", True),
    ("eprocure.gov.in/eprocure/app", 302, "https://other.invalid/Announcement.html", False),
    ("eprocure.gov.in/eprocure/app", 302, "http://eprocure.gov.in/Announcement.html", False),
    ("eprocure.gov.in/eprocure/app", 302, "/other/Announcement.html", False),
    ("eprocure.gov.in/eprocure/app", 302, "/Announcement.html?next=app", False),
    ("eprocure.gov.in/eprocure/app", 302, "https://[bad/Announcement.html", False),
    ("eprocure.gov.in/eprocure/app", 304, "/Announcement.html", False),
    ("eprocure.gov.in/other/listing", 302, "/Announcement.html", False),
    ("other.invalid/nicgep/app", 302, "/Announcement.html", False),
])
def test_nic_redirect_uses_the_exact_same_origin_maintenance_endpoint(endpoint, status, location, maintenance):
    url = f"https://{endpoint}"
    requests = []

    class RedirectResponse(HTTPSHandler):
        def https_open(self, request):
            requests.append(request.full_url)
            headers = Message()
            headers["Location"] = location
            response = addinfourl(BytesIO(b""), headers, request.full_url, status)
            response.msg = "test redirect"
            return response

    opener = build_opener(ProxyHandler({}), RedirectResponse(), public_http.NoRedirect())
    with pytest.raises(FetchError) as error:
        public_http.public_get(url, content_type="text/html", limit=2_000, opener=opener)

    assert error.value.error_code == "REDIRECT_DISALLOWED"
    assert error.value.http_status == status
    assert ("maintenance announcement" in str(error.value)) == maintenance
    assert requests == [url]


def test_stream_size_cap_even_without_a_declared_content_length():
    response = BytesIO(b"listing data too long")
    response.headers = Message()
    with pytest.raises(FetchError) as error:
        public_http.read_body(response, 10, public_http.monotonic() + 5)
    assert error.value.error_code == "RESPONSE_TOO_LARGE"


def test_persistence_is_idempotent_and_caller_transactional(test_schema, monkeypatch):
    migrate()
    adapter = ADAPTERS["aiims-bilaspur"]
    page = adapter.plan()[0]
    monkeypatch.setattr(listings, "check_robots", lambda *args: None)
    monkeypatch.setattr(listings, "public_get", lambda *args, **kwargs: BILASPUR_HTML.encode())
    fetched = adapter.fetch(page)
    engine = database_engine()
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sources (key, name, url) VALUES ('aiims-bilaspur', 'Fixture', %s) ON CONFLICT DO NOTHING",
            (page.url,),
        )
    with engine.connect() as connection:
        initial = adapter.persist(connection.connection.driver_connection, fetched)
        assert initial.candidates == initial.observation_count == 1
        connection.connection.driver_connection.rollback()
    with engine.begin() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM tenders").scalar_one() == 0
        first = adapter.persist(connection.connection.driver_connection, fetched)
        again = adapter.persist(connection.connection.driver_connection, fetched)
        assert first.tender_ids == again.tender_ids
        assert len(first.tender_ids) == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM source_observations").scalar_one() == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM tender_items").scalar_one() == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
        assert connection.exec_driver_sql("SELECT count(*) FROM tender_regions").scalar_one() == 0
        assert connection.exec_driver_sql(
            "SELECT review_state, deadline, deadline_verified, procurement_status FROM tenders"
        ).one() == ("review", None, False, "unknown")
