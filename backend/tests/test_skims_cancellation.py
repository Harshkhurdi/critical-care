import json
from hashlib import sha256

import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app.adapters import gem_public_status
from critical_app.database import database_engine
from tests.test_auto_verify import pdf, run_to_finish
from tests.test_foundation import migrate, test_schema


def archive(conn, article, reference=worker.SKIMS_REFERENCE):
    url = worker.SKIMS_IMPORTS + worker.SKIMS_ARTICLES[article]
    payload = {"listing_notice_id": article, "reference": reference, "listed_references": [reference],
               "kind": "supplemental", "url": url, "notice_url": url}
    conn.execute(text("""
        INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash)
        VALUES ('skims',:url,:key,CAST(:payload AS jsonb),:digest)
    """), {"url": worker.SKIMS_IMPORTS, "key": worker.stable_hash("skims", article),
           "payload": json.dumps(payload), "digest": sha256(json.dumps(payload).encode()).hexdigest()})


def registry(conn):
    conn.exec_driver_sql("""INSERT INTO sources(key,name,url) VALUES
        ('skims','SKIMS Soura','https://skims.ac.in'),('gem','GeM','https://bidplus.gem.gov.in')""")


def test_prebid_and_other_references_do_not_create_a_cancelled_tender(test_schema):
    migrate()
    with database_engine().begin() as conn:
        registry(conn)
        archive(conn, "10593")
        archive(conn, "10719", "GEM/2026/B/1234567")
    assert not worker.run_one_verification()
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM tenders").scalar_one() == 0


@pytest.mark.parametrize("result", ["cancelled", "missing", "other_original", "damaged_file", "wrong_reference"])
def test_archived_cancellation_through_worker(test_schema, monkeypatch, tmp_path, result):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    with database_engine().begin() as conn:
        registry(conn)
        archive(conn, "10719")
    reference = "GEM/2026/B/1234567" if result == "wrong_reference" else worker.SKIMS_REFERENCE
    body = pdf(["Bid Number: " + reference, "Item Category: ICU Ventilator",
                "Consignee Address: SKIMS Soura, Srinagar, Jammu and Kashmir", "Closing Date: 14-07-2026 15:00"])
    monkeypatch.setattr(worker, "retrieve_document", lambda url: (body, "pdf") if url == worker.SKIMS_ORIGINAL
                        else pytest.fail("Unexpected download"))
    listing_digest = "c" * 64
    def exact_check(reference):
        assert reference == worker.SKIMS_REFERENCE
        if result == "missing":
            return None, listing_digest
        if result == "damaged_file":
            digest = sha256(body).hexdigest()
            (tmp_path / "documents" / digest[:2] / digest).write_bytes(b"altered")
        identifier = 9407844 if result == "other_original" else 9407843
        return {"b_status": [3], "b_bid_type": [1], "b_id": [identifier]}, listing_digest
    monkeypatch.setattr(gem_public_status, "standard_row", lambda ref, *args: exact_check(ref))
    monkeypatch.setattr(worker, "fetch_listing", lambda *args: pytest.fail("Unexpected ongoing search"))
    assert worker.run_one_verification()
    with database_engine().begin() as conn:
        tender = conn.exec_driver_sql("SELECT id FROM tenders").scalar_one()
        archive(conn, "10593")
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_jobs").scalar_one() == 1
        assert conn.exec_driver_sql("SELECT tender_id FROM source_observations").scalars().all() == [tender, tender]
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
        status = conn.exec_driver_sql("SELECT procurement_status FROM tenders").scalar_one()
        assert status == ("cancelled" if result == "cancelled" else "unknown")
        records = conn.exec_driver_sql("""SELECT field,source_url,document_hash FROM verification_evidence
            WHERE field IN ('gem_cancelled_status','effective_terminal_status') ORDER BY field""").all()
        assert records == ([(name, worker.gem.LISTING, listing_digest) for name in
                           ("effective_terminal_status", "gem_cancelled_status")] if result == "cancelled" else [])
