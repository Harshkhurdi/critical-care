from html import escape
import json

import pytest

from critical_app.adapters import north_institutions as north
from critical_app.adapters.types import FetchError


def test_kathua_tender_section_ignores_navigation_and_external_pdfs():
    adapter = north.ADAPTERS["gmc-kathua"]
    page, = adapter.plan()
    html = """
      <div><a href="pdf/outside.pdf">Purchase of patient monitors</a></div>
      <div class="doc-list">
        <a class="doc-item" href="pdf/GeM-Bidding-9719894 (2).pdf">Bid Document.</a>
        <a class="doc-item" href="pdf/a.pdf">Purchase of patient monitors</a>
        <a class="doc-item" href="pdf/b.pdf">Award notice for ventilators</a>
        <a class="doc-item" href="https://external.test/pdf/c.pdf">Purchase of defibrillators</a>
      </div>
    """
    bid, original, award = adapter.parser(html, page)
    assert bid["url"].endswith("/GeM-Bidding-9719894%20%282%29.pdf")
    assert bid["reference"] is None and bid["categories"] == []
    assert original["categories"] == ["PATIENT_MONITORS"]
    assert (award["kind"], award["categories"]) == ("supplemental", [])


def test_anantnag_preserves_exact_published_upload_route_and_release_date():
    page, = north.ADAPTERS["gmc-anantnag"].plan()
    valid = (
        "/files/view/Uploads%2FNotifications%2FUserType_1%2FCategory_1006%2F"
        "2d4ce51e-8506-4f73-92dd-ae842ffafea3.pdf"
    )
    html = f"""
      <select id="categoryFilter"><option value="1006">Tenders</option></select>
      <div class="notification-card" data-category="1006">
        <div class="notification-date"><i></i> January 06, 2026 </div>
        <h3 class="notification-title">Cancellation under e-NIT 22 GMCA of 2025</h3>
        <div class="notification-actions"><a href="{valid}">Open File</a></div>
      </div>
      <div class="notification-card" data-category="1"><a href="{valid}">General</a></div>
    """
    row, = north.parse_anantnag(html, page)
    assert row["url"] == "https://gmcanantnag.ac.in" + valid
    assert north.document_route(row["url"]) == (row["url"], "pdf")
    assert row["listed_date"] == "2026-01-06"
    assert row["reference"] == "E-NIT 22 GMCA OF 2025"
    assert (row["kind"], row["categories"]) == ("supplemental", [])
    invalid = html.replace("Category_1006%2F", "Category_1006%2F..%2F")
    with pytest.raises(ValueError, match="reviewed link"):
        north.parse_anantnag(invalid, page)


def test_nhm_ambiguous_pdf_does_not_become_an_equipment_candidate():
    page, = north.ADAPTERS["nhm-jk"].plan()
    listing = """
      <table class="maintable">
        <tr><td><a href="pdf/same.pdf">Notice for other items</a></td></tr>
        <tr><td><a href="pdf/same.pdf">Procurement of ventilators</a></td></tr>
      </table>
    """
    rows = north.parse_nhm_jk(listing, page)
    assert len(rows) == 2
    assert all(row["ambiguous_document_identity"] and not row["categories"] for row in rows)


@pytest.mark.parametrize(("source", "markup", "title"), [
    (
        "gmc-srinagar",
        '<table id="example"><tr><th>Start Date</th><th>Tender Name</th><th>End date</th><th>View Doc.</th></tr>'
        '<tr><td>6/20/2024</td><td>{title}</td><td>7/10/2024</td>'
        '<td><a href="/Photos/06-25-2401-14-43-GMC-Tendernotice_1 (2).pdf">PDF</a></td></tr></table>',
        "Tendor Notice no 1 of 2024",
    ),
    (
        "gmc-almora",
        '<div class="cms-content-body clearfix"><p><a href="/assets/admin/uploads/books.pdf">{title}</a></p></div>',
        "Expression of Interest for library books",
    ),
])
def test_parse_verified_pdf_routes_inside_dedicated_sections(source, markup, title):
    adapter = north.ADAPTERS[source]
    page, = adapter.plan()
    row, = adapter.parser(markup.format(title=escape(title)), page)
    assert north.document_route(row["url"]) == (row["url"], "pdf")
    assert row["listing_title"] == title
    assert not row["categories"]
    if source == "gmc-srinagar":
        assert row["listed_end_date"] == "2024-07-10"


def test_baramulla_json_continues_only_to_published_total_and_checks_robots(monkeypatch):
    adapter = north.ADAPTERS["gmc-baramulla"]
    first, = adapter.plan()
    last = north.baramulla_page(2)
    calls = []

    def response(page, ids):
        return json.dumps({
            "data": [
                {"id": identifier, "type": "Tenders", "subject": "Procurement of ventilators",
                 "file": f"notifications/ventilators-{identifier}.pdf"}
                for identifier in ids
            ],
            "total": 6, "page": page, "limit": 5,
        })

    replies = {first.url: response(1, range(1, 6)), last.url: response(2, [6])}
    monkeypatch.setattr(north, "check_robots", lambda url, robots: calls.append((url, robots)))
    monkeypatch.setattr(north, "public_get", lambda url, **kwargs: replies[url].encode())
    result = adapter.fetch(first)
    assert result.followups == (last,)
    assert result.reported_results == 6 and len(result.data) == 5
    assert all(notice["categories"] == ["VENTILATORS"] for notice in result.data)
    final = adapter.fetch(last)
    ending, = final.data
    assert north.document_route(ending["url"]) == (ending["url"], "pdf")
    assert not final.followups
    assert calls == [(page.url, north.BARAMULLA + "/robots.txt") for page in (first, last)]

    replies[last.url] = response(1, [6])
    with pytest.raises(FetchError, match="published format"):
        adapter.fetch(last)


def test_baramulla_rejects_unreviewed_storage_routes():
    assert north.baramulla_documents("notifications/../private.pdf") == []
    assert north.baramulla_documents("//external.invalid/example.pdf") == []
    assert north.baramulla_documents("notifications/a%252fhidden.pdf") == []
