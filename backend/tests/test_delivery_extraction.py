from pathlib import Path

import pymupdf
import pytest

from critical_app.delivery_geography import classify_delivery
from critical_app.document_extract import (
    GeMDeliveryContext, bind_gem_delivery_items, equipment_category, extract_document, extract_sections,
)


@pytest.mark.parametrize(("line", "expected"), [
    ("Bid End Date: 3-12-2026", "3-12-2026"),
    ("Tender Submission Due Date 17 December 2026, 15:00 hrs IST", "17-12-2026 15:00"),
    ("Last Date and Time for Receipt of e-Bids: 17-Dec-2026 at 9.30 a.m.", "17-12-2026 9:30 AM"),
    ("बोली जमा करने की अंतिम तिथि और समय: १७/१२/२०२६ १५:००", "17/12/2026 15:00"),
    ("Date of Sale: 17 December 2026, 15:00 IST", None),
    ("Payment Due Date: 17 December 2026, 15:00 IST", None),
    ("Closing Date: 31 February 2026, 15:00 IST", None),
    ("Submission Deadline: 17 December 2026, 15:00 UTC", None),
    ("Submission Deadline: 17 December 2026 or 23 December 2026", None),
])
def test_submission_date_requires_an_explicit_label_and_valid_single_date(line, expected):
    findings = extract_sections([("Page 2", line)], [])
    if expected is None:
        assert "submission_deadline" not in findings["fields"]
    else:
        assert findings["fields"]["submission_deadline"] == {"value": expected, "location": "Page 2"}
        assert findings["field_excerpts"]["submission_deadline"].split(": ", 1)[1] in line


def test_named_revised_deadline_does_not_replace_original_date():
    result = extract_sections([("Page 1", "Submission Deadline: 17 Dec 2026\n"
                                          "Bid Submission deadline extended up to 19 Dec 2026, 14:00 IST")], [])
    assert result["document_role"] == "corrigendum"
    assert result["fields"]["submission_deadline"]["value"] == "17-12-2026"
    assert result["fields"]["revised_deadline"]["value"] == "19-12-2026 14:00"


@pytest.mark.parametrize("label", ["Address for Delivery", "Delivery Site Address", "Consignee’s Address", "परेषिती का पता"])
def test_explicit_consignee_address_uses_contiguous_delivery_fields(label):
    text = f"Buyer Name: Buyer in Delhi\nItem Description: Syringe Pump\n{label}: Central Stores\n" \
        "Delivery District Name: Shimla\nDelivery State Name: Himachal Pradesh\nPIN Code: 171001"
    result = extract_sections([("Page 2", text)], [])
    destination, = result["destinations"]
    assert destination["location"] == "Page 2"
    assert destination["address"] == "Central Stores"
    assert destination["geography"]["region_key"] == "himachal-pradesh"
    assert destination["reported_pin"] == "171001"
    assert destination["item_description"] == "Syringe Pump"


def test_billing_address_and_separated_buyer_details_do_not_supply_delivery_geography():
    result = extract_sections([("Page 2", "Billing Address: Stores in Shimla, Himachal Pradesh 171001\n"
                                          "Buyer Name: Buyer in Delhi\nItem Description: Syringe Pump\n"
                                          "Address for Delivery: Central Stores\nPeriod: 14 days\nState Name: Punjab")], [])
    destination, = result["destinations"]
    assert destination["address"] == "Central Stores"
    assert destination["geography"]["status"] == "unknown"
    assert "reported_state" not in destination


@pytest.mark.parametrize(("address", "office", "status", "region"), [
    ("AIIMS Vijaypur, Samba 184120", "Ministry of Health, New Delhi", "verified", "jammu-and-kashmir"),
    ("Central Store, Government Hospital, Punjab", "New Delhi", "verified", "punjab"),
    ("Delivery Store, UT of Jammu & Kashmir", "", "verified", "jammu-and-kashmir"),
    ("Warehouse, H.P.", "Bilaspur Himachal Pradesh", "unknown", None),
    ("Warehouse, J&K", "Jammu", "unknown", None),
    ("Receiving Store, District Kangra, HP", "", "verified", "himachal-pradesh"),
    ("Local Branch, Bilaspur", "", "unknown", None),
    ("Hospital, Chandigarh, Haryana", "", "unknown", None),
    ("Hospital, Chandigarh / Haryana", "", "unknown", None),
    ("Hospital Stores, Uttaranchal", "", "verified", "uttarakhand"),
    ("Ambala Road, Beedpur, Uttar Pradesh 247232", "Haryana", "outside", None),
    ("Delhi", "Punjab", "outside", None),
    ("249203 Rishikesh Road, local branch", "AIIMS Rishikesh", "unknown", None),
    ("263148, AIIMS Kichcha", "Rishikesh", "verified", "uttarakhand"),
    ("140124, Bhakra Beas Management Board, Nangal Township", "Chandigarh", "verified", "punjab"),
    ("***********JALANDHAR CITY", "", "verified", "punjab"),
    ("***********", "AIIMS Rishikesh", "unknown", None),
    ("190018, Near Haj House Bye Pass Bemina", "", "verified", "jammu-and-kashmir"),
    ("Government Medical College, Srinagar", "Jammu & Kashmir", "unknown", None),
    ("Government Medical College, Srinagar, Jammu and Kashmir", "", "verified", "jammu-and-kashmir"),
    ("190010, Government Medical College, Srinagar", "", "verified", "jammu-and-kashmir"),
    ("246178, Government Medical College, Srinagar", "", "verified", "uttarakhand"),
    ("Government Medical College, Srinagar, Garhwal", "", "verified", "uttarakhand"),
    ("Government Medical College, Srinagar, Uttarakhand", "", "verified", "uttarakhand"),
    ("190010, Government Medical College, Srinagar, Garhwal", "", "unknown", None),
    ("226003, Room No. 714, Vikas Bhawan, Janpath, Lucknow - 226001", "", "outside", None),
    ("190018, Store 226003", "", "unknown", None),
    ("Receiving Store, ज़िला शिमला, हिमाचल प्रदेश", "", "verified", "himachal-pradesh"),
    ("अस्पताल, हरियाणा", "", "verified", "haryana"),
    ("अस्पताल उत्तराखण्ड", "", "verified", "uttarakhand"),
    ("Store, उत्तर प्रदेश, Haryana", "", "unknown", None),
])
def test_delivery_geography_requires_address_evidence(address, office, status, region):
    result = classify_delivery(address, office)
    assert (result.status, result.region_key) == (status, region)
    assert result.reason
    if status != "unknown":
        assert result.reference_url.startswith("https://")


def insert_cell(page, left, baseline, content):
    page.insert_text((left, baseline), content, fontsize=10)


@pytest.mark.parametrize(("description", "category"), [
    ("C ARM with Flat Panel Detector", "C_ARM"),
    ("Flat Panel Detector for C Arm", None),
    ("C Arm compatible flat panel detector", None),
    ("Neonatal transport ventilator", "VENTILATORS"),
    ("Neonatal ventilator with NIPPV AS PER THE ATTACHED SPECIFICATION", "VENTILATORS"),
    ("Neonatal multiparameter monitor AS PER THE ATTACHED SPECIFICATION", "PATIENT_MONITORS"),
    ("Syringe Pumps AS PER THE ATTACHED SPECIFICATION", "INFUSION_PUMPS"),
    ("Non-invasive ventilator mask reusable for Neonatal", None),
    ("Cardiac Monitoring With Biphasic Defibrillator", "DEFIBRILLATORS"),
    ("Cardiac Monitoring With Biphasic Defibrillator cables", None),
])
def test_observed_equipment_variants_require_the_whole_purchase(description, category):
    assert equipment_category(description) == category


def test_gem_boq_uses_the_item_title_and_item_quantity_columns():
    csv = (
        b"Item Number,Item Title,Item Description,Item Quantity,Unit of Measure,Consignee ID,Delivery Period\n"
        b"1,C ARM with Flat Panel Detector,as per specifications,1,Number,Central Stores,90\n"
        b"2,Flat Panel Detector for C Arm,as per specifications,2,Number,Central Stores,90\n"
    )
    assert extract_document(csv, "csv")["items"] == [
        {"description": "C ARM with Flat Panel Detector", "category": "C_ARM", "quantity": 1, "location": "CSV, row 2"}
    ]


def test_gem_item_scope_survives_adjacent_table_pages_and_stops_at_new_schedule():
    def line(value, y):
        return (45, y - 10, 320, y), value

    def row(position, y):
        return {"row": position, "table_bounds": [44, y, 550, y + 20], "excerpt": f"Row {position}"}

    context = GeMDeliveryContext()
    items = {"defibrillator": "Defibrillator (Q2)", "pulse oximeter": "Pulse Oximeter (Q2)"}
    bind_gem_delivery_items([line("Defibrillator ( 3 pieces )", 795)], [], items, 2, 842, context)
    bind_gem_delivery_items([line("Technical Specifications", 70)], [], items, 3, 842, context)
    bind_gem_delivery_items([line("Consignees/Reporting Officer and Quantity", 750)], [], items, 4, 842, context)
    first, second, third = row(1, 25), row(2, 25), row(3, 60)
    bind_gem_delivery_items([], [first, second], items, 5, 842, context)
    unrelated = row(1, 445)
    bind_gem_delivery_items([line("Consignees/Reporting Officer and Quantity", 430)], [third, unrelated], items, 6, 842, context)
    for matched in (first, second, third):
        assert matched["item_description"] == "Defibrillator (Q2)"
        assert matched["item_location"] == "Page 2"
        assert matched["item_declared_quantity"] == 3
    assert "item_description" not in unrelated


@pytest.mark.parametrize("ruled", [True, False])
def test_pdf_recovers_buyer_columns_and_multiple_consignees(ruled):
    with pymupdf.open() as document:
        cover = document.new_page()
        rows = [
            ("Ministry/State Name", "Ministry of Health and Family Welfare"),
            ("Department Name", "Health Procurement"),
            ("Organisation Name", "Central Procurement Office"),
            ("Office Name", "New Delhi"),
        ]
        # Values are drawn first so flat text order cannot pair them to their labels.
        for column in (1, 0):
            for index, row in enumerate(rows):
                insert_cell(cover, (50, 270)[column], 55 + 24 * index, row[column])
        insert_cell(cover, 50, 180, "Item Category: Syringe Pump\nTotal Quantity\n5")
        insert_cell(cover, 50, 248, "Consignees/Reporting Officer and Quantity")
        schedule = document.new_page()
        x = (50, 95, 205, 440, 495, 580)
        rows = [
            ("S.No.", "Consignee", "Delivery Address", "Quantity", "Delivery Days"),
            ("1", "Store Officer", "AIIMS Vijaypur, Samba 184120", "3", "30"),
            ("2", "Receiving Clerk", "District Hospital, Patiala, Punjab", "2", "45"),
        ]
        for index, row in enumerate(rows):
            for cell, left in zip(row, x):
                insert_cell(schedule, left + 5, 66 + index * 34, cell)
        if ruled:
            for left in x:
                schedule.draw_line((left, 48), (left, 150))
            for top in (48, 82, 116, 150):
                schedule.draw_line((x[0], top), (x[-1], top))
        findings = extract_document(document.tobytes(), "pdf")
    assert findings["fields"]["buyer"]["value"] == "Central Procurement Office"
    assert findings["fields"]["office"]["value"] == "New Delhi"
    assert [(d["row"], d["consignee_name"], d["quantity"], d["geography"]["region_key"]) for d in findings["destinations"]] == [
        (1, "Store Officer", 3, "jammu-and-kashmir"), (2, "Receiving Clerk", 2, "punjab"),
    ]
    assert findings["destinations"][0]["location"] == "Page 2"
    assert "AIIMS Vijaypur, Samba" in findings["destinations"][0]["excerpt"]
    assert findings["destinations"][0]["institution"] == "AIIMS Jammu"
    assert findings["destinations"][0]["pin_code"] == "184120"
    assert findings["items"][0]["quantity"] == 5


def test_real_gem_page_break_and_saved_source_excerpt():
    retained = Path(__file__).resolve().parents[2] / ".runtime" / "documents" / "98"
    source = next(retained.glob("9807a3a60920*"), None)
    if source is None:
        pytest.skip("The retained official GeM notice is unavailable.")
    findings = extract_document(source.read_bytes(), "pdf", allow_ocr=False)
    assert findings["fields"]["bid_reference"]["value"] == "GEM/2026/B/8280209"
    destination = findings["destinations"][0]
    assert (destination["location"], destination["quantity"]) == ("Page 12", 8)
    assert destination["geography"]["region_key"] == "chandigarh"
    assert "Government Medical College & Hospital Sector 32" in destination["excerpt"]


def test_real_gem_c_arm_package_binds_only_the_full_system_to_its_delivery():
    retained = Path(__file__).resolve().parents[2] / ".runtime" / "documents" / "2d"
    source = next(retained.glob("2de41aeb9ada*"), None)
    if source is None:
        pytest.skip("The retained official GeM notice is unavailable.")
    findings = extract_document(source.read_bytes(), "pdf", allow_ocr=False)
    assert findings["fields"]["bid_reference"]["value"] == "GEM/2026/B/8270154"
    assert [(item["description"], item["category"]) for item in findings["items"]] == [
        ("C ARM with Flat Panel Detector", "C_ARM"),
    ]
    matching = [row for row in findings["destinations"] if row.get("item_description") == findings["items"][0]["description"]]
    assert [(row["location"], row["geography"]["region_key"], row["quantity"]) for row in matching] == [
        ("Page 5", "chandigarh", 1),
    ]


def test_real_gem_multi_page_quantities_retain_item_scope():
    retained = Path(__file__).resolve().parents[2] / ".runtime" / "documents" / "db"
    source = next(retained.glob("db76e28a45e0*"), None)
    if source is None:
        pytest.skip("The retained official GeM notice is unavailable.")
    findings = extract_document(source.read_bytes(), "pdf", allow_ocr=False)
    assert findings["fields"]["bid_reference"]["value"] == "GEM/2026/B/8090611"
    by_item = {item["description"]: item["quantity"] for item in findings["items"]}
    assert by_item == {"Multipara Monitor - Low End (V2) (Q2)": 547, "High End Multipara Monitor (V3) (Q2)": 401}
    assert len(findings["destinations"]) == 82
    assert all(row.get("item_description") in by_item for row in findings["destinations"])
    assert sum(row["quantity"] for row in findings["destinations"]) == 914
