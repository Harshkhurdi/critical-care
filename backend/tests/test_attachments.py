from hashlib import sha256
from io import BytesIO
import json
from uuid import uuid4

from openpyxl import Workbook
import pymupdf
import pytest
from sqlalchemy import text

from critical_app import attachments as linked
from critical_app.adapters.types import FetchError
from critical_app.database import database_engine
from critical_app.documents import document_path, keep_original
from tests.test_foundation import client, migrate, test_schema

BOQ = "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/11/13/items.csv"
BOQ2 = BOQ.replace("items.csv", "repeat.csv")
PARENT = "https://bidplus.gem.gov.in/showbidDocument/8270154"
REFERENCE = "GEM/2026/B/8270154"
CONTENTS = (b"Item Title,Item Quantity,Unit of Measure,Delivery Period (In number of days)\n"
            b"C-Arm with flat panel detector,1,Number,90\n")


def make_pdf(urls):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for offset, url in enumerate(urls, 1):
            page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(10, offset * 20, 100, offset * 20 + 12), "uri": url})
        return pdf.tobytes()


def test_reviewed_routes_fail_closed(monkeypatch):
    assert linked.attachment_route(BOQ).kind == "csv"
    assert linked.audited_url(BOQ) == BOQ
    assert linked.audited_url(BOQ.replace("mkp.", "mkp.gem.gov.in@")) is None
    assert linked.audited_url(BOQ.replace("https:", "http:")) is None
    for suspect in (BOQ + "#fragment", BOQ + "?session=ticket", BOQ.replace("items", "%2e%2e%2fitems")):
        monkeypatch.setattr(linked, "public_get", lambda *_a, **_k: pytest.fail("Unreviewed URL reached the network"))
        with pytest.raises(FetchError, match="manual access review"):
            linked.retrieve_attachment(suspect)
    assert linked.attachment_route("https://bidplus.gem.gov.in/bidding/buyer/showcorrigendumpdf/4735888/9856752").role == "corrigendum"
    buyer_file = ("https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath="
                  "SLA_UPLOAD_PATH/2026/Nov/GEM_2026_B_8270154/CLM0010/spec.pdf")
    assert linked.attachment_route(buyer_file).access == "public_robots_required"
    assert linked.attachment_route(buyer_file.replace(".pdf", ".docx")).access == "public_robots_required"
    assert linked.attachment_route(buyer_file.replace(".pdf", ".doc")).access == "manual"
    assert linked.attachment_route(buyer_file + "&other=1").access == "manual"


def test_boq_rejects_non_purchase_columns():
    with pytest.raises(ValueError, match="item and quantity"):
        linked.extract_linked_document(b"Spec,Features\nVentilator,Example\n", {"role": "boq_line_items"})


def test_attachment_obeys_robots_and_expected_type(monkeypatch):
    monkeypatch.setattr(linked, "document_space_available", lambda *_: True)
    seen = []

    def robots(url, policy):
        seen.append((url, policy))
        raise FetchError("ROBOTS_DISALLOWED", "Restricted")

    monkeypatch.setattr(linked, "check_robots", robots)
    monkeypatch.setattr(linked, "public_get", lambda *_a, **_k: pytest.fail("Denied URL reached the network"))
    with pytest.raises(FetchError) as failure:
        linked.retrieve_attachment(BOQ)
    assert failure.value.error_code == "ROBOTS_DISALLOWED"
    assert seen == [(BOQ, "https://mkp.gem.gov.in/robots.txt")]
    monkeypatch.setattr(linked, "check_robots", lambda *_: None)
    monkeypatch.setattr(linked, "public_get", lambda *_a, **_k: b"<input name='captcha'>")
    with pytest.raises(FetchError) as failure:
        linked.retrieve_attachment(BOQ)
    assert failure.value.error_code == "CAPTCHA_REQUIRED"


@pytest.fixture
def attachment_seed(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(linked, "document_space_available", lambda *_: True)
    urls = sorted((BOQ, BOQ2))
    parent = make_pdf([*urls, BOQ])
    digest = sha256(parent).hexdigest()
    keep_original(document_path(digest), parent)
    manifest = tmp_path / "audit.json"
    manifest.write_text(json.dumps({"expected": 2, "parent_sha256": [digest], "excluded_link_sha256": [],
                                   "url_set_sha256": sha256("\n".join(urls).encode()).hexdigest()}))
    monkeypatch.setattr(linked, "MANIFEST", manifest)
    tender_id = uuid4()
    with database_engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO sources(key,name,url) VALUES('gem','GeM',:url) ON CONFLICT DO NOTHING
        """), {"url": PARENT})
        conn.execute(text("""
            INSERT INTO tenders(id,identity_namespace,official_id,title,source_key,url,deadline,published)
            VALUES(:id,'gem',:ref,'Hospital equipment','gem',:url,now()+interval '5 days',now())
        """), {"id": tender_id, "ref": REFERENCE, "url": PARENT})
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,'pdf',:size,'{}')
        """), {"digest": digest, "size": len(parent)})
        conn.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES(:id,:digest,'original.pdf',:url,'official_retrieval')
        """), {"id": tender_id, "digest": digest, "url": PARENT})
    return tender_id


def test_audit_inventory_provenance_and_durable_fenced_recovery(attachment_seed, client, monkeypatch):
    assert client.post("/attachments/actions", json={"action": "inventory"}).json() == {"added": 2, "queued": 0}
    assert client.post("/attachments/actions", json={"action": "inventory"}).json() == {"added": 0, "queued": 0}
    row = client.get("/attachments?limit=1").json()["items"][0]
    detail = client.get(f"/attachments/{row['id']}").json()
    assert detail["reference"] == REFERENCE
    assert len(detail["parents"]) == 1
    assert client.post("/attachments/actions", json={"action": "process"}).json()["queued"] == 2
    old_claim = linked.claim_attachment()
    assert old_claim is not None
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE attachment_inspections SET lease_until=now()-interval '1 second' WHERE id=:id"), old_claim)
        conn.execute(text("UPDATE scan_hosts SET lease_until=now()-interval '1 second' WHERE host=:host"), old_claim)
    assert linked.checkpoint_download(old_claim, CONTENTS, linked.monotonic()) is None
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE scan_hosts SET next_allowed=NULL"))
    assert client.post("/attachments/actions", json={"action": "resume"}).json()["queued"] == 1
    current = linked.claim_attachment()
    assert current["id"] == old_claim["id"] and current["lease_token"] != old_claim["lease_token"]
    assert linked.checkpoint_download(current, CONTENTS, linked.monotonic()) == sha256(CONTENTS).hexdigest()
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE attachment_inspections SET lease_until=now()-interval '1 second' WHERE id=:id"), current)
    calls = []
    monkeypatch.setattr(linked, "retrieve_attachment", lambda url: calls.append(url) or CONTENTS)
    assert linked.process_one_attachment()
    assert calls == []
    report = client.get(f"/attachments/{row['id']}").json()
    assert report["outcome"] == "tender_updated"
    assert report["findings"]["items"][0]["quantity"] == 1
    assert report["findings"]["items"][0]["unit"] == "Number"
    assert report["findings"]["items"][0]["delivery_days"] == "90"
    assert client.get(f"/attachments/{row['id']}/original").content == CONTENTS
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE scan_hosts SET next_allowed=NULL"))
    assert linked.process_one_attachment()
    assert calls == [BOQ2]
    summary = client.get("/attachments").json()["summary"]
    assert summary["legacy"] == 2 and summary["duplicate"] == 1 and summary["extracted"] == 2
    assert summary["tender_updated"] == 1
    assert client.get("/attachments").json()["items"][1]["outcome"] == "previously_processed_duplicate"
    with database_engine().connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM document_files")) == 2
        assert conn.scalar(text("SELECT count(*) FROM tender_items WHERE classification='review'")) == 1
        assert conn.scalar(text("SELECT count(*) FROM attachment_measurements WHERE stage='extract_spreadsheet'")) == 1
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 0


def test_attachment_backoff_and_captcha_disposition(attachment_seed, client, monkeypatch):
    assert client.post("/attachments/actions", json={"action": "inventory"}).status_code == 200
    assert client.post("/attachments/actions", json={"action": "process"}).status_code == 200
    calls = []

    def rate_limit(url):
        calls.append(url)
        raise FetchError("RATE_LIMITED", "Pause requested.", http_status=429, retry_after_seconds=120)

    monkeypatch.setattr(linked, "retrieve_attachment", rate_limit)
    assert linked.process_one_attachment()
    assert client.post("/attachments/actions", json={"action": "retry_failed"}).json()["queued"] == 0
    assert linked.process_one_attachment() is False
    assert calls == [BOQ]

    with database_engine().begin() as conn:
        conn.execute(text("UPDATE attachment_inspections SET retry_at=now()-interval '1 second' WHERE state='failed'"))
        conn.execute(text("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'"))
    assert client.post("/attachments/actions", json={"action": "retry_failed"}).json()["queued"] == 1

    def retrieve(url):
        calls.append(url)
        if url == BOQ:
            raise FetchError("CAPTCHA_REQUIRED", "Explicit CAPTCHA controls.", http_status=403)
        assert url == BOQ2
        return CONTENTS

    monkeypatch.setattr(linked, "retrieve_attachment", retrieve)
    assert linked.process_one_attachment()
    snapshot = client.get("/attachments").json()
    assert snapshot["summary"]["captcha"] == snapshot["summary"]["blocked"] == snapshot["summary"]["queued"] == 1
    by_url = {row["url"]: row for row in snapshot["items"]}
    assert by_url[BOQ]["state"] == "blocked"
    assert by_url[BOQ]["outcome"] == "requires_captcha_assistance"
    assert by_url[BOQ2]["state"] == "queued" and by_url[BOQ2]["attempts"] == 0
    with database_engine().begin() as conn:
        assert conn.execute(text("""
            SELECT host,source_key,page_key,url,method,block_code FROM portal_listing_holds
            WHERE cleared_at IS NULL AND cooldown_until>clock_timestamp()
        """)).all() == [("mkp.gem.gov.in", "attachment", "attachment", BOQ, "GET", "CAPTCHA_REQUIRED")]
        assert conn.execute(text("""
            SELECT h.block_code,h.lease_token,h.lease_until,h.next_allowed>r.last_seen_at
            FROM scan_hosts h JOIN portal_listing_holds r USING(host)
        """)).one() == (None, None, None, True)
        conn.execute(text("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'"))

    assert linked.process_one_attachment()
    assert calls == [BOQ, BOQ, BOQ2]
    by_url = {row["url"]: row for row in client.get("/attachments").json()["items"]}
    assert by_url[BOQ]["state"] == "blocked"
    assert by_url[BOQ2]["retrieval_state"] == "downloaded"
    assert client.post("/attachments/actions", json={"action": "retry_failed"}).json()["queued"] == 0


def test_additional_inventory_checkpoints_official_parents_without_retrieval(attachment_seed, client, monkeypatch):
    assert client.post("/attachments/actions", json={"action": "inventory"}).json()["added"] == 2
    new_url = BOQ.replace("items.csv", "new-items.csv")
    untrusted_url = BOQ.replace("items.csv", "untrusted-items.csv")
    with database_engine().begin() as conn:
        for url, provenance in ((new_url, "official_retrieval"), (untrusted_url, "manual_upload")):
            parent = make_pdf([url])
            digest = sha256(parent).hexdigest()
            keep_original(document_path(digest), parent)
            conn.execute(text("INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,'pdf',:length,'{}')"),
                         {"digest": digest, "length": len(parent)})
            conn.execute(text("""
                INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
                VALUES(:tender,:digest,'another-original.pdf',:url,:provenance)
            """), {"tender": attachment_seed, "digest": digest, "url": PARENT, "provenance": provenance})
    monkeypatch.setattr(linked, "retrieve_attachment", lambda *_: pytest.fail("Inventory fetched a linked file"))
    added = client.post("/attachments/actions", json={"action": "inventory_additional"}).json()
    assert added == {"added": 1, "queued": 0, "inspected": 2}
    assert client.post("/attachments/actions", json={"action": "inventory_additional"}).json()["inspected"] == 0
    snapshot = client.get("/attachments").json()
    assert snapshot["summary"]["legacy"] == 2
    assert untrusted_url not in {row["url"] for row in snapshot["items"]}
    assert next(row for row in snapshot["items"] if row["url"] == new_url)["state"] == "pending"


def test_attachment_review_keeps_legal_gate_and_requires_a_matching_original(attachment_seed, client, monkeypatch):
    client.post("/attachments/actions", json={"action": "inventory"}).raise_for_status()
    client.post("/attachments/actions", json={"action": "process"}).raise_for_status()
    unrelated = b"Item Title,Item Quantity\nIndustrial dust filter,1\n"
    monkeypatch.setattr(linked, "retrieve_attachment", lambda _: unrelated)
    assert linked.process_one_attachment()
    reviewed = next(row for row in client.get("/attachments").json()["items"] if row["digest"])
    path = f"/attachments/{reviewed['id']}"
    details = client.get(path).json()
    body = {"action": "confirm_match", "note": "The original notice names this attachment."}
    assert client.post(path + "/review", json={**body, "parent_document_id": str(uuid4())}).status_code == 409
    parent = details["parents"][0]["document_id"]
    assert client.post(path + "/review", json={**body, "parent_document_id": parent}).json()["state"] == "manual"
    assert client.post(path + "/review", json={"action": "mark_duplicate", "note": "Potential duplicate."}).status_code == 409
    assert client.post(path + "/review", json={"action": "mark_irrelevant", "note": "The only purchased line is an industrial dust filter."}).json()["state"] == "processed"
    details = client.get(path).json()
    assert details["outcome"] == "confirmed_unrelated"
    assert [row["action"] for row in details["review_decisions"]] == ["mark_irrelevant", "confirm_match"]
    assert client.get(path + "/original").content == unrelated
    with database_engine().connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 0


def test_consolidate_duplicate_keeps_official_links_and_one_review(attachment_seed, client):
    payload = make_pdf([])
    digest = sha256(payload).hexdigest()
    keep_original(document_path(digest), payload)
    urls = [f"https://mkp.gem.gov.in/official-specification-{index}.pdf" for index in range(2)]
    with database_engine().begin() as conn:
        parent = conn.scalar(text("SELECT id FROM tender_documents WHERE tender_id=:id"), {"id": attachment_seed})
        conn.execute(text("INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,'pdf',:size,'{}')"),
                     {"digest": digest, "size": len(payload)})
        conn.execute(text("INSERT INTO scan_hosts(host) VALUES('mkp.gem.gov.in')"))
        for index, url in enumerate(urls):
            params = {"id": attachment_seed, "url": url, "digest": digest, "priority": index}
            conn.execute(text("""
                INSERT INTO tender_documents(tender_id,digest,source_url,filename,provenance)
                VALUES(:id,:digest,:url,'spec.pdf','official_retrieval')
            """), params)
            inspection = conn.scalar(text("""
                INSERT INTO attachment_inspections(url,host,kind,role,priority,state,access_requirement,digest,extraction_state)
                VALUES(:url,'mkp.gem.gov.in','pdf','product_specification',:priority,'manual','public_robots_required',:digest,'extracted')
                RETURNING id
            """), params)
            conn.execute(text("""
                INSERT INTO attachment_parents(attachment_id,parent_document_id,page_number,priority)
                VALUES(:attachment,:parent,1,:priority)
            """), {"attachment": inspection, "parent": parent, "priority": index})
    assert client.post("/attachments/actions", json={"action": "deduplicate"}).json()["resolved"] == 1
    assert client.post("/attachments/actions", json={"action": "deduplicate"}).json()["resolved"] == 0
    rows = {row["url"]: row for row in client.get("/attachments").json()["items"]}
    assert rows[urls[0]]["duplicate_of"] == rows[urls[1]]["id"]
    assert rows[urls[1]]["state"] == "manual"
    review = client.get("/attachments?review_only=true&limit=1").json()
    assert review["total"] == review["summary"]["manual"] == 1
    assert review["items"][0]["url"] == urls[1]
    assert review["review_breakdown"] == {"supporting_terms_need_context": 1}
    with database_engine().connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM attachment_parents")) == 2
        assert conn.scalar(text("SELECT count(*) FROM tender_documents WHERE digest=:digest"), {"digest": digest}) == 2


def test_spreadsheet_attachment_durable_checkpoints_resume_13th_worksheet_and_boq_rows(attachment_seed, client):
    workbook = Workbook()
    first = workbook.active
    first.title = "Sheet1"
    first.append(["Item Description", "Quantity"])
    first.append(["Syringe Pump", 2])
    for index in range(2, 13):
        ws = workbook.create_sheet(title=f"Sheet{index}")
        ws.append(["Item Description", "Quantity"])
        ws.append(["Office Desk", 1])
    thirteenth = workbook.create_sheet(title="Sheet13")
    thirteenth.append(["Item Description", "Quantity"])
    thirteenth.append(["ICU Ventilator (V2)", 4])
    buf = BytesIO()
    workbook.save(buf)
    xlsx_bytes = buf.getvalue()
    xlsx_digest = sha256(xlsx_bytes).hexdigest()
    keep_original(document_path(xlsx_digest), xlsx_bytes)
    xlsx_url = "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqDocument/2026/11/13/multi.xlsx"

    csv_lines = ["Item Title,Item Quantity,Unit of Measure,Delivery Period (In number of days)",
                 "Biphasic Defibrillator,1,Number,30"]
    csv_lines.extend(["Excluded Accessory,1,Number,30"] * 2_037)
    csv_lines.append("Mobile C-Arm Machine,2,Number,60")
    csv_bytes = ("\n".join(csv_lines) + "\n").encode("utf-8")
    csv_digest = sha256(csv_bytes).hexdigest()
    keep_original(document_path(csv_digest), csv_bytes)
    csv_url = BOQ.replace("items.csv", "large-boq.csv")

    with database_engine().begin() as conn:
        parent = conn.scalar(text("SELECT id FROM tender_documents WHERE tender_id=:id"), {"id": attachment_seed})
        conn.execute(text("INSERT INTO scan_hosts(host) VALUES('mkp.gem.gov.in') ON CONFLICT DO NOTHING"))
        ids = {}
        for label, url, kind, role, digest, size, priority in (
            ("xlsx", xlsx_url, "xlsx", "boq_document", xlsx_digest, len(xlsx_bytes), 90),
            ("csv", csv_url, "csv", "boq_line_items", csv_digest, len(csv_bytes), 80),
        ):
            conn.execute(text("""
                INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,:kind,:size,'{"items":[],"fields":{},"notes":[]}')
            """), {"digest": digest, "kind": kind, "size": size})
            inspection = conn.scalar(text("""
                INSERT INTO attachment_inspections(url,host,kind,role,priority,state,retrieval_state,access_requirement,digest)
                VALUES(:url,'mkp.gem.gov.in',:kind,:role,:priority,'queued','downloaded','public_robots_required',:digest)
                RETURNING id
            """), {"url": url, "kind": kind, "role": role, "priority": priority, "digest": digest})
            conn.execute(text("""
                INSERT INTO attachment_parents(attachment_id,parent_document_id,page_number,priority)
                VALUES(:attachment,:parent,1,:priority)
            """), {"attachment": inspection, "parent": parent, "priority": priority})
            ids[label] = inspection

    # Pass 1 on the 13-sheet workbook: checkpoints sheets 1..12 and re-queues for sheet 13.
    assert linked.process_one_attachment()
    mid = client.get(f"/attachments/{ids['xlsx']}").json()
    assert mid["state"] == "queued"
    assert mid["findings"]["sheet_coverage"]["completed_sheet_count"] == 12
    assert mid["findings"]["sheet_coverage"]["resumable"] is True
    assert mid["findings"]["sheet_coverage"]["next_cursor"] == {"sheet_index": 13, "sheet_name": "Sheet13", "row": 1}
    assert len(mid["sheet_recovery"]) == 12

    # Pass 2 on the 13-sheet workbook: resumes at sheet 13 without duplicating sheet 1's Syringe Pump.
    assert linked.process_one_attachment()
    done_xlsx = client.get(f"/attachments/{ids['xlsx']}").json()
    assert done_xlsx["state"] == "processed"
    assert done_xlsx["outcome"] == "tender_updated"
    assert [(i["category"], i["quantity"], i["location"]) for i in done_xlsx["findings"]["items"]] == [
        ("INFUSION_PUMPS", 2, "Sheet1, row 2"),
        ("VENTILATORS", 4, "Sheet13, row 2"),
    ]
    assert done_xlsx["findings"]["sheet_coverage"]["complete"] is True
    assert done_xlsx["findings"]["sheet_coverage"]["resumable"] is False
    assert done_xlsx["findings"]["notes"] == []
    assert len(done_xlsx["sheet_recovery"]) == 13

    # Pass 1 on the >2,000-row BOQ CSV: checkpoints partial row 2,001 and re-queues.
    assert linked.process_one_attachment()
    mid_csv = client.get(f"/attachments/{ids['csv']}").json()
    assert mid_csv["state"] == "queued"
    assert mid_csv["findings"]["sheet_coverage"]["resumable"] is True
    assert mid_csv["findings"]["sheet_coverage"]["next_cursor"] == {"sheet_index": 1, "sheet_name": "CSV", "row": 2002}
    assert len(mid_csv["sheet_recovery"]) == 1
    assert mid_csv["sheet_recovery"][0]["status"] == "partial"

    # Pass 2 on the >2,000-row BOQ CSV: resumes and finds the Mobile C-Arm Machine on row 2,040 without duplicating row 2.
    assert linked.process_one_attachment()
    done_csv = client.get(f"/attachments/{ids['csv']}").json()
    assert done_csv["state"] == "processed"
    assert done_csv["outcome"] == "tender_updated"
    assert [(i["category"], i["quantity"], i["location"]) for i in done_csv["findings"]["items"]] == [
        ("DEFIBRILLATORS", 1, "CSV, row 2"),
        ("C_ARM", 2, "CSV, row 2040"),
    ]
    assert done_csv["findings"]["sheet_coverage"]["complete"] is True
    assert done_csv["findings"]["sheet_coverage"]["resumable"] is False
    assert done_csv["sheet_recovery"][0]["status"] == "complete"
    with database_engine().connect() as conn:
        categories = conn.scalars(text("SELECT category_key FROM tender_items ORDER BY category_key")).all()
        assert categories == ["C_ARM", "DEFIBRILLATORS", "INFUSION_PUMPS", "VENTILATORS"]
