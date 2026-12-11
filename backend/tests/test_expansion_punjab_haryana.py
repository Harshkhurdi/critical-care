import pytest

from critical_app.adapters.amritsar import ADAPTER as AMRITSAR, amritsar_document_url, parse_amritsar
from critical_app.adapters.kcgmc import HEADERS as KCGMC_HEADERS
from critical_app.adapters.kcgmc_expansion import (
    ACTIVE_PAGE, ARCHIVE_PAGE, ORIGIN, ExpandedKCGMCAdapter, parse_expanded_kcgmc, parse_kcgmc_viewer,
)
from critical_app.adapters.types import PageSpec
from critical_app.adapters.uhsr_quotations import QUOTATIONS, UHSRQuotationsAdapter, parse_quotation_page, quotation_page


def table(headers, rows, table_class=""):
    heading = "".join(f"<th>{header}</th>" for header in headers)
    return (
        f'<table class="{table_class}"><tr>{heading}</tr>'
        + "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
        + "</table>"
    )


def test_kcgmc_archive_and_existing_checkpoint_keep_historical_amendment_separate():
    rows = [
        ("1.", "Tender For Supply, Installation, Testing and Commissioning of Medical Equipment",
         "30-Jun-2017", "29-Jul-2017", ""),
        ("1.", "Amendment XI under the tender No. HSCC/KCGMC/Medical Equipment/2017-06/16 uploaded on 14.12.17.",
         "23-Mar-2018", "28-Mar-2019", '<a href="/Tender/ShowPDF/3689">View Pdf</a>'),
    ]
    html = table(KCGMC_HEADERS, rows, "table table-responsive table-striped table-bordered")
    first, amendment = parse_expanded_kcgmc(html, ARCHIVE_PAGE)
    assert first["url"] == ARCHIVE_PAGE.url
    assert first["categories"] == []
    assert not first.get("potential_medical")
    assert amendment["reference"] == "HSCC/KCGMC/Medical Equipment/2017-06/16"
    assert amendment["kind"] == "supplemental"
    assert amendment["listed_end_date"] is None
    assert amendment["listed_end_date_text"] == "28-Mar-2019"
    assert amendment["url"] == f"{ORIGIN}/Tender/ShowPDF/3689"
    adapter = ExpandedKCGMCAdapter()
    assert adapter.plan() == [ACTIVE_PAGE]
    assert adapter.plan_deep() == [ACTIVE_PAGE, ARCHIVE_PAGE]


def test_kcgmc_sends_generic_packages_with_a_document_for_verification():
    rows = [
        ("1.", "Tender for Medical Equipment", "11-Nov-2016", "29-Nov-2016",
         '<a href="/Tender/ShowPDF/1155">View Pdf</a>'),
        ("2.", "Amendment to procurement of medical equipment", "30-Nov-2016", "29-Dec-2016",
         '<a href="/Tender/ShowPDF/1156">View Pdf</a>'),
    ]
    html = table(KCGMC_HEADERS, rows, "table table-responsive table-striped table-bordered")
    primary, supplement = parse_expanded_kcgmc(html, ACTIVE_PAGE)
    assert primary["potential_medical"]
    assert primary["listing_notice_id"] == "1155"
    assert supplement["kind"] == "supplemental"
    assert not supplement.get("potential_medical")


@pytest.mark.parametrize("target", [
    "//elsewhere.example/web/viewer.html?file=../KCGMCEnglishAttch/3689.pdf",
    "/web/viewer.html?file=../KCGMCEnglishAttch/3691.pdf",
    "/web/viewer.html?file=../KCGMCEnglishAttch/3689.pdf%26other",
    "/web/viewer.html?file=../other/3689.pdf",
])
def test_kcgmc_viewer_requires_same_origin_and_notice_id(target):
    source = f"{ORIGIN}/Tender/ShowPDF/3689"
    assert parse_kcgmc_viewer(
        '<iframe src="/web/viewer.html?file=../KCGMCEnglishAttch/3689.pdf"></iframe>', source,
    ) == f"{ORIGIN}/KCGMCEnglishAttch/3689.pdf"
    with pytest.raises(ValueError):
        parse_kcgmc_viewer(f'<iframe src="{target}"></iframe>', source)


def test_uhsr_follows_only_the_published_successor_after_a_complete_page():
    headers = ("S. NO.", "Title", "Post Date &amp; Time", "Action")
    docs = '<a href="/sites/default/files/2026-12/notice.pdf">Click to View</a>'
    ad = UHSRQuotationsAdapter()
    assert [page.key for page in ad.plan()] == ["tenders"]
    assert ad.plan_deep()[-1] == quotation_page(0)
    assert not ad.accepts_page(PageSpec("quotations:2", 2, QUOTATIONS + "?page=1"))
    titles = ["Supply of multiparameter patient monitors", "Ventilator for beneficiary Jane Example"]
    titles.extend(["Invitation of e-quotation in the Department of General Medicine"] * 8)
    rows = [(str(i), title, "03/12/2026 - 14:07", docs) for i, title in enumerate(titles, 1)]
    html = table(headers, rows, "views-table views-view-table cols-4") + '<a href="?page=1" rel="next">Next</a>'
    data, reported, next_pages = parse_quotation_page(html, quotation_page(0))
    assert reported == 10
    assert next_pages == (quotation_page(1),)
    notice, = data
    assert notice["categories"] == ["PATIENT_MONITORS"]
    assert notice["listed_published_date"] == "2026-12-03"
    assert "listed_end_date" not in notice
    with pytest.raises(ValueError):
        parse_quotation_page(html.replace("?page=1", "?page=4"), quotation_page(0))


def test_gmc_amritsar_uses_visible_same_origin_document_links_and_procurement_type():
    href = "/_files/ugd/9090ab_0f79a33777e2419caac4140f829b0bb3.pdf"
    html = table(
        ("Title", "Link", "Type", "Created Date"),
        [
            (f'<a href="{href}">Quotations for Consumables for MRU</a>',
             f'<a href="{href}">wix:document://v1/ugd/example</a>', "NIQ", "16/10/2026"),
            ("Notice of Counselling for Leftover Seats MSc Nursing", "-", "Nursing College", "04/11/2026"),
        ],
    )
    notice, = parse_amritsar(html, AMRITSAR.plan()[0])
    assert notice["url"] == "https://www.gmc.edu.in" + href
    assert notice["listed_published_date"] == "2026-10-16"
    assert notice["categories"] == []
    assert amritsar_document_url("//other.example" + href) is None
    assert amritsar_document_url(href + "?redirect=1") is None
