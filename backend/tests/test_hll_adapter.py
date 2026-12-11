"""HLL table scope, GeM identity and document association."""

import pytest

from critical_app.adapters import hll
from critical_app.adapters.hll import ADAPTER, HOST, PAGES, enrich_notice, gem_reference, parse_listing
from critical_app.adapters.types import FetchError

TOKEN = "a" * 32 + "hYGHgno"
URL = HOST + "/tender/view/reference/" + TOKEN
FILE = HOST + "/file/download/reference/" + TOKEN
TITLE = "Supply of Critical Care Equipment for Himachal Pradesh"
REFERENCE = "HLL/PSD/2026-27/TENDER/93 & GEM 2026/B/ /8257023 Dt.09.11.2026"


def table(header, rows):
    return '<table class="table_general"><tr>' + "".join(f"<th>{c}</th>" for c in header) + "</tr>" + "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>"


def listing(title=TITLE, url=URL, serial=46, reference=REFERENCE):
    return table(("Sl. No", "Title", "Ref. No.", "Department/ Category"),
                 [(serial, f'<a href="{url}">{title}</a>', reference, "Purchase")])


def detail(reference=REFERENCE):
    return (table(("Basic Details",), (("Tender ID:", "12593"), ("Tender Title:", TITLE), ("Tender Reference Number:", reference)))
            + table(("Dates:",), (("Bid Submission Closing Date", "23-11-2026 05:00 PM"),
                                  ("Bid Opening Date", "24-11-2026 05:00 PM")))
            + table(("Documents",), (("Tender details", "140 Kb", f'<a href="{FILE}">Download</a>'),
                                      ("Amendment", "8 Kb", f'<a href="{FILE}2">Download</a>'),
                                      ("External", "9 Kb", '<a href="https://third.example/file">Download</a>'))))


def test_hll_plan_and_detail():
    assert ADAPTER.plan() == [PAGES[0]]
    assert ADAPTER.plan_deep() == list(PAGES)
    notice, = parse_listing(listing(), PAGES[3])
    assert notice["reference"] == "GEM/2026/B/8257023"
    assert notice["potential_medical"] and not notice["categories"]
    enrich_notice(notice, detail())
    assert notice["url"] == FILE and notice["notice_url"] == URL
    assert notice["linked_notices"] == [{"url": FILE+"2", "label": "Amendment"}]
    assert notice["unreviewed_related_count"] == 1
    assert notice["listed_end_date_text"] == "23-11-2026 05:00 PM"
    assert notice["listed_opening_date_text"] == "24-11-2026 05:00 PM"


def test_current_register_covers_the_reviewed_pager_without_renumbering_existing_pages():
    assert [(page.key, page.number, page.url) for page in ADAPTER.plan_deep()] == [
        (f"tenders-{number}", number, HOST + ("/tender" if number == 1 else f"/tender/index/p/{number}"))
        for number in range(1, 10)
    ]
    page_five = PAGES[4]
    notice, = parse_listing(listing(serial=61), page_five)
    assert notice["reference"] == "GEM/2026/B/8257023" and notice["potential_medical"]
    with pytest.raises(ValueError, match="different page"):
        parse_listing(listing(serial=46), page_five)


def test_reject_wrong_identity_or_unexpected_page():
    with pytest.raises(ValueError):
        enrich_notice(parse_listing(listing(), PAGES[3])[0], detail("other tender"))
    for html in (listing(url="https://third.example/file"), listing(serial=1), listing()[:-8]):
        with pytest.raises(ValueError):
            parse_listing(html, PAGES[3])
    assert gem_reference("GEM/2026/B/12345 and GEM/2026/B/67891") is None


def test_icu_and_operation_theatre_package_is_a_candidate_without_claiming_equipment_or_delivery():
    html = listing(
        "Supply and Installation of ICU & Operation Theatre Equipment to 4 MCH Facilities in Himachal Pradesh",
        serial=1,
        reference="HLL/PSD/2026-27/TENDER/97 & GEM/2026/B/ 8315522 Dt.25.11.2026",
    )
    notice, = parse_listing(html, PAGES[0])
    assert notice["reference"] == "GEM/2026/B/8315522"
    assert notice["potential_medical"] and not notice["categories"]
    assert "listing_location" not in notice and "listed_end_date_text" not in notice


@pytest.mark.parametrize("title", [
    "Amendment for supply of ventilators in Chandigarh",
    "Repair of ICU ventilators for Punjab",
    "Equipment for Critical Care Block in Arunachal Pradesh",
])
def test_unrelated_or_supplemental_retained_as_observations(title):
    notice, = parse_listing(listing(title=title), PAGES[3])
    assert not notice["categories"] and not notice.get("potential_medical")


def test_unchanged_current_scope_and_resumable_hll_archive(monkeypatch):
    assert ADAPTER.plan_comprehensive() == [*PAGES, hll.ARCHIVE_FIRST_PAGE]
    archive_details = HOST + "/tender/view/p/1/reference/"
    title = "Supply of Machinery & Equipment for Advanced Cancer Institute, Bathinda, Punjab"
    tokens = [f"{index:032x}hYCKe3o" for index in range(32)]
    links = "".join(f'<li><a href="{archive_details}{token}">{title}</a></li>' for token in tokens)
    index = f'<div class="content_div blog_archive"><ul>{links}</ul></div>'
    archived = detail().replace(TITLE, title).replace("/file/download/reference/", "/file/download/p/1/reference/")
    monkeypatch.setattr(hll, "check_robots", lambda *_: None)
    monkeypatch.setattr(hll, "public_get", lambda url, **_: (index if url == hll.ARCHIVE else archived).encode())

    first = ADAPTER.fetch(hll.ARCHIVE_FIRST_PAGE)
    assert first.reported_results == len(tokens)
    assert len(first.followups) == hll.ARCHIVE_FOLLOWUP_BATCH + 1
    assert len(ADAPTER.fetch(first.followups[-1]).followups) == len(tokens) - hll.ARCHIVE_FOLLOWUP_BATCH
    assert all(n["kind"] == "archive_index" and not n["categories"] for n in first.data)

    notice, = ADAPTER.fetch(first.followups[0]).data
    assert notice["listing_section"] == "archive" and notice["potential_medical"]
    assert notice["url"] == FILE and notice["notice_url"] == archive_details + tokens[0]
    assert notice["reference"] == "GEM/2026/B/8257023"

    index = index.replace(links, links.replace(tokens[-1], "e" * 32 + "hYCKe3o"))
    with pytest.raises(FetchError, match="changed the selected archive records"):
        ADAPTER.fetch(first.followups[-1])
