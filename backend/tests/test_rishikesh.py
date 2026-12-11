import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec, listings
from critical_app.adapters.rishikesh import LISTING, ORIGIN, parse_rishikesh
from critical_app.database import database_engine
from tests.test_foundation import migrate, test_schema  # noqa: F401


def tender_row(reference, notice, start, deadline, links=""):
    return f"<tr><td>{reference}</td><td>{notice}</td><td>{start}</td><td>{deadline}</td><td>{links}</td></tr>"


def tender_table(*rows):
    return (
        '<table border="1" cellspacing="0" cellpadding="0">'
        "<tr><th>Tender Reference</th><th>Download Tender Document</th><th>Start Date</th>"
        "<th>Last Date</th><th>Related Links</th></tr>"
        + "".join(rows) + "</table>"
    )


def test_rishikesh_records_source_dates_and_named_amendments():
    page, = ADAPTERS["aiims-rishikesh"].plan()
    html = tender_table(tender_row(
        "GEM/2026/B/999",
        '<a href="/images/upload_documents/notice.pdf">Procurement of infusion pumps</a>',
        "27-11-2026", "03-12-2026",
        '<p><a href="/images/upload_documents/extension.pdf"><strong>Bid Extension</strong> Date</a></p>'
        '<p><a href="/images/upload_documents/cancellation.PDF">Cancellation Notice</a></p>'
        '<a href="/images/upload_documents/extension.pdf#page=2">Duplicate link</a>'
        '<a href="https://unrelated.invalid/corrigendum.pdf">External</a>'
        '<a href="/images/upload_documents/%2e%2e%2fwrong.pdf">Unexpected location</a>',
    ))
    notice, = parse_rishikesh(html, page)
    assert notice["categories"] == ["INFUSION_PUMPS"]
    assert notice["reference"] == "GEM/2026/B/999"
    assert notice["listed_start_date"] == "2026-11-27"
    assert notice["listed_end_date"] == "2026-12-03"
    assert notice["url"] == f"{ORIGIN}/images/upload_documents/notice.pdf"
    assert notice["linked_notices"] == [
        {"label": "Bid Extension Date", "url": f"{ORIGIN}/images/upload_documents/extension.pdf"},
        {"label": "Cancellation Notice", "url": f"{ORIGIN}/images/upload_documents/cancellation.PDF"},
    ]
    assert notice["unreviewed_related_count"] == 2
    assert "title" not in notice


def test_rishikesh_repeated_references_remain_separate_publications():
    page, = ADAPTERS["aiims-rishikesh"].plan()
    first = tender_row(
        "GEM/2026/B/999",
        '<a href="/images/upload_documents/a.pdf">Ventilator</a>',
        "27-11-2026", "01-01-1970",
    )
    second = tender_row(
        "GEM/2026/B/999",
        '<a href="/images/upload_documents/b.pdf">Supply of bed sheets</a>',
        "27-11-2026", "27-11-2025",
    )
    notices = parse_rishikesh(tender_table(first, second), page)
    assert len({notice["key"] for notice in notices}) == 2
    assert [notice["listed_end_date"] for notice in notices] == [None, None]
    assert [notice["listed_end_date_text"] for notice in notices] == ["01-01-1970", "27-11-2025"]
    revised, = parse_rishikesh(tender_table(first.replace("01-01-1970", "02-12-2026")), page)
    assert revised["key"] == notices[0]["key"]


def test_rishikesh_rejects_changed_headers_and_missing_rows():
    page, = ADAPTERS["aiims-rishikesh"].plan()
    with pytest.raises(ValueError):
        parse_rishikesh(tender_table().replace("Last Date", "Deadline"), page)
    with pytest.raises(ValueError):
        parse_rishikesh(tender_table(), page)


def test_rishikesh_keeps_kichha_discovery_with_the_publishing_issuer():
    adapter = ADAPTERS["aiims-rishikesh"]
    current, = adapter.plan()
    rows = tender_table(
        tender_row("GEM/2026/B/7674064", "Procurement of defibrillator for Kichha Satellite Centre",
                   "13-07-2026", "27-07-2026"),
        tender_row("GEM/2026/B/8005002", "Procurement of syringe infusion pump for Satellite Centre, Kichha",
                   "26-10-2026", "10-11-2026"),
        tender_row("GEM/2026/B/7612432", "Procurement of ECG machine for Kicha Satellite Centre",
                   "22-07-2026", "05-08-2026"),
        tender_row("GEM/2026/B/7863818", "Procurement of defibrillator at AIIMS Rishikesh",
                   "02-09-2026", "23-09-2026"),
    )
    current_notices = parse_rishikesh(rows, current)
    assert [notice.get("listed_delivery_scope") for notice in current_notices] == ["aiims-kichha"] * 3 + [None]
    assert [notice["categories"] for notice in current_notices] == [
        ["DEFIBRILLATORS"], ["INFUSION_PUMPS"], [], ["DEFIBRILLATORS"],
    ]
    archive = next(page for page in adapter.plan_comprehensive() if page.key == "old-tenders")
    archived_notices = parse_rishikesh(rows, archive)
    assert [notice.get("listed_delivery_scope") for notice in archived_notices] == ["aiims-kichha"] * 3 + [None]
    assert all(notice["kind"] == "archive" and notice["categories"] == [] for notice in archived_notices)
    assert [notice["key"] for notice in current_notices] == [notice["key"] for notice in archived_notices]


def test_rishikesh_discovers_generic_equipment_with_a_primary_document():
    page, = ADAPTERS["aiims-rishikesh"].plan()
    title = "Supply and installation of medical equipment"
    original = tender_row("R-10", f'<a href="/images/upload_documents/notice.pdf">{title}</a>',
                          "27-11-2026", "03-12-2026")
    notice, = parse_rishikesh(tender_table(original), page)
    assert notice["categories"] == []
    assert notice["potential_medical"] is True
    excluded = original.replace(title, title + " for AIIMS Jammu")
    assert parse_rishikesh(tender_table(excluded), page) == []
    without_document, = parse_rishikesh(tender_table(tender_row("R-10", title, "27-11-2026", "03-12-2026")), page)
    assert "potential_medical" not in without_document


def test_rishikesh_fetch_checks_robots_before_the_single_supported_page(monkeypatch):
    adapter = ADAPTERS["aiims-rishikesh"]
    page, = adapter.plan()
    assert page.url == LISTING
    calls = []
    monkeypatch.setattr(listings, "check_robots", lambda url, robots: calls.append(robots))

    def read_listing(url, **_):
        calls.append(url)
        row = tender_row("REF-01", "Supply of defibrillators", "01-12-2026", "05-12-2026")
        return tender_table(row).encode()

    monkeypatch.setattr(listings, "public_get", read_listing)
    with pytest.raises(FetchError) as error:
        adapter.fetch(PageSpec(page.key, page.number, f"{ORIGIN}/a1_1/?page_id=2529"))
    assert error.value.error_code == "UNSUPPORTED_PAGE"
    assert calls == []
    result = adapter.fetch(page)
    assert calls == [f"{ORIGIN}/robots.txt", page.url]
    assert result.data[0]["url"] == LISTING
    assert result.data[0]["categories"] == ["DEFIBRILLATORS"]


def test_rishikesh_persists_conflicting_references_as_unverified_candidates(test_schema, monkeypatch):
    migrate()
    adapter = ADAPTERS["aiims-rishikesh"]
    page, = adapter.plan()
    html = tender_table(
        tender_row(
            "GEM/2026/B/999", '<a href="/images/upload_documents/a.pdf">Ventilator</a>',
            "27-11-2026", "03-12-2026",
            '<a href="/images/upload_documents/cancel.pdf">Cancellation Notice</a>',
        ),
        tender_row(
            "GEM/2026/B/999", '<a href="/images/upload_documents/b.pdf">Supply of defibrillators</a>',
            "27-11-2026", "03-12-2026",
        ),
    )
    monkeypatch.setattr(listings, "check_robots", lambda *args: None)
    monkeypatch.setattr(listings, "public_get", lambda *args, **kwargs: html.encode())
    fetched = adapter.fetch(page)
    with database_engine().begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sources (key,name,region,url) VALUES ('aiims-rishikesh','AIIMS Rishikesh','uttarakhand',%s)",
            (LISTING,),
        )
        first = adapter.persist(connection.connection.driver_connection, fetched)
        repeated = adapter.persist(connection.connection.driver_connection, fetched)
        assert first.candidates == first.observation_count == 2
        assert first == repeated
        assert connection.exec_driver_sql("SELECT count(*) FROM source_observations").scalar_one() == 2
        assert connection.exec_driver_sql("""
            SELECT payload -> 'linked_notices' -> 0 ->> 'label' FROM source_observations
            WHERE payload ->> 'url' = %s
        """, (f"{ORIGIN}/images/upload_documents/a.pdf",)).scalar_one() == "Cancellation Notice"
        assert connection.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
