from html import escape

import pytest

from critical_app.adapters.bilaspur import ARCHIVE_HEADERS, ARCHIVE_PAGE_SIZE, BilaspurAdapter, archive_page, read_archive
from critical_app.adapters.rishikesh import ORIGIN, RishikeshAdapter, document_url, parse_rishikesh


def bilaspur_archive(rows, pager):
    headers = "".join(f"<th>{escape(header)}</th>" for header in ARCHIVE_HEADERS)
    return (
        f'<table id="archiveTable"><tr>{headers}</tr>{"".join(rows)}</table>'
        f'<nav aria-labelledby="pagination-heading">{pager}</nav>'
    )


def archive_row(serial, title, category="GeM"):
    return (
        f"<tr><td>{serial}</td><td>-</td><td>{escape(title)}</td><td>03-12-2025</td><td>03-12-2025</td>"
        f'<td><a href="/sites/default/files/2026-03/{serial}.pdf">PDF</a></td><td>{category}</td><td>-</td></tr>'
    )


def test_bilaspur_preserves_historical_scope_and_follows_exact_published_archive():
    adapter = BilaspurAdapter()
    first, second = archive_page(1), archive_page(2)
    previous_deep = adapter.plan_deep()
    assert adapter.plan_comprehensive()[:len(previous_deep)] == previous_deep
    assert first in adapter.plan_comprehensive() and adapter.accepts_page(second)
    assert first not in previous_deep

    rows = [archive_row(1, "ICU Ventilators vide GEM/2025/B/6885894")]
    rows.extend(archive_row(i, "Other notice") for i in range(2, ARCHIVE_PAGE_SIZE + 1))
    pager = 'Page 1 <a rel="next" href="/procurement/archive?page=1">Next</a>'
    observations, next_pages = read_archive(bilaspur_archive(rows, pager), first)
    assert next_pages == (second,)
    target = observations[0]
    assert target["reference"] == "GEM/2025/B/6885894"
    assert target["listed_categories"] == ["VENTILATORS"]
    assert target["categories"] == [] and target["archive_end_date"] == "2025-12-03"
    assert "listed_end_date" not in target

    with pytest.raises(ValueError, match="unexpected next page"):
        read_archive(bilaspur_archive(rows, pager.replace("page=1", "page=9")), first)
    final, next_pages = read_archive(
        bilaspur_archive([archive_row(501, "Objections for defibrillators", "Objection Calling")], "Page 2"),
        second,
    )
    assert not next_pages and len(final) == 1
    assert final[0]["kind"] == "supplemental" and final[0]["listed_categories"] == []


def rishikesh_table(record_type, rows):
    return (
        '<table border="1" cellspacing="0" cellpadding="0">'
        f"<tr><th>{record_type} Reference</th><th>Download {record_type} Document</th>"
        "<th>Start Date</th><th>Last Date</th><th>Related Links</th></tr>"
        f"{rows}</table>"
    )


def test_rishikesh_quotation_uses_published_download_and_keeps_pac_out_of_discovery():
    adapter = RishikeshAdapter()
    current, quotation, _, _, proprietary = adapter.plan_comprehensive()
    assert adapter.plan() == [current]
    assert adapter.plan_deep() == [current, quotation]
    current_quote = rishikesh_table("Quotation", """
        <tr><td>NIQ/123</td><td>Purchase of patient monitors</td><td>21-11-2026</td><td>25-11-2026</td>
        <td><a href="/images/upload_documents/quote.pdf">Download PDF</a></td></tr>
    """)
    parsed, = parse_rishikesh(current_quote, quotation)
    assert parsed["categories"] == ["PATIENT_MONITORS"]
    assert parsed["url"].endswith("/quote.pdf") and parsed["kind"] == "quotation"
    assert parsed["linked_notices"] == []

    pac = rishikesh_table("Proprietary Items", """
        <tr><td>Proc-MEDE/149/2024-109</td><td><a href="/images/upload_documents/objection.pdf">
        Procurement of Multipara Monitor</a></td><td>07-10-2026</td><td>28-10-2026</td>
        <td><a href="/images/upload_documents/pac.pdf">P-3 &amp; PAC</a></td></tr>
    """)
    parsed, = parse_rishikesh(pac, proprietary)
    assert parsed["kind"] == "supplemental" and parsed["categories"] == []
    assert parsed["linked_notices"][0]["url"].endswith("/pac.pdf")


def test_rishikesh_historical_sparse_rows_keep_safe_original_and_listing_signal():
    archive = RishikeshAdapter().plan_comprehensive()[2]
    body = rishikesh_table("Tender", """
        <tr><td><a href="../tenders/historical%20ventilator.pdf">Purchase of ventilators</a></td>
        <td>22-02-2018</td><td>21-03-2018</td>
        <td><a href="../tenders/documents/addendum.pdf">Corrigendum</a></td></tr>
    """)
    parsed, = parse_rishikesh(body, archive)
    assert parsed["reference"] is None and parsed["categories"] == []
    assert parsed["listed_categories"] == ["VENTILATORS"]
    assert parsed["url"] == f"{ORIGIN}/tenders/historical%20ventilator.pdf"
    assert parsed["linked_notices"][0]["url"] == f"{ORIGIN}/tenders/documents/addendum.pdf"
    assert document_url(archive.url, "../tenders/%2e%2e%2fother.pdf") is None
