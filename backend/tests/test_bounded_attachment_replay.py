from contextlib import nullcontext
from hashlib import sha256
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from critical_app import attachment_recovery as recovery, attachments
from critical_app.attachment_ocr import BILINGUAL_OCR_RECOVERY_VERSION
from critical_app.database import database_engine
from critical_app.documents import document_path, keep_original
from tests.test_attachments import BOQ, CONTENTS, PARENT, attachment_seed, make_pdf
from tests.test_foundation import client, test_schema


def add_attachment(conn, name, *, payload=CONTENTS, kind="csv", priority=90, state="manual",
                   extraction="extracted", retrieval="downloaded", retain=True):
    url = BOQ.replace("items.csv", f"{name}.{kind}")
    digest = sha256(payload).hexdigest()
    if retain:
        keep_original(document_path(digest), payload)
    conn.execute(text("INSERT INTO scan_hosts(host) VALUES('mkp.gem.gov.in') ON CONFLICT DO NOTHING"))
    conn.execute(text("""
        INSERT INTO document_files(digest,kind,bytes,findings)
        VALUES(:digest,:kind,:size,'{}') ON CONFLICT DO NOTHING
    """), {"digest": digest, "kind": kind, "size": len(payload)})
    inspection = conn.scalar(text("""
        INSERT INTO attachment_inspections(url,host,kind,role,priority,state,access_requirement,digest,
                                           retrieval_state,extraction_state)
        VALUES(:url,'mkp.gem.gov.in',:kind,:role,:priority,:state,'public_robots_required',:digest,
               :retrieval,:extraction) RETURNING id
    """), {"url": url, "kind": kind, "role": "boq_line_items" if kind == "csv" else "boq_document",
           "priority": priority, "state": state, "digest": digest, "retrieval": retrieval, "extraction": extraction})
    conn.execute(text("""
        INSERT INTO attachment_parents(attachment_id,parent_document_id,page_number,priority)
        SELECT :inspection,id,1,:priority FROM tender_documents WHERE source_url=:parent
    """), {"inspection": inspection, "parent": PARENT, "priority": priority})
    return inspection, digest


def prohibit_retrieval(*_args, **_kwargs):
    pytest.fail("Local attachment replay reached network retrieval or requested a host slot")


def test_local_manual_claim_only_recovers_and_claims_its_own_queue(monkeypatch):
    queries = []

    def execute(query, parameters):
        queries.append((str(query), parameters))
        return SimpleNamespace(rowcount=0, mappings=lambda: SimpleNamespace(one_or_none=lambda: None))

    conn = SimpleNamespace(execute=execute)
    monkeypatch.setattr(attachments, "database_engine", lambda: SimpleNamespace(begin=lambda: nullcontext(conn)))
    monkeypatch.setattr(attachments, "host_slot_available", prohibit_retrieval)
    assert attachments.process_one_attachment(local_manual_only=True) is False
    assert len(queries) == 2
    for query, params in queries:
        assert params == {"version": recovery.MANUAL_REPLAY_VERSION}
        assert "a.digest IS NOT NULL" in query and "a.extraction_state='extracted'" in query
        assert "scan_hosts" not in query
    assert "count(DISTINCT t.id)=1" in queries[1][0]


def test_ocr_action_checks_readiness_and_queues_only_a_fixed_local_batch(client, monkeypatch):
    monkeypatch.setattr(attachments, "attachment_db", lambda: nullcontext("conn"))
    monkeypatch.setattr(attachments, "find_saved_copies", prohibit_retrieval)
    monkeypatch.setattr(attachments, "local_ocr_recovery_ready", lambda: False)
    assert client.post("/attachments/actions", json={"action": "run_local_ocr"}).status_code == 409
    monkeypatch.setattr(attachments, "local_ocr_recovery_ready", lambda: True)
    calls = []

    def queue(conn, *, limit):
        calls.append((conn, limit))
        return 2

    monkeypatch.setattr(attachments, "queue_local_ocr_recovery", queue)
    assert client.post("/attachments/actions", json={"action": "run_local_ocr"}).json() == {"added": 0, "queued": 2}
    assert calls == [("conn", recovery.MANUAL_REPLAY_BATCH)]


def test_bounded_manual_replay_preserves_provenance_holds_and_decisions(attachment_seed, client, monkeypatch):
    monkeypatch.setattr(attachments, "retrieve_attachment", prohibit_retrieval)
    monkeypatch.setattr(attachments, "host_slot_available", prohibit_retrieval)
    with database_engine().begin() as conn:
        good, digest = add_attachment(conn, "bounded", priority=80)
        corrupt, _ = add_attachment(conn, "missing", payload=CONTENTS + b"\n", priority=70, retain=False)
        ambiguous, _ = add_attachment(conn, "ambiguous", priority=100)
        manual_copy, _ = add_attachment(conn, "manual-copy", priority=100, retrieval="local")
        held, _ = add_attachment(conn, "held", priority=100)
        incidental, _ = add_attachment(conn, "ordinary", state="queued", priority=100)
        conn.execute(text("UPDATE scan_hosts SET block_code='ROBOTS_DISALLOWED' WHERE host='mkp.gem.gov.in'"))
        conn.execute(text("""
            INSERT INTO attachment_review_decisions(attachment_id,action,note,digest)
            VALUES(:id,'keep_unresolved','Keep this reviewed attachment unresolved.',:digest)
        """), {"id": held, "digest": digest})
        conn.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            SELECT :tender,:digest,'manual.csv',url,'manual_upload' FROM attachment_inspections WHERE id=:id
        """), {"tender": attachment_seed, "digest": digest, "id": manual_copy})
        conn.execute(text("""
            WITH other AS (
                INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
                VALUES('gem','GEM/2026/B/8270155','Hospital equipment','gem','https://bidplus.gem.gov.in/showbidDocument/8270155')
                RETURNING id,url
            ), parent AS (
                INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
                SELECT other.id,original.digest,'other.pdf',other.url,'official_retrieval'
                FROM other CROSS JOIN tender_documents original WHERE original.source_url=:parent
                RETURNING id
            )
            INSERT INTO attachment_parents(attachment_id,parent_document_id,page_number,priority)
            SELECT :inspection,id,1,0 FROM parent
        """), {"inspection": ambiguous, "parent": PARENT})
        assert recovery.queue_attributable_manual(conn, limit=1) == 1
        assert conn.scalars(text("SELECT id FROM attachment_inspections WHERE recovery_method=:method"),
                            {"method": recovery.MANUAL_REPLAY_VERSION}).all() == [good]
    assert attachments.process_one_attachment(local_manual_only=True)
    assert attachments.process_one_attachment(local_manual_only=True) is False
    assert client.post("/attachments/actions", json={"action": "reprocess_extracted_manual"}).json() == {"added": 0, "queued": 1}
    assert attachments.process_one_attachment(local_manual_only=True)
    assert client.post("/attachments/actions", json={"action": "reprocess_extracted_manual"}).json() == {"added": 0, "queued": 0}
    assert client.get(f"/attachments/{good}/original").content == CONTENTS
    with database_engine().connect() as conn:
        rows = {row.id: row for row in conn.execute(text("""
            SELECT id,state,outcome,extraction_state,last_error,attempts FROM attachment_inspections
        """))}
        assert rows[good].outcome == "tender_updated"
        assert rows[corrupt].extraction_state == "extracted" and rows[corrupt].last_error == "ORIGINAL_CHECKSUM_FAILED"
        assert all(rows[id_].state == "manual" and rows[id_].attempts == 0 for id_ in (ambiguous, manual_copy, held))
        assert rows[incidental].state == "queued" and rows[incidental].attempts == 0
        assert conn.scalar(text("SELECT block_code FROM scan_hosts WHERE host='mkp.gem.gov.in'")) == "ROBOTS_DISALLOWED"
        assert conn.scalar(text("SELECT count(*) FROM attachment_review_decisions")) == 1
        assert conn.scalar(text("SELECT count(*) FROM verification_jobs")) == 0
        assert conn.scalar(text("SELECT count(*) FROM active_tenders")) == 0


def test_local_ocr_action_queues_only_eligible_protected_pdfs(attachment_seed, client, monkeypatch):
    monkeypatch.setattr(attachments, "local_ocr_recovery_ready", lambda: False)
    assert client.post("/attachments/actions", json={"action": "run_local_ocr"}).status_code == 409
    monkeypatch.setattr(attachments, "local_ocr_recovery_ready", lambda: True)
    monkeypatch.setattr(recovery, "local_ocr_recovery_ready", lambda: True)
    pdf = make_pdf([])
    with database_engine().begin() as conn:
        unread, digest = add_attachment(conn, "unread", payload=pdf, kind="pdf", extraction="ocr_required")
        readable, _ = add_attachment(conn, "readable", payload=pdf, kind="pdf")
        unresolved, _ = add_attachment(conn, "unresolved", payload=pdf, kind="pdf", extraction="ocr_required")
        conn.execute(text("""
            INSERT INTO attachment_review_decisions(attachment_id,action,note,digest)
            VALUES(:id,'keep_unresolved','Keep these pages unresolved.',:digest)
        """), {"id": unresolved, "digest": digest})
    assert client.post("/attachments/actions", json={"action": "run_local_ocr"}).json() == {"added": 0, "queued": 1}
    assert client.post("/attachments/actions", json={"action": "run_local_ocr"}).json() == {"added": 0, "queued": 0}
    monkeypatch.setattr(attachments, "host_slot_available", prohibit_retrieval)
    assert attachments.claim_attachment(local_manual_only=True) is None
    claim = attachments.claim_attachment(local_ocr_only=True)
    assert claim["id"] == unread and claim["recovery_method"] == BILINGUAL_OCR_RECOVERY_VERSION
    assert client.get(f"/attachments/{readable}").json()["state"] == "manual"
