import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters.chamba import HEADING, SOURCE as CHAMBA_SOURCE, parse_chamba
from critical_app.adapters.shkm import HEADERS, SOURCE as SHKM_SOURCE, parse_shkm
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES, document_route, retrieve_document


def shkm_table(title, *, href="download.php?query=details12&amp;id=251", close="28-Dec-2026<br>11:30 am"):
    headers = "".join(f"<td>{head}</td>" for head in HEADERS)
    return (
        '<h4>Tenders &amp; Auction <span>Number of Records : 1</span></h4>'
        '<table class="table table-responsive table-condensed w3-hoverable">'
        f"<tr>{headers}</tr><tr><td>1.</td><td>MCGMC/NIT/50</td>"
        f"<td>{title}<br><a target=_blank href='https://etenders.hry.nic.in/nicgep/app'</a>"
        "<small> https://etenders.hry.nic.in/nicgep/app</small></td>"
        f"<td>25-Nov-2026</td><td>{close}</td><td><a href='{href}'><img src='pdf.png'></a></td></tr></table>"
    )


def chamba_section(title, href="/wp-content/uploads/2026/11/Notice.pdf"):
    return (
        '<section class="boldSection"><h2>Unrelated</h2>'
        '<a href="/wp-content/uploads/2026/11/Footer.pdf">Supply of defibrillators</a></section>'
        f'<section class="boldSection"><h2><span>{HEADING}</span></h2><a href="{href}">{title}</a>'
        '<a href="/wp-content/uploads/2026/11/Archived.jpeg">Download image</a></section>'
    )


def test_shkm_records_narnaul_and_routes_generic_equipment_to_document_review():
    page, = ADAPTERS[SHKM_SOURCE].plan()
    notice, = parse_shkm(shkm_table("Procurement of medical equipment"), page)
    assert notice["listing_institution"] == "gmc-narnaul"
    assert notice["reference"] == "MCGMC/NIT/50"
    assert notice["listing_notice_id"] == "251"
    assert notice["listed_end_date"] == "2026-12-28"
    assert notice["listed_end_date_text"] == "28-Dec-2026 11:30 am"
    assert "listed_closing" not in notice
    assert notice["categories"] == []
    assert notice["potential_medical"] is True
    assert document_route(notice["url"]) == (notice["url"], "pdf")
    assert "title" not in notice


@pytest.mark.parametrize("title", [
    "Auction of used ventilators", "AMC for C-arm", "Purchase of infusion pump accessories",
    "Pre-bid meeting for defibrillators", "Corrigendum for supply of syringe pumps",
])
def test_shkm_auction_repairs_accessories_and_amendments_are_not_new_purchases(title):
    page, = ADAPTERS[SHKM_SOURCE].plan()
    notice, = parse_shkm(shkm_table(title, close="01-Nov-2026"), page)
    assert notice["categories"] == []
    assert "potential_medical" not in notice
    assert notice["listed_end_date"] is None


def test_shkm_fails_on_incomplete_table_or_unreviewed_pdf_link():
    page, = ADAPTERS[SHKM_SOURCE].plan()
    with pytest.raises(ValueError, match="published record count"):
        parse_shkm(shkm_table("C-arm").replace("Records : 1", "Records : 2"), page)
    with pytest.raises(ValueError, match="unexpected download link"):
        parse_shkm(shkm_table("C-arm", href="https://example.org/download.php?query=details12&amp;id=251"), page)


def test_chamba_only_reads_the_named_section_and_accepts_listed_images_as_observations():
    page, = ADAPTERS[CHAMBA_SOURCE].plan()
    primary, image = parse_chamba(chamba_section("Supply of syringe pumps"), page)
    assert primary["categories"] == ["INFUSION_PUMPS"]
    assert document_route(primary["url"]) == (primary["url"], "pdf")
    assert "listed_end_date" not in primary
    assert image["attachment_format"] == "jpeg"
    assert document_route(image["url"]) is None
    assert image["categories"] == []
    with pytest.raises(ValueError, match="section changed"):
        parse_chamba(chamba_section("Supply of syringe pumps").replace(HEADING, "News"), page)


@pytest.mark.parametrize("url", [
    "https://gmcmewat.ac.in/download.php?query=details11&id=251",
    "https://gmcmewat.ac.in/download.php?query=details12&id=../../path",
    "https://gmcmewat.ac.in/download.php?query=details12&id=251&id=252",
    "https://gmcmewat.ac.in/download.php?query=details12&id=251#hidden",
    "https://gmcmewat.ac.in:443/download.php?query=details12&id=251",
    "https://gmcchamba.edu.in/wp-content/uploads/2026/11/sub/file.pdf",
    "https://gmcchamba.edu.in/wp-content/uploads/2026/11/file.pdf?input=1",
    "https://gmcchamba.edu.in/wp-content/uploads/2026/11/nested%2fnotice.pdf",
])
def test_regional_document_routes_exclude_unreviewed_paths(url):
    assert document_route(url) is None


def test_regional_document_retrieval_uses_robots_and_bounded_pdf_check(monkeypatch):
    checks = []
    monkeypatch.setattr("critical_app.auto_verify_sources.check_robots", lambda *args: checks.append(args))
    monkeypatch.setattr("critical_app.auto_verify_sources.public_get", lambda *args, **opts: b"%PDF-1.4\n")
    for key, document in (
        (SHKM_SOURCE, "https://gmcmewat.ac.in/download.php?query=details12&id=251"),
        (CHAMBA_SOURCE, "https://gmcchamba.edu.in/wp-content/uploads/2026/11/file.pdf"),
    ):
        assert key in AUTOMATIC_SOURCES
        adapter = ADAPTERS[key]
        with pytest.raises(FetchError) as error:
            adapter.fetch(PageSpec("archive", 1, adapter.plan()[0].url + "?archive=1"))
        assert error.value.error_code == "UNSUPPORTED_PAGE"
        assert retrieve_document(document) == (b"%PDF-1.4\n", "pdf")
        assert checks[-1] == (document, "/".join(document.split("/")[:3]) + "/robots.txt")
