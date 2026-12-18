import pytest

from critical_app.adapters import listings
from critical_app.adapters.himalayan_institutions import ADAPTERS, GARHWAL, TANDA, UNIVERSITY, document_route
from critical_app.adapters.rishikesh import RishikeshAdapter
from critical_app.adapters.types import FetchError, PageSpec
from tests.test_foundation import client, migrate, test_schema  # noqa: F401
from tests.test_rishikesh import tender_row, tender_table


def parse(source, html):
    adapter = ADAPTERS[source]
    page, = adapter.plan()
    return adapter.parser(html, page)


def tanda(rows):
    return ('<main id="main"><table><tr><td>Date</td><td>Details</td></tr>'
            + "".join(f'<tr><td>23.09.2026</td><td><a href="{href}">{title}</a></td></tr>'
                      for href, title in rows) + '</table></main>')


def university(rows):
    return ('<!-- InstanceBeginEditable name="EditRegion1" -->'
            '<table class="sec_menu"><tr><td>TENDERS</td></tr></table>'
            '<table width="990"><tr><td><table>' + rows +
            '</table></td></tr></table><!-- InstanceEndEditable -->')


def garhwal(body):
    return ('<h2>Tender</h2><section class="get-in-touch p-0 mt-5">'
            '<a href="/p-contents/uploads/logo.png"><img alt="logo"></a>'
            + body + '</section><footer>HNB Base Hospital</footer>')


def test_tanda_distinguishes_public_documents_objections_legacy_and_quotations():
    rows = parse("rpgmc-tanda", '<table><tr><td>Menu</td></tr></table>' + tanda([
        ("/wp-content/uploads/2026/09/1 file.pdf", "Quotation for supply of C-arm"),
        ("/wp-content/uploads/2026/09/2.pdf", "Proprietary purchase of ventilators inviting objections"),
        ("/wp-content/uploads/2026/09/3.pdf", "Tender for sale of condemned defibrillators"),
        ("/wp-content/uploads/2026/09/4.pdf", "Tender for repairs of syringe pumps"),
        ("/wp-content/uploads/2026/09/5.pdf", "Advertisement notice for contractual positions under research"),
        ("http://rpgmc.ac.in/wp-content/uploads/2022/03/scan.pdf", "Tender for syringe pumps"),
        ("https://other.example/file.pdf", "Supply of ventilators"),
        ("/wp-content/uploads/2026/09/8.pdf", "Corrigendum GEM/2026/B/1234567 - purchase of patient monitors"),
    ]))
    first, objection, sale, repair, legacy, other, amendment = rows
    assert first["listed_date"] == "2026-09-23"
    assert first["kind"] == "quotation" and first["categories"] == ["C_ARM"]
    assert first["url"].endswith("/2026/09/1%20file.pdf")
    assert document_route(first["url"]) == (first["url"], "pdf")
    assert objection["kind"] == "supplemental"
    assert all(row["categories"] == [] for row in rows[1:])
    assert amendment["legal_notice"] and amendment["reference"] == "GEM/2026/B/1234567"
    assert legacy["url"] == other["url"] == TANDA and legacy["key"] != other["key"]
    assert legacy["unreviewed_related_count"] == other["unreviewed_related_count"] == 1


@pytest.mark.parametrize("path", [
    "https://rpgmc.ac.in/wp-content/uploads/2026/00/a.pdf",
    "https://rpgmc.ac.in/wp-content/uploads/2026/01/a.pdf?x=1",
    "https://rpgmc.ac.in/wp-content/uploads/2026/09/%2e%2e%2fa.pdf",
    "https://rpgmc.ac.in/wp-content/uploads/2026/09/a%252fb.pdf",
    "https://rpgmc.ac.in/wp-content/uploads/2026/09/a%00b.pdf",
    "http://hnbumu.ac.in/tender/2017/tender.pdf",
    "https://hnbumu.ac.in/downloads/news.pdf",
    "https://hnbumu.ac.in.evil.test/tender/2017/tender.pdf",
    "https://vcsgsrinagar.org/p-contents/uploads/unknown.pdf",
])
def test_unreviewed_document_paths_are_not_downloads(path):
    assert document_route(path) is None


def test_garhwal_hospital_scope_is_explicit_and_not_a_delivery_or_a_university():
    rows = parse("gmc-srinagar-garhwal", garhwal(
        '<p>e Tender for Ortho and Dental Implant and Medicine. '
        '<a href="http://www.uktenders.gov.in">www.uktenders.gov.in</a> Date 28-12-2023</p>'
        '<p>Quotation for construction of canteen at <span>HNB Base Hospital</span><br></p>'
        '<p>Tender for HNB Medical University</p>'
        '<p>Quotation at HNB Base Hospital, Srinagar, Jammu and Kashmir</p>'))
    assert [x.get("listing_institution") for x in rows] == [None, "hnb-base-hospital", None, None]
    assert rows[0]["listed_date"] == "2023-12-28"
    assert rows[1]["listed_date"] is None and rows[1]["kind"] == "quotation"
    assert len({x["key"] for x in rows}) == 4
    assert all(not x["categories"] and "listed_delivery_scope" not in x and x["url"] == GARHWAL for x in rows)


def test_university_empty_marker_excludes_hidden_notices_and_ignores_legacy_files():
    row = ('<tr><td>20/06/2017</td><td><a href="tender/2017/file.pdf">'
           'Tender for supply of patient monitors</a></td></tr>')
    assert parse("hnbumu", university('<tr><td>No New Tender</td></tr><!--' + row + '-->')) == []
    visible, = parse("hnbumu", university(row))
    assert visible["listed_date"] == "2017-06-20"
    assert visible["categories"] == ["PATIENT_MONITORS"]
    assert visible["url"] == "https://hnbumu.ac.in/tender/2017/file.pdf"
    assert "listing_institution" not in visible


@pytest.mark.parametrize(("source", "html"), [
    ("hnbumu", university('<tr><td>Not available</td></tr>')),
    ("hnbumu", university('<tr><td>No New Tender</td></tr>') + '<input id="captcha">'),
    ("hnbumu", university('')),
    ("gmc-srinagar-garhwal", garhwal('<p>Coming soon</p>')),
    ("gmc-srinagar-garhwal", garhwal('<p>Tender</p>').replace('</section>', '')),
    ("rpgmc-tanda", tanda([])),
    ("rpgmc-tanda", tanda([('a.pdf', 'Tender')]).replace("23.09.2026", "31.09.2026")),
    ("rpgmc-tanda", tanda([('a.pdf', 'Tender')]).replace("Details", "Other")),
])
def test_missing_or_invalid_register_never_counts_as_empty(source, html):
    with pytest.raises(ValueError):
        parse(source, html)


def test_university_exact_public_page_and_access_rules(monkeypatch):
    calls = []
    monkeypatch.setattr(listings, "check_robots", lambda url, robots: calls.append((url, robots)))
    monkeypatch.setattr(listings, "public_get", lambda url, **kwargs: university(
        '<tr><td>No New Tender</td></tr>').encode())
    adapter = ADAPTERS["hnbumu"]
    page, = adapter.plan()
    result = adapter.fetch(page)
    assert calls == [(UNIVERSITY, "https://hnbumu.ac.in/robots.txt")]
    assert result.data == [] and result.page == page and result.byte_length > 0
    with pytest.raises(FetchError, match="outside"):
        adapter.fetch(PageSpec("tenders", 1, GARHWAL))
    assert len(calls) == 1


def test_rishikesh_explicit_satelite_centre_at_kichha_keeps_facilities_out_of_equipment():
    adapter = RishikeshAdapter()
    page, = adapter.plan()
    html = tender_table(
        tender_row("04/EE/Electrical/2026-27", "Geysers at Satelite Centre of AIIMS at Kichha",
                   "13-11-2026", "26-11-2026"),
        tender_row("01/EE/2026-27", "Geysers for a college near Kichha", "13-11-2026", "26-11-2026"),
    )
    explicit, nearby = adapter.parser(html, page)
    assert explicit["listed_delivery_scope"] == "aiims-kichha" and explicit["categories"] == []
    assert "listed_delivery_scope" not in nearby
    assert adapter.source == "aiims-rishikesh"


def test_new_consignee_options_keep_distinct_published_values_and_adjacent_windows():
    from datetime import date, timedelta

    from critical_app.adapters.gem import GeMAdapter

    adapter = GeMAdapter()
    start = date(2026, 12, 11)
    pages = adapter.plan_comprehensive(start)
    for region, values in (
        ("UTTARAKHAND", ("UDHAM SINGH NAGAR", "Udam Singh Nagar")),
        ("HIMACHAL PRADESH", ("CHAMBA", "HAMIRPUR", "MANDI", "KULLU", "SIRMAUR")),
    ):
        for value in values:
            key = value.lower().replace(" ", "-")
            positions = [adapter.regional_position(page) for page in pages if f"regional-{key}:" in page.key]
            assert positions
            cursor = start
            for q, window, begin, end, ordinal in positions:
                assert (q.form, q.parent, q.value, ordinal) == ("consignee", region, value, 1)
                assert begin == cursor and (end - begin).days + 1 == q.windows[window]
                cursor = end + timedelta(days=1)
            assert cursor == start + timedelta(days=30)


def test_hospital_observation_is_idempotent_and_does_not_create_an_active_bid(test_schema, monkeypatch, client):
    from critical_app.adapters import ADAPTERS as registered
    from critical_app.database import database_engine

    migrate()
    adapter = registered["gmc-srinagar-garhwal"]
    page, = adapter.plan()
    html = garhwal("<p>Quotation for construction of canteen at HNB Base Hospital</p>")
    monkeypatch.setattr(listings, "check_robots", lambda *args: None)
    monkeypatch.setattr(listings, "public_get", lambda *args, **kwargs: html.encode())
    fetched = adapter.fetch(page)
    with database_engine().begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sources (key,name,region,url) VALUES (%s,%s,%s,%s) ON CONFLICT (key) DO NOTHING",
            (adapter.source, "GMC Srinagar Garhwal", "uttarakhand", page.url),
        )
        first = adapter.persist(connection.connection.driver_connection, fetched)
        assert first == adapter.persist(connection.connection.driver_connection, fetched)
        assert first.candidates == 0 and first.observation_count == 1
        assert connection.exec_driver_sql("""
            SELECT source_key,payload->>'listing_institution',tender_id FROM source_observations
        """).all() == [(adapter.source, "hnb-base-hospital", None)]
        assert connection.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    response = client.get("/coverage/sources")
    assert response.status_code == 200
    coverage = {row["key"]: row for row in response.json()["rows"]}
    assert coverage[adapter.source]["automation"] == "implemented"
    assert coverage["hnb-base-hospital"]["verified_active"] == 0


def test_tanda_repeated_document_cannot_merge_different_purchases_or_apply_a_cancellation():
    path = "/wp-content/uploads/2026/09/repeated.pdf"
    purchase, cancelled = parse("rpgmc-tanda", tanda([
        (path, "Tender for purchase of ventilators GEM/2026/B/1111111"),
        (path, "Cancellation of GEM/2026/B/2222222"),
    ]))
    assert purchase["key"] != cancelled["key"]
    assert purchase["ambiguous_document_identity"] and not purchase["categories"]
    assert not cancelled["legal_notice"]
