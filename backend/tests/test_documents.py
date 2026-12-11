from hashlib import sha256
from datetime import datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook, load_workbook
import pymupdf
import pytest
from sqlalchemy import text

from critical_app.database import database_engine
from critical_app.document_extract import equipment_category, extract_document
from tests.test_foundation import client, migrate, test_schema


@pytest.mark.parametrize(("description", "expected"), [
    ("ICU Ventilator (V2)", "VENTILATORS"),
    ("Biphasic Defibrillator", "DEFIBRILLATORS"),
    ("Multiparameter Patient Monitor", "PATIENT_MONITORS"),
    ("Mobile C-Arm Machine", "C_ARM"),
    ("Volumetric Infusion Pump", "INFUSION_PUMPS"),
    ("Syringe Pump", "INFUSION_PUMPS"),
    ("C-arm compatible OT table", None),
    ("C-arm detector", None),
    ("CMC for Ventilator", None),
    ("ICU charting and centralized monitoring", None),
    ("Disposable syringe", None),
    ("Industrial infusion pump", None),
])
def test_complete_device_match(description, expected):
    assert equipment_category(description) == expected


def make_pdf():
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 50), "Bid Number: GEM/2026/B/7000000")
        page.insert_text((40, 80), "Bid End Date/Time: 29-11-2026 18:30")
        page.insert_text((40, 110), "Item Category: ICU Ventilator (V2)")
        page.insert_text((40, 140), "Suggested Item Category: Mobile C-Arm Machine")
        page.insert_text((40, 170), "Item Category: Syringe Pump")
        return pdf.tobytes()


def test_pdf_and_csv_use_explicit_purchase_fields():
    pdf = extract_document(make_pdf(), "pdf")
    assert [item["category"] for item in pdf["items"]] == ["VENTILATORS", "INFUSION_PUMPS"]
    assert pdf["fields"]["submission_deadline"] == {"value": "29-11-2026 18:30", "location": "Page 1"}
    csv = extract_document(
        b"Item Description,Quantity\nMultiparameter Patient Monitor,3\nSyringe Pump,2\nC-arm compatible OT table,1\n",
        "csv",
    )
    assert [(item["category"], item["quantity"]) for item in csv["items"]] == [
        ("PATIENT_MONITORS", 3), ("INFUSION_PUMPS", 2),
    ]


def test_spreadsheet_reports_which_content_was_capped():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Item Description", "Quantity"])
    for row in range(2, 103):
        sheet.append(["Syringe Pump", row])
    sheet.cell(row=2, column=25, value="Beyond the reviewed columns")
    for _ in range(12):
        workbook.create_sheet()
    content = BytesIO()
    workbook.save(content)

    findings = extract_document(content.getvalue(), "xlsx")

    assert len(findings["items"]) == 100
    assert findings["notes"] == [
        "Results were capped at 100 matched items.",
        "Review was capped at 12 worksheets.",
        "Review was capped at 24 columns.",
    ]
    csv_header = b"Item Description,Quantity\n"
    complete = extract_document(csv_header + b"Excluded,1\n" * 1_999, "csv")
    capped = extract_document(csv_header + b"Excluded,1\n" * 2_000, "csv")
    assert complete["notes"] == []
    assert complete["sheet_coverage"]["complete"] is True
    assert complete["sheet_coverage"]["resumable"] is False
    assert capped["notes"] == ["Review was capped at 2,000 rows."]
    assert capped["sheet_coverage"]["resumable"] is True
    assert capped["sheet_coverage"]["limits_reached"]["rows"] is True
    assert capped["sheet_coverage"]["next_cursor"] == {"sheet_index": 1, "sheet_name": "CSV", "row": 2001}


def test_spreadsheet_13th_worksheet_coverage_and_resumable_continuation():
    workbook = Workbook()
    first = workbook.active
    first.title = "Sheet1"
    first.append(["Item Description", "Quantity"])
    first.append(["Syringe Pump", 2])
    for index in range(2, 13):
        ws = workbook.create_sheet(title=f"Sheet{index}")
        ws.append(["Item Description", "Quantity"])
        ws.append(["Office Chair", 5])
    thirteenth = workbook.create_sheet(title="Sheet13")
    thirteenth.append(["Item Description", "Quantity"])
    thirteenth.append(["ICU Ventilator (V2)", 4])
    content = BytesIO()
    workbook.save(content)
    blob = content.getvalue()

    saved = {}

    def save_cp(record):
        saved[record["sheet_index"]] = record

    first_pass = extract_document(blob, "xlsx", checkpoints={}, save_checkpoint=save_cp)
    assert len(saved) == 12
    assert [(i["category"], i["quantity"], i["location"]) for i in first_pass["items"]] == [
        ("INFUSION_PUMPS", 2, "Sheet1, row 2"),
    ]
    assert first_pass["notes"] == ["Review was capped at 12 worksheets."]
    cov1 = first_pass["sheet_coverage"]
    assert cov1["total_sheets"] == 13
    assert cov1["completed_sheet_count"] == 12
    assert cov1["omitted_sheets"] == [{"sheet_index": 13, "sheet_name": "Sheet13"}]
    assert cov1["limits_reached"]["worksheets"] is True
    assert cov1["resumable"] is True
    assert cov1["complete"] is False
    assert cov1["next_cursor"] == {"sheet_index": 13, "sheet_name": "Sheet13", "row": 1}

    second_pass = extract_document(blob, "xlsx", checkpoints=saved, save_checkpoint=save_cp)
    assert len(saved) == 13
    assert [(i["category"], i["quantity"], i["location"]) for i in second_pass["items"]] == [
        ("INFUSION_PUMPS", 2, "Sheet1, row 2"),
        ("VENTILATORS", 4, "Sheet13, row 2"),
    ]
    assert second_pass["notes"] == []
    cov2 = second_pass["sheet_coverage"]
    assert cov2["total_sheets"] == 13
    assert cov2["completed_sheet_count"] == 13
    assert cov2["omitted_sheets"] == []
    assert cov2["limits_reached"]["worksheets"] is False
    assert cov2["resumable"] is False
    assert cov2["complete"] is True
    assert cov2["next_cursor"] is None


def test_spreadsheet_row_budget_continuation_without_duplicates():
    lines = ["Item Description,Quantity", "Syringe Pump,2"]
    lines.extend(["Excluded Item,1"] * 2_047)
    lines.append("Biphasic Defibrillator,3")
    blob = ("\n".join(lines) + "\n").encode("utf-8")

    saved = {}

    def save_cp(record):
        saved[record["sheet_index"]] = record

    first_pass = extract_document(blob, "csv", checkpoints={}, save_checkpoint=save_cp)
    assert saved[1]["status"] == "partial"
    assert saved[1]["last_row"] == 2000
    assert [(i["category"], i["quantity"]) for i in first_pass["items"]] == [("INFUSION_PUMPS", 2)]
    assert first_pass["sheet_coverage"]["resumable"] is True
    assert first_pass["sheet_coverage"]["next_cursor"] == {"sheet_index": 1, "sheet_name": "CSV", "row": 2001}

    second_pass = extract_document(blob, "csv", checkpoints=saved, save_checkpoint=save_cp)
    assert saved[1]["status"] == "complete"
    assert saved[1]["last_row"] == 2050
    assert [(i["category"], i["quantity"], i["location"]) for i in second_pass["items"]] == [
        ("INFUSION_PUMPS", 2, "CSV, row 2"),
        ("DEFIBRILLATORS", 3, "CSV, row 2050"),
    ]
    assert second_pass["notes"] == []
    assert second_pass["sheet_coverage"]["complete"] is True
    assert second_pass["sheet_coverage"]["resumable"] is False
    assert second_pass["sheet_coverage"]["next_cursor"] is None


def test_manual_import_is_idempotent_and_preserves_deadline_uncertainty(test_schema, client, monkeypatch, tmp_path):
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    migrate()
    with database_engine().begin() as connection:
        connection.execute(text("INSERT INTO sources(key,name,url) VALUES ('manual','Manual','https://example.invalid')"))
        tender_id = connection.scalar(text("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('manual','new-bid','An equipment notice','manual','https://example.invalid/item') RETURNING id
        """))
    base = f"/tenders/{tender_id}"
    assert client.post(base + "/review", json={"decision": "confirm", "note": "Reviewed"}).status_code == 409
    pdf = make_pdf()
    headers = {"content-type": "application/octet-stream", "x-document-name": "notice.pdf"}
    assert client.post(base + "/documents", headers={**headers, "Origin": "https://external.invalid"},
                       content=pdf).status_code == 403
    first = client.post(base + "/documents", headers=headers, content=pdf)
    second = client.post(base + "/documents", headers=headers, content=pdf)
    assert first.status_code == second.status_code == 200
    record = first.json()
    assert record["id"] == second.json()["id"]
    assert record["provenance"] == "manual_upload"
    digest = sha256(pdf).hexdigest()
    assert (tmp_path / "documents" / digest[:2] / digest).read_bytes() == pdf
    assert client.get(f'/documents/{record["id"]}/download').content == pdf
    original = tmp_path / "documents" / digest[:2] / digest
    original.write_bytes(b"Damaged original")
    assert client.get(f'/documents/{record["id"]}/download').status_code == 404
    original.write_bytes(pdf)
    other_folder = tmp_path / "relocated"
    original.parent.rename(other_folder)
    original.parent.symlink_to(other_folder, target_is_directory=True)
    assert client.get(f'/documents/{record["id"]}/download').status_code == 404
    original.parent.unlink()
    other_folder.rename(original.parent)
    selected = client.get(base + "/evidence").json()["items"][0]["id"]
    assert client.post(base + "/review", json={"decision": "confirm", "note": "Review",
                       "item_ids": [selected, "9223372036854775808"]}).status_code == 409
    assert client.post(base + "/review", json={"decision": "confirm", "note": "Item label checked",
                       "item_ids": [selected]}).status_code == 200
    evidence = client.get(base + "/evidence").json()
    assert evidence["review_decisions"][0]["decision"] == "confirm"
    assert len(evidence["documents"]) == 1
    assert evidence["items"][0]["classification"] == "confirmed"
    assert evidence["items"][1]["classification"] == "review"
    assert client.get("/overview").json()["counts"]["active"] == 0

    deadline = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=5)).date().isoformat()
    verification = {"status": "open", "source_url": "https://example.invalid/item",
                    "notes": "Official submission and consignee checked.", "region_key": "punjab",
                    "buyer": "Government buyer", "consignee": "Example hospital",
                    "official_reference": "gem/2026/b/7000000", "deadline_date": deadline}
    assert client.post(base + "/verification", json={**verification,
                       "source_url": "https://unknown.invalid/item"}).status_code == 422
    assert client.post(base + "/verification", json=verification).status_code == 200
    data = client.get("/overview").json()
    assert data["counts"]["active"] == 0 and data["tenders"][0]["deadline"] is None
    assert data["tenders"][0]["deadline_date"] == deadline
    assert client.post(base + "/verification", json={**verification, "deadline_time": "17:30"}).status_code == 200
    data = client.get("/overview").json()
    assert data["counts"]["active"] == 1
    assert data["tenders"][0]["id"] == "GEM/2026/B/7000000"
    assert data["tenders"][0]["category"] == "Ventilators"
    assert len(client.get(base + "/evidence").json()["verifications"]) == 2
    assert client.get("/tenders/search", params={"q": "gem/2026/b/7000000"}).json()["ids"] == [str(tender_id)]
    report = client.post("/tenders/export", json={"ids": [str(tender_id)]})
    assert report.status_code == 200
    with BytesIO(report.content) as stream:
        book = load_workbook(stream, read_only=True)
        try:
            row = list(book.active.values)[1]
            assert row[1] == "GEM/2026/B/7000000"
            assert row[6] == "Ventilators"
        finally:
            book.close()
    preserved = {key: value for key, value in verification.items() if key not in {"region_key", "consignee"}}
    assert client.post(base + "/verification", json={**preserved, "deadline_time": "17:30"}).status_code == 200
    assert client.get("/overview").json()["counts"]["active"] == 1
    correction = {**preserved, "region_key": None, "consignee": "Hospital outside these six regions",
                  "deadline_time": "17:30", "notes": "Corrected delivery destination from the official notice."}
    assert client.post(base + "/verification", json=correction).status_code == 200
    current = client.get("/overview").json()
    assert current["counts"]["active"] == 0 and current["tenders"][0]["region"] is None


def test_standalone_offline_import_creates_one_review_candidate(test_schema, client, monkeypatch, tmp_path):
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    migrate()
    headers = {"content-type": "application/octet-stream", "x-document-name": "Local%20notice.pdf"}
    first = client.post("/tenders/import", headers=headers, content=make_pdf())
    assert first.status_code == 200, first.text
    assert first.json()["created"]
    same = client.post("/tenders/import", headers=headers, content=make_pdf())
    # Creation timestamps can affect PDF bytes; its explicit issuer reference still deduplicates.
    assert same.status_code == 200, same.text
    assert same.json()["tender_id"] == first.json()["tender_id"]
    assert not same.json()["created"]
    overview = client.get("/overview").json()
    assert overview["buckets"]["discovered"] == 1
    assert overview["counts"]["active"] == 0
    assert overview["coverage"]["observed_sources"] == 0
