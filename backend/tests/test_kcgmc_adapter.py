import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters.kcgmc import HEADERS, LISTING, SOURCE_KEY, parse_kcgmc


def listing_html(title="Purchase of syringe pumps", href="/Tender/ShowPDF/101", row_number=1,
                 opening="01-Nov-2026", closing="25-Nov-2026"):
    headers = "".join(f"<td>{column}</td>" for column in HEADERS)
    return (
        '<table class="table table-responsive table-striped table-bordered"><tbody>'
        f"<tr>{headers}</tr><tr><td>{row_number}.</td><td>{title}</td>"
        f"<td>{opening}</td><td>{closing}</td><td><a href='{href}'>View Pdf</a></td></tr>"
        "</tbody></table>"
    )


def test_kcgmc_keeps_listing_dates_and_matches_equipment_without_copying_titles():
    page, = ADAPTERS[SOURCE_KEY].plan()
    first, = parse_kcgmc(listing_html(), page)
    reordered, = parse_kcgmc(listing_html(row_number=7), page)
    assert first == reordered
    assert first["url"] == "https://kcgmc.edu.in/Tender/ShowPDF/101"
    assert first["reference"] is None
    assert first["listing_notice_id"] == "101"
    assert first["listed_start_date"] == "2026-11-01"
    assert first["listed_end_date"] == "2026-11-25"
    assert first["categories"] == ["INFUSION_PUMPS"]
    assert "title" not in first


def test_kcgmc_does_not_accept_a_changed_table_or_unverified_notice_links():
    adapter = ADAPTERS[SOURCE_KEY]
    page, = adapter.plan()
    unrelated, = parse_kcgmc(listing_html(title="Carbon Monoxide Monitor", closing="20-Oct-2026"), page)
    assert unrelated["categories"] == []
    assert unrelated["listed_end_date"] is None
    with pytest.raises(ValueError, match="headers changed"):
        parse_kcgmc(listing_html().replace("Closing Date", "Due Date"), page)
    for url in ("https://example.com/Tender/ShowPDF/101", "/Tender/ShowPDF/101?next=100"):
        with pytest.raises(ValueError, match="unexpected notice link"):
            parse_kcgmc(listing_html(href=url), page)
    with pytest.raises(FetchError) as error:
        adapter.fetch(PageSpec("archive", 1, f"{LISTING}Archive"))
    assert error.value.error_code == "UNSUPPORTED_PAGE"
