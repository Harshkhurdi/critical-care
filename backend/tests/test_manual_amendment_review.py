import json
from hashlib import sha256
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from critical_app.database import database_engine
from critical_app.document_extract import extract_document
from tests.test_auto_verify import BASE, BID, REF, pdf
from tests.test_foundation import client, migrate, test_schema
from tests.test_legal_chronology import manual_open


NOTICE = BASE + "corrigendum.pdf"


def amendment(reference=REF, closing="09-12-2099 10:00"):
    return pdf([f"Bid Number: {reference}", "Corrigendum Date: 25-11-2026",
                f"Revised Submission Deadline: {closing}", "Revised ventilator quantity: NIL"])


def upload(client, tender, body, name="notice.pdf"):
    response = client.post(f"/tenders/{tender}/documents", content=body, headers={
        "Content-Type": "application/octet-stream", "X-Document-Name": name, "X-Official-Source": NOTICE,
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def review(client, tender, **fields):
    return client.post(f"/tenders/{tender}/verification", json={
        "status": "open", "source_url": NOTICE, "notes": "Read the exact official terms and checked the effective deadline.",
        "deadline_date": "2099-12-01", "deadline_time": "17:00", **fields,
    })


def pending(client, tender):
    response = client.get(f"/tenders/{tender}/evidence")
    assert response.status_code == 200, response.text
    return {row["document_id"] for row in response.json()["pending_manual_amendments"]}


def active_count():
    with database_engine().connect() as connection:
        return connection.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one()


def test_manual_amendment_holds_require_individual_document_decisions(test_schema, client, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tender = manual_open()
    body = amendment()
    mismatched = upload(client, tender, amendment("GEM/2026/B/999"))
    ordinary = upload(client, tender, pdf([f"Bid Number: {REF}", "Closing Date: 02-12-2099 10:00"]))
    assert active_count() == 1
    assert pending(client, tender) == set()
    first = upload(client, tender, body)
    second = upload(client, tender, amendment(closing="14-12-2099 10:00"), name="notice-2.pdf")
    assert upload(client, tender, body) == first
    assert active_count() == 0
    assert pending(client, tender) == {first, second}
    with database_engine().begin() as connection:
        assert connection.exec_driver_sql("SELECT procurement_status,deadline_date::text FROM tenders").one() == ("open", "2099-12-01")
        connection.execute(text("UPDATE tender_documents SET provenance='official_retrieval' WHERE id=:id"), {"id": first})
        another = connection.scalar(text("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            SELECT identity_namespace,'GEM/2026/B/999','Unrelated tender',source_key,:url FROM tenders WHERE id=:id
            RETURNING id
        """), {"id": tender, "url": BID.replace("bid.pdf", "other-bid.pdf")})
    assert review(client, tender).status_code == 200
    assert pending(client, tender) == {first, second}
    for invalid in (mismatched, ordinary, str(uuid4())):
        assert review(client, tender, reviewed_document_id=invalid).status_code == 422
    assert review(client, another, reviewed_document_id=first).status_code == 422
    response = review(client, tender, reviewed_document_id=first)
    assert response.status_code == 200 and response.json()["reviewed_document_id"] == first
    assert pending(client, tender) == {second}
    assert active_count() == 0
    assert review(client, tender, reviewed_document_id=second).status_code == 200
    assert pending(client, tender) == set()
    assert upload(client, tender, body) == first
    assert pending(client, tender) == set()
    assert active_count() == 1
    evidence = client.get(f"/tenders/{tender}/evidence").json()
    assert {row["reviewed_document_id"] for row in evidence["verifications"]} == {None, first, second}


def test_migration_adds_hold_for_legacy_matching_manual_amendment(test_schema):
    migrate()
    tender = manual_open()
    config = Config("alembic.ini")
    command.downgrade(config, "0022_equipment_scope_review")
    body = amendment()
    digest = sha256(body).hexdigest()
    with database_engine().begin() as connection:
        connection.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,'pdf',:size,CAST(:findings AS jsonb))
        """), {"digest": digest, "size": len(body), "findings": json.dumps(extract_document(body, "pdf"))})
        connection.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename) VALUES (:id,:digest,'old.pdf')
        """), {"id": tender, "digest": digest})
    assert active_count() == 1
    migrate()
    assert active_count() == 0
    command.downgrade(config, "0022_equipment_scope_review")
    assert active_count() == 1
