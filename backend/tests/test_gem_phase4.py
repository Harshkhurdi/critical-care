from datetime import date
import json
from urllib.parse import parse_qs

import pytest

from critical_app.adapters import gem, gem_global
from critical_app.adapters.types import FetchError
from critical_app.document_extract import GeMDeliveryContext, bind_gem_delivery_items, equipment_category, extract_sections, gem_item_name
from tests.test_gem import results, row


@pytest.mark.parametrize("description", [
    "Defibrillator", "Biphasic Defibrillator", "Manual Defibrillator", "AED",
    "Automated External Defibrillator", "Automatic External Defibrillator (AED)",
    "Defibrillator with Monitor", "Cardiac Defibrillator", "External Defibrillator",
    "Defibrillator with Pacing Mode", "Cardiac Monitor with Defibrillator",
    "Defibrillator with CPR Monitoring and TC Pacing", "Philips Heart Start HS1 AED",
])
def test_complete_defibrillator_aliases(description):
    assert equipment_category(description) == "DEFIBRILLATORS"


@pytest.mark.parametrize("description", [
    "Multiparameter Monitor", "Multi Parameter Monitor", "Multipara Monitor", "Multi Para Monitor",
    "Patient Monitor", "Bedside Monitor", "ICU Monitor", "High-End Multipara Monitor",
    "Transport Patient Monitor", "Invasive Patient Monitor", "High End Multipara Monitor (V3) (Q2)",
    "Multipara Monitor – Low End (V2) (Q2)", "Dr Diaz Multi Parameters PM12 12 Point 1 Inch Patient Monitor",
])
def test_complete_patient_monitor_aliases(description):
    assert equipment_category(description) == "PATIENT_MONITORS"


@pytest.mark.parametrize("description", [
    "Patient Monitor Simulator Machine", "Multipara Monitor Display 12.1 with Connector",
    "Multipara Monitor DIDPLAY 12.1 WITH CONNECTOR", "Computer Monitor", "ECG-only Monitor", "ECG Machine",
    "Vet Multipara Monitor", "Vital Signs Display", "Central Monitoring System", "AED Pads", "Defibrillator Battery",
    "Philips Heart Start HS1 AED Replacement Pads", "Cardiac Implantable Defibrillator",
])
def test_strict_purchase_fields_exclude_parts_and_unrelated_monitors(description):
    assert equipment_category(description) is None


def test_wrapped_gem_purchase_cell_matches_whole_lines_and_leaves_tender_total_unallocated():
    text = """Bid Number: GEM/2026/B/999999
Item Category
Operating Table (V2) (Q2) , Multipara Monitor - Low End (V2) (Q2) ,
Defibrillator with Pacing Mode , Patient Monitor Simulator Machine
Total Quantity
8
Searched Strings used in GeMARPTS
Item Category: ICU Ventilator
"""
    layout = {"Page 1": [("gem_purchase_items", "Item Category",
                          "Operating Table (V2) (Q2) , Multipara Monitor - Low End (V2) (Q2) , "
                          "Defibrillator with Pacing Mode , Patient Monitor Simulator Machine")]}
    found = extract_sections([("Page 1", text)], [], layout_fields=layout)
    assert [(item["category"], item["quantity"], item["location"]) for item in found["items"]] == [
        ("PATIENT_MONITORS", None, "Page 1"), ("DEFIBRILLATORS", None, "Page 1"),
    ]
    assert found["fields"]["total_quantity"]["value"] == "8"


def test_mixed_bundle_delivery_uses_only_the_explicit_section_across_pages():
    monitor = "Multipara Monitor - Low End (V2) (Q2)"
    defibrillator = "Automated Defibrillator"
    items = {gem_item_name(name): name for name in (monitor, defibrillator)}
    context = GeMDeliveryContext()
    first = [(45, y, 200, y) for y in (170, 195, 310, 530, 555)]
    first = list(zip(first, (monitor.replace("(Q2)", "( 1 pieces )"), "Technical Specifications",
                             "Consignees/Reporting Officer and Quantity", defibrillator, "Technical Specifications")))
    monitor_delivery = {"table_bounds": [45, 325, 500, 365], "excerpt": "181123, Jammu | 1", "quantity": 1, "row": 1}
    bind_gem_delivery_items(first, [monitor_delivery], items, 6, 842, context)
    assert monitor_delivery["item_description"] == monitor
    assert monitor_delivery["item_declared_quantity"] == 1
    second = [((45, y, 200, y), label) for y, label in [
        (75, "Consignees/Reporting Officer and Quantity"), (230, "Technical Specifications"),
        (300, "Consignees/Reporting Officer and Quantity"),
    ]]
    defibrillator_delivery = {"table_bounds": [45, 90, 500, 150], "excerpt": "Rajauri | 1", "row": 1}
    other_delivery = {"table_bounds": [45, 315, 500, 375], "excerpt": "Rajauri | 3", "row": 1}
    bind_gem_delivery_items(second, [defibrillator_delivery, other_delivery], items, 7, 842, context)
    assert defibrillator_delivery["item_description"] == defibrillator
    assert defibrillator_delivery["item_location"] == "Page 6"
    assert "item_description" not in other_delivery


def test_advanced_boq_search_preserves_existing_checkpoints_and_verifies_controls():
    adapter = gem.GeMAdapter()
    plans = adapter.plan_comprehensive(date(2026, 11, 25))
    assert plans[0].key == "deep:regional-icu-ventilators-v2:w0:2026-11-25:2026-12-24:1"
    assert plans[0].number == 1001
    assert len(set(page.number for page in plans)) == len(plans)
    page = next(page for page in plans if page.key.startswith("deep:regional-boq-medical-equipment:"))
    query, _, start, end, ordinal = adapter.regional_position(page)
    payload = gem.advanced_payload(query, start.isoformat(), end.isoformat(), ordinal)
    assert payload == {"searchType": "boq", "boqtitle_con": "MEDICAL EQUIPMENT", "bidvalue": "",
                       "bidEndFromBoq": "2026-11-25", "bidEndToBoq": "2026-12-24", "page": 1}
    fields = "\n".join(f"payload['{field}'] = document.getElementById('control')" for field in payload)
    html = f"""
    {gem.ADVANCED_SEARCH} {gem.BOQ_OPTIONS}
    <select id="boqtitle_con"></select>
    searchBid('boq')
    dateFormat: 'yy-mm-dd'
    payload['page'] = window.currentPage
    onPageClick: function(pageNumber) {{ window.currentPage = pageNumber; loadBids(payload) }}
    '{gem.CSRF_FIELD}': '{"a" * 32}'
    {fields}
    """
    assert gem.advanced_token(html, query, payload) == "a" * 32
    with pytest.raises(FetchError, match="public BOQ title controls"):
        gem.advanced_token(html.replace(gem.BOQ_OPTIONS, ""), query, payload)


def test_purchase_candidate_and_generic_boq_listing_are_separate_from_confirmed_devices():
    cases = ["Multi para monitor", "vital signs monitor", "AED", "Transport patient monitor",
             "Central Monitoring System", "MEDICAL EQUIPMENT", "Office procurement"]
    notices = gem.parse_listing(results([row(b_category_name=["Custom Bid"], bbt_title=[title]) for title in cases]))
    assert [notice["categories"] for notice in notices] == [
        ["PATIENT_MONITORS"], ["PATIENT_MONITORS"], ["DEFIBRILLATORS"], ["PATIENT_MONITORS"],
        ["PATIENT_MONITORS"], [], [],
    ]
    assert notices[-2]["potential_medical"]
    assert not notices[-1].get("potential_medical")


def gte_form():
    return f"""
    <h1>Global Tender Bid Listing</h1>
    <input type="search" id="searchBid">
    <input type="checkbox" id="ongoing_bids">
    window.filter['bidStatusType'] = "ongoing_bids";
    postdata['page'] = page;
    onPageClick: function (pageNumber) {{ loadBids(pageNumber); }}
    url: '{gem_global.SEARCH}'
    data: {{'ci_csrf_token': ''}}
    """


def test_global_bid_pagination_uses_shared_issuer_identity(monkeypatch):
    observed = []
    adapter = gem_global.GeMGlobalAdapter()
    monkeypatch.setattr(gem, "check_robots", lambda url, robots: observed.append((url, robots)))
    opener = object()
    monkeypatch.setattr(gem, "anonymous_form", lambda url: (opener, {"User-Agent": "test"}, gte_form()))
    record = row(qtr_dir=["AugQ326"], b_is_new_upload=[3])

    def request(session, request, allowed, **kwargs):
        assert session is opener
        assert request.full_url == gem_global.SEARCH
        assert request.get_header("Referer") == gem_global.LISTING
        fields = parse_qs(request.data.decode(), keep_blank_values=True)
        assert fields["ci_csrf_token"] == [""]
        payload = json.loads(fields["payload"][0])
        assert payload["filter"]["bidStatusType"] == "ongoing_bids"
        if payload.get("page") == 2:
            return results([record], total=11, start=10).encode()
        return results([record] * 10, total=11).encode()

    monkeypatch.setattr(gem, "request_body", request)
    first = adapter.fetch(adapter.plan()[0])
    assert first.reported_results == 11 and first.followups == (gem_global.page_at(2),)
    notice, = adapter.fetch(first.followups[0]).data
    assert notice["key"] == gem.parse_listing(results([row()]))[0]["key"]
    assert notice["url"] == f"{gem_global.ORIGIN}/showbidDocument/123456789/AugQ326/3"
    assert observed == [(gem_global.LISTING, gem_global.ROBOTS), (gem_global.SEARCH, gem_global.ROBOTS)] * 2


def test_global_rejects_unknown_document_routes_and_detects_changed_page(monkeypatch):
    adapter = gem_global.GeMGlobalAdapter()
    monkeypatch.setattr(gem_global, "submit", lambda *_: results([row(qtr_dir=["../JanQ126"], b_is_new_upload=[3])]).encode())
    with pytest.raises(FetchError, match="unverified listing page"):
        adapter.fetch(adapter.plan()[0])
    monkeypatch.setattr(gem_global, "submit", lambda *_: b'{"status":0,"code":404,"message":"No data found"}')
    assert adapter.fetch(adapter.plan()[0]).reported_results == 0
    with pytest.raises(FetchError, match="previously reported page"):
        adapter.fetch(gem_global.page_at(2))
