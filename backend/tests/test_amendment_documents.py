from hashlib import sha256
from pathlib import Path

import pymupdf
import pytest
from fastapi import HTTPException

from critical_app import auto_verify as worker
from critical_app.adapters import FetchError
from critical_app.adapters.gem_corrigenda import parse_corrigendum
from critical_app.auto_verify_sources import document_route
from critical_app.database import database_engine
from critical_app.document_extract import extract_document
from critical_app.verification import VerificationInput, record_verification
from tests.test_auto_verify import BID, REF, pdf, run_to_finish, seed
from tests.test_foundation import migrate, test_schema


UPLOAD = ("https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath="
          "SLA_UPLOAD_PATH/2026/Oct/" + REF.replace("/", "_") + "/CLM0010/example.pdf")


def buyer_cover(url=UPLOAD, date="21-10-2026"):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((30, 50), f"Bid Number: {REF}\nDated: {date}\nBid Corrigendum\n{REF}-C11")
        page.insert_text((30, 160), "Buyer uploaded ATC document Click here to view the file.")
        page.insert_link({"kind": pymupdf.LINK_URI, "from": page.search_for("Click here to view the file")[0], "uri": url})
        return doc.tobytes()


def test_cover_attachment_requires_the_exact_buyer_label_route_and_same_bid():
    assert document_route(UPLOAD) == (UPLOAD, "pdf")
    result = extract_document(buyer_cover(), "pdf")["amendment"]
    assert result["identifier"] == REF + "-C11"
    assert result["attachments"] == [{"location": "Page 1", "url": UPLOAD}]
    for other in (UPLOAD.replace("8049724", "2"), UPLOAD + "&unused=true", UPLOAD.replace("gov.in", "gov.in.invalid")):
        result = extract_document(buyer_cover(other), "pdf")["amendment"]
        assert result["attachments"] == [] and result["unread_attachment"]


def test_retained_bilaspur_cover_dates_accepted_change_and_skips_rejected_requests():
    digest = "052e8a6ba7a0850dd7579bf4ecd48a91b4274b64e7e21894ee559f90c7b31a56"
    path = Path(__file__).resolve().parents[2] / ".runtime/documents/05" / digest
    if not path.is_file():
        pytest.skip("The retained Bilaspur transport ventilator amendment is unavailable.")
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == digest
    findings = extract_document(blob, "pdf")
    assert findings["fields"]["publication_date"]["value"] == "21-10-2026"
    notice = findings["amendment"]
    assert notice["identifier"] == "GEM/2026/B/7060078-C11" and notice["superseding_terms"]
    assert len(notice["attachments"]) == 1 and notice["attachments"][0]["location"] == "Page 3"
    assert notice["technical_revisions"] == [{
        "location": "Page 7", "row": "1", "issue_date": "26-09-2026",
        "previous": "Tidal Volume in ml 20 ml or less- 300ml or more",
        "revised": "Tidal Volume in 30 ml or less- 300 ml or more",
    }]


def test_observed_auto_extension_requires_paired_labels_without_other_material():
    body = ("<p>Corrigendum Details</p><div>Modified On: 2026-11-21 15:30:32</div>"
            "<div>Bid extended to 2026-11-28 11:00:00 (Auto Extension)</div>"
            "<div>Bid Opening Date: 2026-11-29 11:00:00 (Auto Extension)</div>")
    assert parse_corrigendum(body)["closing"] == "2026-11-28 11:00:00"
    for other in (body.replace(" (Auto Extension)", "", 1), body + "<p>Amended terms</p>", body + '<a href="/terms">Terms</a>'):
        with pytest.raises(FetchError) as failure:
            parse_corrigendum(other)
        assert failure.value.error_code == "AMENDMENT_REVIEW"


def test_primary_undated_material_notice_stays_held(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed()
    monkeypatch.setattr(worker, "retrieve_document", lambda url: (buyer_cover(date="unconfirmed"), "pdf"))
    monkeypatch.setattr(worker, "fetch_listing", lambda *_: ([{"key": "known", "reference": REF, "url": BID}], "a" * 64))
    worker.enqueue(worker.VerificationRequest(tender_id=tender, action="verify"))
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT url FROM pending_tender_legal_review").scalar_one() == BID
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_steps WHERE kind='related'").scalar_one() == 0


def test_revised_deadline_cannot_clear_an_unreviewed_quantity_and_delivery_change(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed()
    notice_url = BID.replace("bid.pdf", "amendment.pdf")
    original = pdf(["Bid Number: " + REF, "Closing Date: 01-12-2099 10:00"])
    notice = pdf(["Bid Number: " + REF, "Corrigendum Date: 15-10-2020",
                  "Revised Submission Deadline: 09-12-2099 10:00", "Revised ventilator quantity: NIL",
                  "Delivery of all ventilators is now Bengaluru instead of Chandigarh."])
    monkeypatch.setattr(worker, "retrieve_document", lambda url: (notice if url == notice_url else original, "pdf"))
    monkeypatch.setattr(worker, "fetch_listing", lambda *_: ([{"key": "known", "reference": REF, "url": BID,
                         "linked_notices": [{"url": notice_url}]}], "a" * 64))
    worker.enqueue(worker.VerificationRequest(tender_id=tender, action="verify"))
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT url FROM pending_tender_legal_review").scalar_one() == notice_url
        assert conn.exec_driver_sql("SELECT deadline_date::text FROM tenders").scalar_one() == "2099-12-01"
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_evidence WHERE field='effective_amendment_date'").scalar_one() == 0
        assert "quantity: NIL" in conn.exec_driver_sql(
            "SELECT excerpt FROM verification_evidence WHERE field='unreviewed_amendment_terms'").scalar_one()


def test_primary_material_notice_and_nested_attachment_require_separate_checks(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = seed()
    calls = []
    child = pdf(["Ref No of GeM Bid No.: " + REF, "Issue Date: 26-09-2026", "Name of the Bid: Transport Ventilator"])
    def retrieve(url):
        calls.append(url)
        return (child if url == UPLOAD else buyer_cover()), "pdf"
    monkeypatch.setattr(worker, "retrieve_document", retrieve)
    monkeypatch.setattr(worker, "fetch_listing", lambda *_: ([{"key": "known", "reference": REF, "url": BID}], "a" * 64))
    def check(url):
        record_verification(tender, VerificationInput(status="unknown", source_url=url, notes="Checked the official terms."))
    with pytest.raises(HTTPException) as error:
        check(UPLOAD)
    assert error.value.status_code == 422
    worker.enqueue(worker.VerificationRequest(tender_id=tender, action="verify"))
    run_to_finish(tender)
    assert calls == [BID, UPLOAD]
    with database_engine().connect() as conn:
        assert set(conn.exec_driver_sql("SELECT url FROM pending_tender_legal_review").scalars()) == {BID, UPLOAD}
        assert conn.exec_driver_sql("SELECT count(*) FROM tender_documents").scalar_one() == 2
        assert conn.exec_driver_sql("SELECT value FROM verification_evidence WHERE field='amendment_date'").scalar_one() == "26-09-2026"
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    check(BID)
    with database_engine().connect() as conn:
        assert set(conn.exec_driver_sql("SELECT url FROM pending_tender_legal_review").scalars()) == {UPLOAD}
    check(UPLOAD)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM pending_tender_legal_review").scalar_one() == 0
