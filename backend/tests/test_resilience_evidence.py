"""Lot-scoped legal evidence and non-destructive saved-document replay."""

from datetime import date, datetime, timezone
from hashlib import sha256
import json

from sqlalchemy import text

from critical_app import auto_verify_evidence as writer
from critical_app.auto_verify import lock_tender
from critical_app.database import database_engine
from critical_app.document_extract import extract_sections, purchase_table
from critical_app.reviewed_originals import HITES_JHAJJAR_2026
from tests.test_foundation import migrate, test_schema


RECORD = HITES_JHAJJAR_2026
REFERENCE = RECORD.listing_id
URL = RECORD.url
LOT = "2026_HITE_290734_3"


def schedule(*, deadline=None, legal=None):
    header = ["S. No.", "Lot ID", "Description", "Quantity"]
    row = ["1", LOT, "Patient monitor", "15"]
    if deadline:
        header.append("Submission Deadline")
        row.append(deadline)
    findings = extract_sections([("Page 1", f"Tender No: {REFERENCE}\nDated: 12-12-2026\n{legal or ''}")], [],
                                layout_fields={"Page 1": purchase_table([header, row], "Page 1")})
    assert findings["lots"][0]["lot_key"] == LOT
    assert findings["fields"]["bid_reference"]["value"] == REFERENCE
    if deadline:
        assert findings["lots"][0]["deadline"] == deadline
    return findings


class RecordingConnection:
    def __init__(self, *, has_lots=False):
        self.statements = []
        self.has_lots = has_lots

    def execute(self, statement, params=None):
        self.statements.append((str(statement), params or {}))

    def scalar(self, statement, params=None):
        return self.has_lots and "FROM tender_lots" in str(statement)


def test_lot_notice_cannot_promote_parent_status_or_deadline(monkeypatch, tmp_path):
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    conn = RecordingConnection()
    blob = b"fixture original"
    digest = sha256(blob).hexdigest()
    tender = {"id": "fixture", "source_key": "hites", "official_id": REFERENCE, "url": URL,
              "verified_reference": None}
    job = {"id": 1, "tender_id": tender["id"], "action": "verify"}
    findings = schedule(legal="Tender Status: Cancelled")
    assert findings["fields"]["declared_status"]["value"].lower() == "cancelled"
    result = writer.persist_document(conn, job, tender, {"kind": "document", "url": URL},
                                     blob, "pdf", digest, findings)
    assert result[:2] == ("partial", "MATERIAL_AMENDMENT_REVIEW")
    assert any("INSERT INTO tender_lots" in sql and params["key"] == LOT for sql, params in conn.statements)
    assert any(params.get("field") == "lot_scope_declared_status" for _, params in conn.statements)
    assert not any("UPDATE tenders" in sql for sql, _ in conn.statements)


def seed(conn):
    conn.execute(text("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',:url)"), {"url": URL})
    tender_id = conn.scalar(text("""
        INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,procurement_status,deadline_date)
        VALUES ('hites',:ref,'Programme','hites',:url,'open','2099-01-01') RETURNING id
    """), {"ref": REFERENCE, "url": URL})
    return tender_id


def test_lot_deadline_enrichment_preserves_other_lots_and_parent(test_schema):
    migrate()
    with database_engine().begin() as conn:
        tender_id = seed(conn)
        job_id = conn.scalar(text("INSERT INTO verification_jobs(tender_id,action) VALUES (:id,'verify') RETURNING id"),
                             {"id": tender_id})
        job = {"id": job_id, "tender_id": tender_id, "action": "verify"}
        tender = lock_tender(conn, tender_id)
        step = {"kind": "document", "url": URL}
        now = datetime.now(timezone.utc)
        first = schedule()
        sibling = {**first["lots"][0], "lot_key": "2026_HITE_290734_4", "lot_label": "Ventilator"}
        first["lots"].append(sibling)
        writer.persist_hites_lots(conn, job, tender, step, first, "a"*64, now)
        writer.persist_hites_lots(conn, job, tender, step, schedule(deadline="18-12-2026"), "b"*64, now)
        writer.persist_hites_lots(conn, job, tender, step, schedule(deadline="18-12-2026 13:00"), "c"*64, now)
        writer.persist_hites_lots(conn, job, tender, step, schedule(deadline="19-12-2026 14:00"), "d"*64, now)
        rows = conn.execute(text("SELECT lot_key,deadline_date,deadline_at,source_digest FROM tender_lots ORDER BY lot_key")).all()
        assert rows[0][0:2] == (LOT, date(2026,12,18))
        assert rows[0][2] == datetime(2026,12,18,7,30,tzinfo=timezone.utc)  # 13:00 IST stored as an instant
        assert rows[0][3] == "c"*64
        assert rows[1] == (sibling["lot_key"], None, None, "a"*64)
        assert conn.execute(text("SELECT procurement_status,deadline_date FROM tenders")).one() == ("open", date(2099,1,1))
        assert conn.scalar(text("SELECT count(*) FROM verification_evidence WHERE field='published_lot_deadline'")) == 3


def test_failed_replay_preserves_successful_shared_findings(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    blob = b"original retained"
    digest = sha256(blob).hexdigest()
    writer.keep_original(writer.document_path(digest), blob)
    previous = {"parser_version": "old-success", "fields": {}, "items": [{"description": "Patient monitor"}], "notes": []}
    failed = {"parser_version": "new-failed", "fields": {}, "items": [], "destinations": [],
              "notes": ["Document extraction failed."]}
    with database_engine().begin() as conn:
        tender_id = seed(conn)
        conn.execute(text("INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,'pdf',:size,CAST(:f AS jsonb))"),
                     {"digest": digest, "size": len(blob), "f": json.dumps(previous)})
        doc_id = conn.scalar(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:id,:digest,'fixture.pdf',:url,'official_retrieval') RETURNING id"""),
            {"id": tender_id, "digest": digest, "url": URL})
        job_id = conn.scalar(text("INSERT INTO verification_jobs(tender_id,action) VALUES (:id,'reprocess_saved') RETURNING id"),
                             {"id": tender_id})
        result = writer.persist_document(conn, {"id": job_id, "tender_id": tender_id, "action": "reprocess_saved"},
                                         lock_tender(conn, tender_id), {"kind": "document", "url": URL},
                                         blob, "pdf", digest, failed)
        assert result[:2] == ("partial", "EXTRACTION_FAILED")
        assert conn.scalar(text("SELECT findings FROM document_files WHERE digest=:digest"), {"digest": digest}) == previous
        assert conn.scalar(text("SELECT digest FROM tender_documents WHERE id=:id"), {"id": doc_id}) == digest
        assert writer.read_protected_original(digest) == blob
