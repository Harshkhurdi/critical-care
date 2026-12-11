"""SKIMS archive checkpoints, shared references and listing-only classification."""

from dataclasses import replace
from html import escape

import pytest

from critical_app.adapters import skims
from critical_app.adapters.skims import ADAPTER, ARCHIVE_PAGES, ORIGIN, QUICK_PAGES, archive_page, enrich_documents, parse_listing
from critical_app.adapters.types import FetchError, FetchedPage
from critical_app.database import database_engine

from .test_foundation import migrate, test_schema

CATEGORY = "51-materials-management-imports"
CANCELLATION = "Cancellation notice for GeM bid No. GEM/B/2026/7610104 for procurement of Mid End Ventilators"
CANDIDATE = "Abbreviated notice inviting e-tenders for supply and installation of infusion pumps"
DOCUMENT = ORIGIN + "/images/Tenders_Purchase/2025/Notice.pdf"


def listing(*titles, page=1, last_page=43, row_count=20):
    titles = [*titles, *("Supply of laboratory consumables" for _ in range(row_count - len(titles)))]
    start = (page - 1) * 20 + 1
    rows = "".join(
        f'<tr class="sectiontableentry1"><td>{index}</td><td>'
        f'<a href="{CATEGORY}/{10000 + index}-notice.html">{escape(title)}</a>'
        "</td><td>91</td></tr>"
        for index, title in enumerate(titles, start)
    )
    pager = f'<a title="Next" href="51-chief-of-materials.html?start={page * 20}">Next</a>' if page < last_page else ""
    return (
        '<form name="adminForm"><table><tr><td><table><tr><td>Filter</td></tr></table></td></tr>'
        "<tr><td>#</td><td>Article Title</td><td>Hits</td></tr>"
        f"{rows}<tr><td> </td></tr><tr><td>{pager}</td></tr><tr><td>Page {page} of {last_page}</td></tr>"
        "</table></form>"
    )


def test_category_archives_have_independent_checkpoint_keys():
    assert ADAPTER.plan() == list(QUICK_PAGES)
    assert ADAPTER.plan_deep() == [*QUICK_PAGES, *ARCHIVE_PAGES]
    assert [(page.key, page.number) for page in ADAPTER.plan_deep()] == [
        ("imports:1", 1), ("purchase-i:1", 2), ("purchase-ii:1", 3),
        ("imports:2", 4), ("purchase-i:2", 5), ("purchase-ii:2", 6),
        ("imports:3", 7), ("purchase-i:3", 8), ("purchase-ii:3", 9),
        ("imports:4", 10), ("purchase-i:4", 11), ("purchase-ii:4", 12),
    ]
    archive = parse_listing(listing(CANDIDATE, page=2), ARCHIVE_PAGES[0])
    assert archive[0]["listing_notice_id"] == "10021"
    assert archive[0]["categories"] == ["INFUSION_PUMPS"]
    with pytest.raises(ValueError):
        parse_listing(listing(CANDIDATE), ARCHIVE_PAGES[0])
    third_page = ARCHIVE_PAGES[3]
    assert third_page.url.endswith("?start=40")
    assert parse_listing(listing(CANDIDATE, page=3), third_page)[0]["listing_notice_id"] == "10041"
    fourth_page = ARCHIVE_PAGES[6]
    assert fourth_page.url.endswith("?start=60")
    assert parse_listing(listing(CANDIDATE, page=4), fourth_page)[0]["listing_notice_id"] == "10061"


def test_published_pager_continues_after_seeded_pages_and_accepts_partial_last_page(monkeypatch):
    page4, page5 = (archive_page("imports", page) for page in (4, 5))
    check_calls = []
    responses = {
        page4.url: listing(page=4, last_page=5).encode(),
        page5.url: listing(page=5, last_page=5, row_count=7).encode(),
    }
    monkeypatch.setattr(skims, "check_robots", lambda url, robots: check_calls.append((url, robots)))
    monkeypatch.setattr(skims, "public_get", lambda url, **kwargs: responses[url])

    first = ADAPTER.fetch(page4)
    assert first.followups == (page5,)
    assert first.scope_limit == "Publisher reports page 4 of 5 in this register."
    last = ADAPTER.fetch(page5)
    assert len(last.data) == 7 and last.followups == ()
    assert check_calls == [(page4.url, skims.ROBOTS), (page5.url, skims.ROBOTS)]

    responses[page4.url] = responses[page4.url].replace(b"start=80", b"start=100")
    with pytest.raises(FetchError, match="published register"):
        ADAPTER.fetch(page4)


def matching_article(title):
    return (
        f'<meta name="title" content="{escape(title)}">'
        f'<a class="edocs_link" href="{DOCUMENT}">Download</a>'
    ).encode()


def stub_article_listing(monkeypatch, page, titles):
    ordinal = int(page.key.rsplit(":", 1)[1])
    html = listing(*titles, page=ordinal)
    notices = parse_listing(html, page)
    responses = {page.url: html.encode()}
    responses.update((notice["notice_url"], matching_article(notice["listing_title"])) for notice in notices)
    calls = []
    monkeypatch.setattr(skims, "check_robots", lambda url, robots: calls.append(("rules", url)))

    def public_get(url, *, content_type, limit):
        assert content_type == "text/html"
        calls.append(("get", url))
        return responses[url]

    monkeypatch.setattr(skims, "public_get", public_get)
    return notices, responses, calls


def test_remaining_articles_have_separate_html_only_checkpoints(monkeypatch):
    page = QUICK_PAGES[0]
    notices, responses, calls = stub_article_listing(monkeypatch, page, [CANDIDATE] * 19 + [CANCELLATION])
    fetched = ADAPTER.fetch(page)
    expected_inline_urls = [page.url, *(notice["notice_url"] for notice in notices[:3])]
    assert calls == [
        (step, url) for url in expected_inline_urls for step in ("rules", "get")
    ]
    assert len(fetched.followups) == 17
    assert [detail.url for detail in fetched.followups] == [notice["notice_url"] for notice in notices[3:]]
    assert len({detail.number for detail in fetched.followups}) == len(fetched.followups)
    assert set(detail.number for detail in fetched.followups).isdisjoint(p.number for p in ADAPTER.plan_deep())
    assert all(ADAPTER.accepts_page(detail) for detail in fetched.followups)

    article = fetched.followups[-1]
    responses[article.url] = matching_article("Procurement of unrelated equipment")
    with pytest.raises(FetchError, match="no longer matches"):
        ADAPTER.fetch(article)
    responses[article.url] = matching_article(CANCELLATION)
    result = ADAPTER.fetch(article)
    assert result.followups == ()
    notice, = result.data
    assert notice["key"] == notices[-1]["key"] and notice["kind"] == "supplemental"
    assert notice["reference"] == "GEM/2026/B/7610104"
    assert notice["linked_notices"][0]["url"] == DOCUMENT
    assert all(url != DOCUMENT for _, url in calls)
    assert calls[-4:] == [(step, article.url) for _ in range(2) for step in ("rules", "get")]


def test_tampered_article_checkpoint_never_requests_an_unapproved_route(monkeypatch):
    page = QUICK_PAGES[0]
    _, _, calls = stub_article_listing(monkeypatch, page, [CANDIDATE] * 4)
    detail, = ADAPTER.fetch(page).followups
    calls.clear()
    for changed in (
        replace(detail, url=DOCUMENT),
        replace(detail, url=detail.url.replace("skims.ac.in", "skims.ac.in.example.invalid")),
        replace(detail, url=detail.url.replace("10004-notice", "10005-notice")),
        replace(detail, number=detail.number + 1),
        replace(detail, key=detail.key.replace("imports", "purchase-ii")),
    ):
        with pytest.raises(FetchError) as failed:
            ADAPTER.fetch(changed)
        assert failed.value.error_code == "UNSUPPORTED_PAGE"
    assert calls == []


def test_classification_respects_cancellation_spares_and_institution_exclusion():
    notices = parse_listing(listing(
        CANCELLATION,
        "Supply of spare parts for ventilators installed in the pulmonary ICU",
        "Notice: Opening of price bid for defibrillators",
        CANDIDATE,
        "Procurement of infusion pumps for AIIMS Jammu",
    ), QUICK_PAGES[0])
    cancelled, spare_parts, opening, tender = notices[:4]
    assert (cancelled["kind"], cancelled["reference"], cancelled["categories"]) == (
        "supplemental", "GEM/2026/B/7610104", [],
    )
    assert spare_parts["categories"] == []
    assert opening["kind"] == "supplemental" and opening["categories"] == []
    assert tender["categories"] == ["INFUSION_PUMPS"]
    assert len(notices) == 19


def test_detail_records_only_first_party_pdf_links_for_exact_article():
    notice = parse_listing(listing(CANCELLATION), QUICK_PAGES[0])[0]
    detail = (
        f'<meta name="title" content="{escape(CANCELLATION)}">'
        f'<a class="edocs_link" href="{DOCUMENT}">Download</a>'
        f'<a class="edocs_link" href="{DOCUMENT}">Download</a>'
        '<a class="edocs_link" href="https://external.example/notice.pdf">Download</a>'
        '<a class="edocs_link" href="/images/Tenders_Purchase/2025/a%2fb.pdf">Download</a>'
        '<iframe src="https://external.example/embed/notice.pdf">Embedded viewer</iframe>'
    )
    enrich_documents(notice, detail)
    assert notice["linked_notices"] == [{"label": "Listed official document", "url": DOCUMENT}]
    assert notice["url"] == notice["notice_url"]
    with pytest.raises(ValueError):
        enrich_documents(notice, detail.replace(CANCELLATION, CANDIDATE))


def test_reject_unrecognized_or_duplicate_notice_links():
    valid = listing(CANDIDATE)
    for html in (
        valid.replace(f"{CATEGORY}/10001-notice.html", "https://external.example/10001-notice.html"),
        valid.replace("/10002-notice.html", "/10001-notice.html"),
        valid.removesuffix("</table></form>"),
    ):
        with pytest.raises(ValueError):
            parse_listing(html, QUICK_PAGES[0])


def test_listing_persistence_does_not_turn_cancellation_into_a_tender(test_schema):
    migrate()
    page = QUICK_PAGES[0]
    notices = parse_listing(listing(CANCELLATION, CANDIDATE), page)
    fetched = FetchedPage(notices, 100, "fixture", page)
    with database_engine().begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sources(key,name,url) VALUES ('skims','SKIMS Soura',%s)", (ORIGIN,),
        )
        first = ADAPTER.persist(connection.connection.driver_connection, fetched)
        repeated = ADAPTER.persist(connection.connection.driver_connection, fetched)
        assert first == repeated
        assert first.candidates == 1 and first.observation_count == 20
        assert connection.exec_driver_sql("SELECT count(*) FROM source_observations").scalar_one() == 20
        assert connection.exec_driver_sql("""
            SELECT payload->>'reference', tender_id FROM source_observations
            WHERE payload->>'kind'='supplemental'
        """).one() == ("GEM/2026/B/7610104", None)
        assert connection.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0


def test_article_commits_links_without_counting_a_second_candidate(test_schema, monkeypatch):
    migrate()
    page = QUICK_PAGES[0]
    _, _, _ = stub_article_listing(monkeypatch, page, [CANDIDATE] * 4)
    fetched = ADAPTER.fetch(page)
    detail, = fetched.followups
    successful_article = ADAPTER.fetch(detail)
    with database_engine().begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO sources(key,name,url) VALUES ('skims','SKIMS Soura',%s)", (ORIGIN,),
        )
        driver = connection.connection.driver_connection
        from_listing = ADAPTER.persist(driver, fetched)
        from_article = ADAPTER.persist(driver, successful_article)
        repeat = ADAPTER.persist(driver, successful_article)
        assert from_listing.candidates == 4
        assert repeat == from_article
        assert from_article.candidates == 0 and from_article.observation_count == 1
        assert len(from_article.tender_ids) == 1 and from_article.tender_ids[0] in from_listing.tender_ids
        document_url = connection.exec_driver_sql("""
            SELECT payload->'linked_notices'->0->>'url'
            FROM source_observations WHERE source_key='skims' AND listing_url=%s
        """, (detail.url,)).scalar_one()
        assert document_url == DOCUMENT
        assert connection.exec_driver_sql("SELECT count(*) FROM tenders").scalar_one() == 4
