import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters.institutional import (
    IGMC_HEADERS, IGMC_SOURCE, IGMC_URL, UHSR_HEADERS, UHSR_SOURCE, UHSR_URL,
    parse_igmc, parse_uhsr,
)
from critical_app.adapters.institutional_candidates import is_medical_package
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES, document_route, retrieve_document


def headings(values):
    return "<tr>" + "".join(f"<th>{value}</th>" for value in values) + "</tr>"


def uhsr_table(title, href="/sites/default/files/2026-11/notice%29.pdf", *, end="15/12/2026", number=1):
    return (
        '<table class="views-table views-view-table cols-7">'
        f"{headings(UHSR_HEADERS)}<tr><td>{number}</td><td>{title}</td><td>Example/50</td>"
        f"<td>Purchasing</td><td>25/11/2026</td><td>{end}</td><td><a href='{href}'>PDF</a></td></tr></table>"
    )


def igmc_table(title, href="download_tender.jsp?idk1=12345&amp;val1=Notice (1).pdf"):
    return (
        '<table id="simple-table"><tr><td colspan="5">Portal link</td></tr>'
        f"{headings(IGMC_HEADERS)}<tr><td>{title}</td><td>15-Dec-2026</td><td><a href='{href}'>PDF</a></td>"
        "<td><a href='download_tender.jsp?idk1=11555&amp;val1=Different.pdf'>PDF</a></td></tr></table>"
    )


@pytest.mark.parametrize("title", [
    "Procurement of medical equipment",
    "Supply of hospital equipment",
    "ICU equipment package",
    "Emergency department equipment",
    "Equipment for new medical college",
    "Radiology equipment procurement",
])
def test_generic_institutional_equipment_needs_document_review(title):
    assert is_medical_package(title)
    notice, = parse_uhsr(uhsr_table(title), ADAPTERS[UHSR_SOURCE].plan()[0])
    assert notice["categories"] == []
    assert notice["potential_medical"] is True


@pytest.mark.parametrize("title", [
    "Purchase of library books", "E-quotation for Orthopaedics", "Annual maintenance of hospital equipment",
    "Disposal of condemned medical equipment", "Outsourcing emergency department staff",
])
def test_generic_filter_avoids_administrative_and_service_notices(title):
    assert not is_medical_package(title)


def test_rohtak_identity_dates_and_first_party_links():
    page, = ADAPTERS[UHSR_SOURCE].plan()
    rows = parse_uhsr(uhsr_table("Supply of syringe pumps"), page)
    assert rows == parse_uhsr(uhsr_table("Supply of syringe pumps", number=10), page)
    notice, = rows
    assert notice["reference"] == "Example/50"
    assert notice["categories"] == ["INFUSION_PUMPS"]
    assert notice["url"] == "https://uhsr.ac.in/sites/default/files/2026-11/notice%29.pdf"
    assert notice["listed_start_date"] == "2026-11-25"
    assert notice["listed_end_date"] == "2026-12-15"
    assert "listed_closing" not in notice
    missing, = parse_uhsr(uhsr_table("Supply of syringe pumps", "https://elsewhere.example/notice.pdf",
                                    end="15/11/2026"), page)
    assert missing["url"] == page.url
    assert missing["listed_end_date"] is None
    assert missing["unreviewed_related_count"] == 1
    assert missing["categories"] == []
    assert parse_uhsr(uhsr_table("Supply of C-arm to AIIMS Jammu"), page) == []


def test_shimla_notice_and_unlinked_amendment_keep_distinct_evidence():
    page, = ADAPTERS[IGMC_SOURCE].plan()
    notice, = parse_igmc(igmc_table("Supply of ventilators"), page)
    assert notice["listing_notice_id"] == "12345"
    assert notice["url"] == "https://igmcshimla.edu.in/meta/download_tender.jsp?idk1=12345&val1=Notice%20%281%29.pdf"
    assert notice["linked_notices"] == []
    assert notice["listed_end_date"] == "2026-12-15"
    assert notice["categories"] == ["VENTILATORS"]
    amendment, = parse_igmc(igmc_table("Corrigendum for supply of ventilators"), page)
    assert amendment["kind"] == "supplemental"
    assert amendment["categories"] == []
    assert amendment["listed_end_date"] is None
    assert amendment["listed_end_date_text"] == "15-Dec-2026"
    assert parse_igmc(igmc_table("Supply of C-arm to All India Institute of Medical Sciences, Jammu"), page) == []


def test_site_and_document_routes_reject_official_path_lookalikes(monkeypatch):
    for source, url in ((UHSR_SOURCE, UHSR_URL), (IGMC_SOURCE, IGMC_URL)):
        assert source in AUTOMATIC_SOURCES
        with pytest.raises(FetchError) as error:
            ADAPTERS[source].fetch(PageSpec("unreviewed", 1, url + "/archive"))
        assert error.value.error_code == "UNSUPPORTED_PAGE"
    assert "aiims-jammu" not in ADAPTERS
    assert "aiims-jammu" not in AUTOMATIC_SOURCES
    assert "gem-global" in ADAPTERS and "gem-global" in AUTOMATIC_SOURCES
    for invalid in (
        "//uhsr.ac.in/sites/default/files/2026-11/file.pdf",
        "https://uhsr.ac.in/sites/default/files/2026-11/file.pdf?redirect=1",
        "https://uhsr.ac.in/sites/default/files/2026-11/subpath%2fduplicate.pdf",
        "https://uhsr.ac.in:443/sites/default/files/2026-11/file.pdf",
        "https://igmcshimla.edu.in/meta/download_tender.jsp?idk1=123&val1=file.pdf&next=4",
        "https://igmcshimla.edu.in/meta/download_tender.jsp?idk1=123&val1=../file.pdf",
        "https://igmcshimla.edu.in/meta/download_tender.jsp?idk1=123&val1=file.pdf#spurious",
        "https://bidplus-global.gem.gov.in/showradocumentPdf/123/AugQ326/3",
        "https://bidplus-global.gem.gov.in/showbidDocument/123/AugQ326/3?modified=true",
    ):
        assert document_route(invalid) is None

    seen = []
    monkeypatch.setattr("critical_app.auto_verify_sources.check_robots", lambda *args: seen.append(args))
    monkeypatch.setattr("critical_app.auto_verify_sources.public_get", lambda *args, **opts: b"%PDF-1.4\n")
    for published, robots in (
        ("https://uhsr.ac.in/sites/default/files/2026-11/notice.pdf", "https://uhsr.ac.in/robots.txt"),
        ("https://igmcshimla.edu.in/meta/download_tender.jsp?idk1=123&val1=Notice%20%281%29.pdf",
         "https://igmcshimla.edu.in/robots.txt"),
        ("https://bidplus-global.gem.gov.in/showbidDocument/9780161/AugQ326/3",
         "https://bidplus-global.gem.gov.in/robots.txt"),
    ):
        assert retrieve_document(published) == (b"%PDF-1.4\n", "pdf")
        assert seen[-1] == (published, robots)
