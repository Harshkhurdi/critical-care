"""Inspect official links found in protected procurement originals."""

from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
from pathlib import Path, PurePosixPath
import re
from time import monotonic
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.adapters.public_http import check_robots, has_captcha, public_get
from critical_app.adapters.types import FetchError
from critical_app.attachment_access import docx_findings, reviewed_buyer_file
from critical_app.attachment_csv import extract_boq_csv
from critical_app.attachment_inventory import (
    INVENTORY_BATCH, INVENTORY_PARENTS, phase5_inventory, priority_for, save_inventory, scan_additional_inventory,
)
from critical_app.attachment_models import AttachmentAction, AttachmentReview
from critical_app.attachment_ocr import (
    BILINGUAL_OCR_RECOVERY_VERSION, OCR_CHECKPOINT_VERSIONS, OCR_RECOVERY_VERSION, recover_attachment_pdf,
)
from critical_app.attachment_recovery import (
    ACCESS_RECOVERY_VERSION, ATTRIBUTABLE_MANUAL_REVIEW, BOQ_RECOVERY_VERSION, HLL_ATC_RECOVERY_VERSION,
    MANUAL_REPLAY_BATCH, MANUAL_REPLAY_JOINS, MANUAL_REPLAY_VERSION, OFFICIAL_PARENT_EVIDENCE,
    SHEET_RECOVERY_VERSION, WORD_RECOVERY_VERSION, find_saved_copies, link_official_corrigendum_copies,
    local_ocr_recovery_ready, queue_extracted_manual, queue_local_ocr_recovery,
    queue_supported_recovery as _queue_supported_recovery, recover_interrupted, resolve_exact_attachment_duplicates,
)
from critical_app.attachment_routes import (
    ACCESS_CODES, BIDPLUS, BOQ_CSV, BOQ_PDF, CORRIGENDUM, FILE_NAME, FULFILMENT, MARKETPLACE,
    ORDER_PREFIX, PROCUREMENT_TEXT, REGION_TEXT, SPEC_PDF, UPLOAD_DATE, Route, attachment_route, audited_url,
)
from critical_app.auto_verify_evidence import legal_attachment_reference
from critical_app.database import MAX_CONCURRENT_HOSTS, database_engine, host_slot_available
from critical_app.document_extract import (
    MAX_COLUMNS, MAX_DOCUMENT_BYTES, MAX_PAGES, MAX_ROWS, MAX_SHEET_ITEMS, PARSER_VERSION, PDF_EXTRACTION_LOCK,
    extract_document, item_suggestion,
)
from critical_app.documents import document_path, document_space_available, keep_original, read_protected_original
from critical_app.hll_bathinda_delivery import (
    DELIVERY_DOCUMENTS as BATHINDA_DELIVERY, MONITORING_DOCUMENTS as BATHINDA_MONITORING,
    ORIGINAL_DIGEST as BATHINDA_ORIGINAL, ORIGINAL_URL as BATHINDA_ORIGINAL_URL,
    REFERENCE as BATHINDA_REFERENCE,
)
from critical_app.hll_hp_delivery import HLL_HP_ATC, HLL_HP_ATC_URL, HLL_HP_ORIGINAL
from critical_app.portal_route_policy import blocked_resource_sql, is_route_hold, record_resource_hold
from critical_app.processing_metrics import measure_job
from critical_app.reviewed_purchase_packages import without_package_binding

router = APIRouter(prefix="/attachments")
log = logging.getLogger(__name__)
MANIFEST = Path(__file__).with_name("phase5_attachment_manifest.json")
HOST_LIMIT = MAX_CONCURRENT_HOSTS
LEASE = timedelta(minutes=3)
RETRY_LIMIT = 3
SPREADSHEET_KINDS = {"csv", "xls", "xlsx"}
OCR_METHODS = {OCR_RECOVERY_VERSION, BILINGUAL_OCR_RECOVERY_VERSION}
LOCAL_PDF_REPLAY_METHODS = {*OCR_METHODS, MANUAL_REPLAY_VERSION}
ATTACHMENT_HOLD = blocked_resource_sql(page_key="'attachment'", source_key="'attachment'")


def refresh_inventory(conn):
    manifest = json.loads(MANIFEST.read_text())
    parents = {}
    rows = conn.execute(text(INVENTORY_PARENTS + " AND d.digest=ANY(:digests)"),
                        {"digests": manifest["parent_sha256"]}).mappings()
    for row in rows:
        parents.setdefault(row["digest"], []).append(row)
    if not parents:
        return 0
    if set(parents) != set(manifest["parent_sha256"]):
        raise ValueError("Some archived evidence PDFs lack a saved parent tender. Restore the audit records before inventory.")
    return save_inventory(conn, phase5_inventory(manifest), parents, legacy=True)


ROW_SELECT = """
    SELECT a.id,a.url,a.host,a.kind,a.role,a.priority,a.state,a.outcome,a.retrieval_state,
        a.extraction_state,a.verification_state,a.attempts,a.digest,a.relevant,a.duplicate,
        a.last_error,a.detail,a.http_status,a.access_requirement,a.retry_at,a.discovered_at,a.legacy,a.recovery_method,
        a.duplicate_of,
        a.digest IS NOT NULL AS local_copy,
        coalesce(a.retry_at<=clock_timestamp(),false) AS retry_eligible,
        parent.reference,parent.source_key,parent.parent_url,parent.published_at
    FROM attachment_inspections a
    LEFT JOIN LATERAL (
        SELECT coalesce(t.verified_reference,t.official_id) AS reference,t.source_key,
            coalesce(d.source_url,t.url) AS parent_url,p.published_at
        FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
        JOIN tenders t ON t.id=d.tender_id WHERE p.attachment_id=a.id
        ORDER BY p.priority DESC, t.id, d.id LIMIT 1
    ) parent ON true
"""
SUMMARY = """
    SELECT count(*) AS total,count(*) FILTER (WHERE legacy) AS legacy,
        count(*) FILTER (WHERE state='pending') AS pending,
        count(*) FILTER (WHERE state='queued') AS queued,count(*) FILTER (WHERE state='running') AS running,
        count(*) FILTER (WHERE retrieval_state='downloaded') AS downloaded,
        count(*) FILTER (WHERE digest IS NOT NULL) AS local,
        count(*) FILTER (WHERE duplicate) AS duplicate,
        count(*) FILTER (WHERE extraction_state='extracted') AS extracted,
        count(*) FILTER (WHERE extraction_state='ocr_required') AS ocr_required,
        count(*) FILTER (WHERE relevant) AS relevant,
        count(*) FILTER (WHERE outcome='confirmed_unrelated') AS irrelevant,
        count(*) FILTER (WHERE outcome='candidate_created') AS candidate_created,
        count(*) FILTER (WHERE outcome='tender_updated') AS tender_updated,
        count(*) FILTER (WHERE outcome='evidence_recovered') AS evidence_recovered,
        count(*) FILTER (WHERE state='failed') AS failed,
        count(*) FILTER (WHERE last_error='CAPTCHA_REQUIRED') AS captcha,
        count(*) FILTER (WHERE state='blocked') AS blocked,
        count(*) FILTER (WHERE state='manual') AS manual,
        count(*) FILTER (WHERE retrieval_state='failed') AS failed_retrievals,
        count(*) FILTER (WHERE state='pending' OR retry_at<=clock_timestamp()) AS eligible
    FROM attachment_inspections
"""


@contextmanager
def attachment_db(*, snapshot=False):
    try:
        with database_engine().begin() as conn:
            if snapshot:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield conn
    except SQLAlchemyError:
        raise HTTPException(503, "Attachment storage is unavailable. Check the local database and migrations.") from None
    except (ValueError, OSError) as exc:
        if snapshot:
            raise HTTPException(503, "Attachment inspection is unavailable.") from None
        raise HTTPException(409, str(exc)) from None


@router.get("")
def attachments(limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0), review_only: bool = False):
    with attachment_db(snapshot=True) as conn:
        summary = dict(conn.execute(text(SUMMARY)).mappings().one())
        items = conn.execute(text(ROW_SELECT + """
            WHERE NOT :review_only OR a.state='manual'
            ORDER BY a.priority DESC,a.url LIMIT :limit OFFSET :offset
        """), {"limit": limit, "offset": offset, "review_only": review_only}).mappings()
        breakdown = Counter()
        for row in conn.execute(text("""
            SELECT state,outcome,kind,role,digest IS NOT NULL AS digest,extraction_state,
                retrieval_state,detail,count(*) AS n
            FROM attachment_inspections WHERE state='manual'
            GROUP BY state,outcome,kind,role,digest IS NOT NULL,extraction_state,retrieval_state,detail
        """)).mappings():
            reason, _ = attachment_review_action(row)
            breakdown[reason or "other_review"] += row["n"]
        return {"summary": summary, "total": summary["manual" if review_only else "total"],
                "items": [attachment_result(row) for row in items], "review_breakdown": dict(breakdown)}


def attachment_review_action(row):
    reason = None
    action = None
    if row["outcome"] == "requires_captcha_assistance":
        reason, action = "captcha_required", "Complete the portal challenge in your browser and import the original."
    elif row["outcome"] == "access_prohibited":
        reason, action = "official_access_restricted", "Use the permitted official portal or ask the publisher for access."
    elif row["outcome"] == "temporarily_unavailable":
        reason, action = "temporarily_unavailable", "Retry only when the portal is available and the retry becomes eligible."
    elif row["state"] == "failed":
        reason, action = "extraction_failure", "Inspect the retained original or supply a readable official copy."
    elif row["state"] == "manual":
        if not row["digest"]:
            if row["kind"] == "doc":
                reason, action = "unsupported_document_format", "Open the official file manually and import a readable copy with its source URL."
            elif row["role"] == "corrigendum":
                reason, action = "official_access_restricted", "Use the institution’s official publication of the corrigendum and compare its hash."
            else:
                reason, action = "official_route_unverified", "Review the publisher’s file route and match it to the original notice."
        elif row["extraction_state"] == "ocr_required":
            reason, action = "unread_document_pages", "Inspect the saved page results and obtain clearer official pages where needed."
        elif "matching official parent" in (row["detail"] or ""):
            reason, action = "uncertain_document_match", "Compare the exact tender ID and parent reference."
        elif row["retrieval_state"] == "official_alternative":
            reason, action = "material_terms_need_confirmation", "Review the checksum-matched official copy and confirm which technical terms apply."
        elif "incomplete or conflicting" in (row["detail"] or ""):
            reason, action = "incomplete_or_conflicting_extraction", "Inspect the affected pages and extracted fields."
        elif row["role"] in {"buyer_terms", "product_specification"}:
            reason, action = "supporting_terms_need_context", "Compare these terms with the official purchased lines, consignee schedule or amendments."
        else:
            reason, action = "missing_purchased_item_evidence", "Check whether the document contains qualifying purchased equipment or ancillary items."
    return reason, action


def attachment_result(row):
    reason, action = attachment_review_action(row)
    return {**row, "review_reason": reason, "next_review_action": action}


def queue_supported_recovery(conn):
    return _queue_supported_recovery(conn, extract_linked_document=extract_linked_document)


@router.post("/actions")
def attachment_action(body: AttachmentAction, request: Request):
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Attachment controls require a JSON request.")
    with attachment_db() as conn:
        if body.action == "reprocess_extracted_manual":
            return {"added": 0, "queued": queue_extracted_manual(conn)}
        if body.action == "run_local_ocr":
            if not local_ocr_recovery_ready():
                raise HTTPException(409, "Local OCR requires available storage and working English and Hindi OCR models.")
            return {"added": 0, "queued": queue_local_ocr_recovery(conn, limit=MANUAL_REPLAY_BATCH)}
        # Explicit inventory refresh rescans protected audit parents by checksum.
        added = refresh_inventory(conn) if body.action == "inventory" else 0
        inspected = None
        if body.action == "inventory_additional":
            added, inspected = scan_additional_inventory(conn)
        recovered = recover_interrupted(conn) if body.action == "resume" else 0
        find_saved_copies(conn)
        queued = 0
        if body.action in {"process", "resume"}:
            queued = conn.execute(text("""
                UPDATE attachment_inspections SET state='queued',updated_at=clock_timestamp()
                WHERE state='pending'
            """)).rowcount
        elif body.action == "retry_failed":
            queued = conn.execute(text("""
                UPDATE attachment_inspections SET state='queued',retry_at=NULL,updated_at=clock_timestamp()
                WHERE state='failed' AND retry_at<=clock_timestamp()
            """)).rowcount
        elif body.action == "recover_supported":
            queued = queue_supported_recovery(conn)
        result = {"added": added, "queued": queued + recovered}
        if body.action == "deduplicate":
            result["resolved"] = resolve_exact_attachment_duplicates(conn)
        if inspected is not None:
            result["inspected"] = inspected
        return result


@router.get("/{attachment_id}")
def attachment_detail(attachment_id: str):
    with attachment_db(snapshot=True) as conn:
        row = conn.execute(text(ROW_SELECT + " WHERE a.id::text=:id"), {"id": attachment_id}).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Linked file not found.")
        data = attachment_result(row)
        data["findings"] = conn.scalar(text("SELECT findings FROM document_files WHERE digest=:digest"),
                                       {"digest": row["digest"]})
        data["parents"] = [dict(parent) for parent in conn.execute(text("""
            SELECT t.official_id,d.id AS document_id,t.source_key,coalesce(d.source_url,t.url) AS url,d.digest,p.page_number,p.published_at
            FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
            JOIN tenders t ON t.id=d.tender_id WHERE p.attachment_id=:id
            ORDER BY p.priority DESC,t.official_id,p.page_number
        """), {"id": row["id"]}).mappings()]
        data["page_recovery"] = [dict(item) for item in conn.execute(text("""
            SELECT DISTINCT ON (page_number) page_number,checkpoint->>'status' AS status,checkpoint->>'reason' AS reason,
                   left(checkpoint->>'text',900) AS text
            FROM attachment_page_checkpoints WHERE digest=:digest AND parser_version=ANY(:versions)
            ORDER BY page_number,(checkpoint->>'status' IN ('blank','native_text','ocr')) DESC NULLS LAST,
                     array_position(CAST(:versions AS text[]),parser_version) DESC
        """), {"digest": row["digest"], "versions": list(OCR_CHECKPOINT_VERSIONS)}).mappings()]
        data["sheet_recovery"] = [dict(item) for item in conn.execute(text("""
            SELECT page_number AS sheet_index,checkpoint->>'sheet_name' AS sheet_name,
                   checkpoint->>'status' AS status,(checkpoint->>'rows_inspected')::int AS rows_inspected,
                   (checkpoint->>'last_row')::int AS last_row,(checkpoint->>'items_found')::int AS items_found,
                   coalesce((checkpoint->>'columns_truncated')::boolean,false) AS columns_truncated
            FROM attachment_page_checkpoints WHERE digest=:digest AND parser_version=:sheet_version
            ORDER BY page_number
        """), {"digest": row["digest"], "sheet_version": SHEET_RECOVERY_VERSION}).mappings()]
        data["review_decisions"] = [dict(item) for item in conn.execute(text("""
            SELECT action,note,reviewed_at FROM attachment_review_decisions WHERE attachment_id=:id
            ORDER BY id DESC LIMIT 10
        """), {"id": row["id"]}).mappings()]
        return data


@router.post("/{attachment_id}/review")
def review_attachment(attachment_id: UUID, review: AttachmentReview):
    action = review.action
    with attachment_db() as conn:
        row = conn.execute(text("""
            SELECT * FROM attachment_inspections WHERE id=:id FOR UPDATE
        """), {"id": attachment_id}).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Linked file not found.")
        if action in {"reprocess_unread", "retry_retrieval"}:
            if action == "reprocess_unread":
                updated = conn.execute(text("""
                    UPDATE attachment_inspections SET state='queued',recovery_method=:ocr,updated_at=clock_timestamp()
                    WHERE id=:id AND state='manual' AND kind='pdf' AND digest IS NOT NULL
                      AND extraction_state='ocr_required' AND recovery_method IS DISTINCT FROM :ocr
                      AND recovery_method IS DISTINCT FROM :bilingual
                """), {"id": attachment_id, "ocr": OCR_RECOVERY_VERSION,
                        "bilingual": BILINGUAL_OCR_RECOVERY_VERSION}).rowcount
            else:
                updated = conn.execute(text("""
                    UPDATE attachment_inspections a SET state='queued',retry_at=NULL,updated_at=clock_timestamp()
                    FROM scan_hosts h WHERE a.id=:id AND a.host=h.host AND h.block_code IS NULL
                      AND a.state='failed' AND a.digest IS NULL AND a.retry_at<=clock_timestamp()
                """), {"id": attachment_id}).rowcount
            if not updated:
                raise HTTPException(409, "There is no eligible unfinished stage for this file. Check the recorded outcome.")
            return {"state": "queued"}

        note = review.note.strip()
        if not note:
            raise HTTPException(422, "Add a note describing the official evidence you checked.")
        if row["state"] not in {"manual", "failed", "blocked"}:
            raise HTTPException(409, "This attachment is not waiting for review.")
        if action != "keep_unresolved" and (not row["digest"] or read_protected_original(row["digest"]) is None):
            raise HTTPException(409, "Review requires a readable, checksum-matched protected original.")
        params = {"id": attachment_id, "digest": row["digest"], "action": action,
                  "note": note, "parent": None, "duplicate": None}
        if action == "confirm_match":
            findings = conn.scalar(text("SELECT findings FROM document_files WHERE digest=:digest"), params)
            valid = {parent["id"] for parent in matching_parents(conn, row, findings, selected=review.parent_document_id)}
            parent = conn.execute(text("""
                SELECT d.id,d.tender_id FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
                WHERE p.attachment_id=:id AND d.id=:parent
            """), {"id": attachment_id, "parent": review.parent_document_id}).first()
            if not parent or parent.tender_id not in valid:
                raise HTTPException(409, "Choose an exact, non-conflicting official parent notice for this file.")
            params["parent"] = parent.id
            conn.execute(text("""
                UPDATE attachment_inspections SET recovery_method=NULL
                WHERE id=:id AND recovery_method=:version
            """), {"id": attachment_id, "version": MANUAL_REPLAY_VERSION})
        elif action == "mark_duplicate":
            params["duplicate"] = conn.scalar(text("""
                SELECT other.id FROM attachment_inspections other JOIN attachment_parents op ON op.attachment_id=other.id
                JOIN tender_documents od ON od.id=op.parent_document_id
                WHERE other.digest=:digest AND other.id<>:id AND other.state='processed'
                  AND other.outcome NOT IN ('previously_processed_duplicate','confirmed_unrelated')
                  AND EXISTS(SELECT FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
                    WHERE p.attachment_id=:id AND d.tender_id=od.tender_id)
                ORDER BY other.id LIMIT 1
            """), params)
            if not params["duplicate"]:
                raise HTTPException(409, "No processed copy matches this checksum and parent tender.")
        state = row["state"]
        if action in {"mark_irrelevant", "mark_duplicate"}:
            conn.execute(text("""
                UPDATE attachment_inspections SET state='processed',relevant=false,duplicate=:duplicate,
                    outcome=:outcome,verification_state='not_applicable',retry_at=NULL,updated_at=clock_timestamp()
                WHERE id=:id
            """), {"id": attachment_id, "duplicate": action == "mark_duplicate",
                    "outcome": "previously_processed_duplicate" if action == "mark_duplicate" else "confirmed_unrelated"})
            state = "processed"
        conn.execute(text("""
            INSERT INTO attachment_review_decisions(attachment_id,action,note,digest,parent_document_id,duplicate_attachment_id)
            VALUES (:id,:action,:note,:digest,:parent,:duplicate)
        """), params)
        return {"state": state}


@router.get("/{attachment_id}/original")
def attachment_original(attachment_id: str):
    with attachment_db(snapshot=True) as conn:
        row = conn.execute(text("""
            SELECT digest,url,kind FROM attachment_inspections WHERE id::text=:id AND digest IS NOT NULL
        """), {"id": attachment_id}).mappings().one_or_none()
    blob = read_protected_original(row["digest"]) if row else None
    if blob is None:
        raise HTTPException(404, "The protected original is unavailable or failed its checksum.")
    file_name = PurePosixPath(urlsplit(row["url"]).path).name
    if not file_name.lower().endswith("." + row["kind"]):
        file_name = "official-attachment." + row["kind"]
    return Response(blob, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(file_name, safe=""),
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    })


def local_manual_candidate(conn):
    recover_interrupted(conn, local_manual_only=True)
    return conn.execute(text(f"""
        SELECT a.* FROM attachment_inspections a {MANUAL_REPLAY_JOINS}
        WHERE a.state='queued' AND a.recovery_method=:version AND {ATTRIBUTABLE_MANUAL_REVIEW}
        ORDER BY a.priority DESC,a.id FOR UPDATE OF a SKIP LOCKED LIMIT 1
    """), {"version": MANUAL_REPLAY_VERSION}).mappings().one_or_none()


def claim_attachment(*, local_ocr_only=False, local_manual_only=False):
    with database_engine().begin() as conn:
        row = local_manual_candidate(conn) if local_manual_only else next_attachment_candidate(conn, local_ocr_only)
        if row is None:
            return None
        claim = dict(row)
        lease = conn.execute(text("""
            UPDATE attachment_inspections SET state='running',lease_token=gen_random_uuid(),
                lease_until=clock_timestamp()+:lease,attempts=attempts+1,updated_at=clock_timestamp()
            WHERE id=:id RETURNING lease_token,attempts
        """), {"lease": LEASE, "id": row["id"]}).mappings().one()
        claim.update(lease)
        if row["digest"] is None:
            conn.execute(text("""
                UPDATE scan_hosts SET lease_token=:lease_token,lease_until=clock_timestamp()+:lease WHERE host=:host
            """), {**claim, "lease": LEASE})
        return claim


def next_attachment_candidate(conn, local_ocr_only):
    recover_interrupted(conn, local_ocr_only=local_ocr_only)
    if not local_ocr_only:
        conn.execute(text(f"""
            WITH held AS (
                SELECT a.id,coalesce(h.block_code,{ATTACHMENT_HOLD}) AS code
                FROM attachment_inspections a JOIN scan_hosts h USING(host)
                WHERE a.state='queued' AND a.digest IS NULL
            )
            UPDATE attachment_inspections a SET state='blocked',outcome=CASE WHEN held.code='CAPTCHA_REQUIRED'
                THEN 'requires_captcha_assistance' ELSE 'access_prohibited' END,last_error=held.code,
                detail='A restriction applies to this official request.',updated_at=clock_timestamp()
            FROM held WHERE a.id=held.id AND a.state='queued' AND a.digest IS NULL AND held.code IS NOT NULL
        """))
    can_fetch = not local_ocr_only and host_slot_available(conn)
    locked_rows = "a" if local_ocr_only else "a,h"
    return conn.execute(text(f"""
        SELECT a.* FROM attachment_inspections a JOIN scan_hosts h USING(host)
        WHERE a.state='queued'
          AND (NOT :ocr_only OR (a.digest IS NOT NULL AND a.recovery_method=:bilingual
                                AND a.kind='pdf' AND a.extraction_state='ocr_required')) AND (
            a.digest IS NOT NULL OR (:can_fetch AND a.access_requirement='public_robots_required' AND h.block_code IS NULL
                AND {ATTACHMENT_HOLD} IS NULL
                AND (h.lease_until IS NULL OR h.lease_until<=clock_timestamp())
                AND (h.next_allowed IS NULL OR h.next_allowed<=clock_timestamp())))
        ORDER BY a.priority DESC,a.url FOR UPDATE OF {locked_rows} SKIP LOCKED LIMIT 1
    """), {"can_fetch": can_fetch, "ocr_only": local_ocr_only,
            "bilingual": BILINGUAL_OCR_RECOVERY_VERSION}).mappings().one_or_none()


def locked_claim(conn, claim):
    return conn.scalar(text("""
        SELECT 1 FROM attachment_inspections WHERE id=:id AND state='running' AND
            lease_token=:lease_token AND lease_until>clock_timestamp() FOR UPDATE
    """), claim)


def release_host(conn, claim, error=None):
    if claim["digest"] is not None:
        return
    scoped = error and is_route_hold(error.error_code, error.http_status) and not getattr(error, "host_restriction", False)
    if scoped:
        record_resource_hold(conn, host=claim["host"], source_key="attachment", page_key="attachment",
                             url=claim["url"], token=claim["lease_token"], code=error.error_code,
                             retry_after=error.retry_after_seconds)
    block = error.error_code if error and not scoped and error.error_code in ACCESS_CODES else None
    delay = timedelta(seconds=max(2 if scoped else 15, error.retry_after_seconds or 0) if error else 2)
    conn.execute(text("""
        UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,
            next_allowed=greatest(next_allowed,clock_timestamp()+:delay),
            block_code=coalesce(block_code,:block)
        WHERE host=:host AND lease_token=:lease_token AND lease_until>clock_timestamp()
    """), {**claim, "delay": delay, "block": block})


def retrieve_attachment(url):
    route = attachment_route(url) if audited_url(url) == url else None
    if not route or route.access != "public_robots_required":
        raise FetchError("UNSUPPORTED_ROUTE", "The official document needs manual access review.")
    if not document_space_available(MAX_DOCUMENT_BYTES):
        raise FetchError("LOW_DISK_SPACE", "Local disk space is below the protected-document threshold.")
    check_robots(url, f"https://{urlsplit(url).netloc}/robots.txt")
    allowed = {"pdf": {"application/pdf"},
               "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
               "csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"}}[route.kind]
    body = public_get(url, content_type=allowed | {"application/octet-stream"}, limit=MAX_DOCUMENT_BYTES)
    if body.lstrip().startswith(b"<"):
        if has_captcha(body[:2_000_000].decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.")
        raise FetchError("UNEXPECTED_RESPONSE", "The official link returned web markup instead of a document.")
    signatures = {"pdf": b"%PDF-", "docx": b"PK\x03\x04"}
    if (not body or (route.kind in signatures and not body.startswith(signatures[route.kind]))
            or (route.kind == "csv" and b"\x00" in body)):
        raise FetchError("UNEXPECTED_RESPONSE", "The document header did not match its reviewed type.")
    return body


def measurement(conn, claim, stage, start, success, byte_length=None):
    conn.execute(text("""
        INSERT INTO attachment_measurements(attachment_id,stage,success,duration_ms,byte_length,attempt)
        VALUES(:id,:stage,:success,:duration,:bytes,:attempts)
    """), {**claim, "stage": stage, "success": success, "duration": round((monotonic() - start) * 1000),
           "bytes": byte_length})
    conn.execute(text("DELETE FROM attachment_measurements WHERE measured_at<clock_timestamp()-interval '45 days'"))


def fail_attachment(conn, claim, error, *, retrieval=False):
    code = error.error_code
    if claim.get("recovery_method") in {MANUAL_REPLAY_VERSION, BILINGUAL_OCR_RECOVERY_VERSION}:
        # Keep the last extraction state and the local version marker when a
        # corrupt or unreadable original still needs manual review.
        conn.execute(text("""
            UPDATE attachment_inspections SET state='manual',outcome='requires_manual_review',
                verification_state='unresolved',last_error=:code,detail=:detail,
                lease_token=NULL,lease_until=NULL,updated_at=clock_timestamp()
            WHERE id=:id
        """), {**claim, "code": code, "detail": str(error)})
        return
    if code in ACCESS_CODES:
        state = "blocked"
        outcome = "requires_captcha_assistance" if code == "CAPTCHA_REQUIRED" else "access_prohibited"
    elif code in {"UNSUPPORTED_ROUTE", "REDIRECT_DISALLOWED", "ROBOTS_UNVERIFIED", "TLS_VERIFICATION_FAILED"}:
        state, outcome = "manual", "requires_manual_review"
    else:
        state, outcome = "failed", "temporarily_unavailable" if retrieval else "parsing_failed"
    retryable = retrieval and state == "failed" and claim["attempts"] < RETRY_LIMIT and (
        code in {"TIMEOUT", "NETWORK_ERROR", "RATE_LIMITED", "LOW_DISK_SPACE"}
        or code == "HTTP_ERROR" and (error.http_status in {404, 408} or (error.http_status or 0) >= 500)
    )
    retry_delay = timedelta(seconds=max(60, error.retry_after_seconds or 0)) if retryable else None
    conn.execute(text("""
        UPDATE attachment_inspections SET state=:state,outcome=:outcome,
            last_error=:code,detail=:detail,http_status=:http_status,
            retrieval_state=CASE WHEN :retrieval THEN 'failed' ELSE retrieval_state END,
            extraction_state=CASE WHEN :retrieval THEN extraction_state ELSE 'failed' END,
            verification_state='unresolved',retry_at=clock_timestamp()+:delay,
            lease_token=NULL,lease_until=NULL,updated_at=clock_timestamp() WHERE id=:id
    """), {**claim, "state": state, "outcome": outcome, "code": code, "detail": str(error),
           "retrieval": retrieval, "delay": retry_delay, "http_status": error.http_status})


def checkpoint_download(claim, body, started):
    digest = sha256(body).hexdigest()
    with database_engine().begin() as conn:
        if not locked_claim(conn, claim):
            release_host(conn, claim)
            return None
        # Use the same transaction lock as the manual importer before storing or reusing bytes.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:digest,0))"), {"digest": digest})
        existing = conn.scalar(text("SELECT kind FROM document_files WHERE digest=:digest"), {"digest": digest})
        if existing is not None and existing != claim["kind"]:
            raise FetchError("FILE_TYPE_CONFLICT", "Identical bytes were already stored with a different file type.")
        keep_original(document_path(digest), body)
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES(:digest,:kind,:size,'{"items":[],"fields":{},"notes":["Extraction pending."]}'::jsonb)
            ON CONFLICT DO NOTHING
        """), {**claim, "digest": digest, "size": len(body)})
        conn.execute(text("""
            UPDATE attachment_inspections SET digest=:digest,retrieval_state='downloaded',duplicate=:duplicate,
                updated_at=clock_timestamp() WHERE id=:id
        """), {**claim, "digest": digest, "duplicate": existing is not None})
        release_host(conn, claim)
        measurement(conn, claim, "retrieve", started, True, len(body))
        return digest


def extract_linked_document(body, claim, *, checkpoints=None, save_checkpoint=None):
    if claim.get("kind") == "docx":
        return docx_findings(body)
    if claim["role"] != "boq_line_items":
        return extract_document(
            body,
            claim["kind"],
            allow_ocr=document_space_available(),
            checkpoints=checkpoints,
            save_checkpoint=save_checkpoint,
        )
    return extract_boq_csv(
        body, checkpoints=checkpoints, save_checkpoint=save_checkpoint, item_suggestion=item_suggestion,
    )


def attachment_references(claim, findings):
    """An OCR hint can signal a mismatch. It cannot establish an amendment."""
    reviewed = reviewed_buyer_file(claim["url"]) if claim["host"] == FULFILMENT else None
    references = {reviewed[0]} if reviewed else set()
    for section in (findings, findings.get("ocr_review") or {}):
        amendment = section.get("amendment") or {}
        if (amendment.get("conflicting_reference") or
                any(note.startswith("Conflicting values for bid_reference") for note in section.get("notes", []))):
            return None
        for ref in (section.get("fields", {}).get("bid_reference", {}).get("value"), amendment.get("reference"),
                    *(entry.get("value") for entry in section.get("recognized_references", []))):
            if ref:
                references.add(ref.strip().upper())
    return references if len(references) <= 1 else None


def matching_parents(conn, claim, findings, *, selected=None):
    references = attachment_references(claim, findings)
    if references is None:
        return []
    parents = conn.execute(text(f"""
        SELECT t.id,coalesce(t.verified_reference,t.official_id) AS reference,
            array_agg(DISTINCT d.digest) AS digests,
            bool_or(d.digest=:reviewed_parent_digest) AS reviewed_hll_parent
        FROM attachment_parents p
        JOIN tender_documents d ON d.id=p.parent_document_id
        JOIN document_files f ON f.digest=d.digest
        JOIN tenders t ON t.id=d.tender_id
        WHERE p.attachment_id=:id AND {OFFICIAL_PARENT_EVIDENCE}
          AND (CAST(:selected AS uuid) IS NULL OR d.id=:selected)
        GROUP BY t.id
        ORDER BY t.id,reference
    """), {**claim, "selected": selected,
           "reviewed_parent_digest": HLL_HP_ORIGINAL if claim["url"] == HLL_HP_ATC_URL else None}).mappings().all()
    matches = [p for p in parents if not references or p["reference"].upper() in references]
    if len(matches) != 1:
        return []
    if selected or claim.get("recovery_method") in LOCAL_PDF_REPLAY_METHODS:
        if not any(read_protected_original(digest) is not None for digest in matches[0]["digests"]):
            return []
    return matches


def supporting_evidence(claim, findings):
    """Retain cited supporting material separately from qualifying purchases."""
    if (claim["role"] not in {"buyer_terms", "product_specification", "boq_document"}
            or findings.get("document_role") == "corrigendum" or findings.get("amendment")):
        return False
    route = attachment_route(claim["url"]) if audited_url(claim["url"]) == claim["url"] else None
    if (not route or route.access != "public_robots_required" or
            (route.role, route.kind) != (claim["role"], claim["kind"])):
        return False
    clauses = {entry["kind"] for entry in findings.get("supporting_clauses", [])
               if entry.get("location") and entry.get("excerpt")}
    if claim["role"] == "buyer_terms":
        return bool(clauses or findings.get("purchase_rows") or findings.get("site_allocations") or
                    any(d.get("geography", {}).get("status") in {"verified", "outside"}
                        for d in findings.get("destinations", [])))
    return "technical_specification" in clauses or bool(findings.get("purchase_rows"))


def associate_findings(conn, claim, digest, findings, parents, amendment_reference):
    name = PurePosixPath(urlsplit(claim["url"]).path).name[:180]
    has_purchase_lines = claim["role"] in {"boq_document", "boq_line_items"}
    actionable = has_purchase_lines and bool(findings["items"])
    refreshed_boq = actionable and claim.get("recovery_method") in {
        *LOCAL_PDF_REPLAY_METHODS, BOQ_RECOVERY_VERSION, SHEET_RECOVERY_VERSION,
    }
    verified = False
    updated = False
    for parent in parents:
        is_amendment = amendment_reference == parent["reference"].upper()
        params = {**claim, "tender": parent["id"], "digest": digest, "name": name, "is_amendment": is_amendment}
        # Use the tender lock taken by imports and the verification worker.
        locked = conn.scalar(text("""
            SELECT id FROM tenders WHERE id=:tender AND review_state<>'excluded'
              AND upper(coalesce(verified_reference,official_id))=upper(:reference) FOR UPDATE
        """), {**params, "reference": parent["reference"]})
        if locked is None:
            continue
        already_linked = conn.scalar(text("""
            SELECT EXISTS(SELECT FROM tender_documents WHERE tender_id=:tender AND digest=:digest)
        """), params)
        doc_id = conn.scalar(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance,manual_amendment_at)
            VALUES(:tender,:digest,:name,:url,'official_retrieval',CASE WHEN :is_amendment THEN clock_timestamp() END)
            ON CONFLICT(tender_id,digest,source_url) DO UPDATE SET manual_amendment_at=EXCLUDED.manual_amendment_at
            WHERE EXCLUDED.manual_amendment_at IS NOT NULL AND tender_documents.manual_amendment_at IS NULL
            RETURNING id
        """), params)
        updated = updated or bool(doc_id and actionable and not already_linked)
        if not doc_id and not refreshed_boq:
            continue
        for index, item in enumerate(findings["items"] if actionable and (not already_linked or refreshed_boq) else []):
            quantity = item.get("quantity")
            result = conn.execute(text("""
                INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url,quantity,quantity_unit)
                SELECT :tender,:key,:description,:category,'review',:evidence,:url,:quantity,:unit
                WHERE NOT EXISTS (
                    SELECT FROM tender_items WHERE tender_id=:tender AND lower(btrim(description))=lower(btrim(:description))
                ) AND NOT EXISTS (SELECT FROM manual_review_decisions WHERE tender_id=:tender)
                ON CONFLICT (tender_id,item_key) DO NOTHING
            """), {**params, "key": f"doc:{digest}:{index}", "description": item["description"],
                   "category": item["category"], "evidence": f"{name} · {item['location']}",
                   "unit": item.get("unit"),
                   "quantity": quantity if type(quantity) is int and 0 < quantity <= 2**31 - 1 else None})
            updated = updated or result.rowcount > 0
        fields = findings.get("fields", {})
        # Only an explicitly matched notice with usable new structured evidence can enter legal verification.
        reference = fields.get("bid_reference", {}).get("value", "").upper()
        if is_amendment and reference in {"", amendment_reference}:
            result = conn.execute(text("""
                WITH added AS (
                INSERT INTO verification_jobs(tender_id,action,initialized,reason)
                SELECT :tender,'reprocess_saved',true,'A linked original supplies new tender-matched evidence.'
                WHERE NOT EXISTS (
                    SELECT FROM verification_jobs WHERE tender_id=:tender AND state IN ('queued','running')
                )
                ON CONFLICT DO NOTHING RETURNING id
                )
                INSERT INTO verification_steps(job_id,kind,url,digest)
                SELECT id,'related',:url,:digest FROM added
            """), params)
            verified = verified or result.rowcount > 0
    return updated, verified


def link_reviewed_bathinda_support(conn, claim, digest):
    expected = (BATHINDA_DELIVERY | BATHINDA_MONITORING).get(claim["url"])
    if not expected or digest != expected:
        return False, False
    originals = conn.execute(text("""
        SELECT d.tender_id,d.source_url
        FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
        JOIN tenders t ON t.id=d.tender_id
        WHERE p.attachment_id=:id AND d.digest=:original AND d.source_url=:origin
          AND d.provenance='official_retrieval' AND t.review_state<>'excluded'
          AND upper(coalesce(t.verified_reference,t.official_id))=:reference
        LIMIT 2 FOR NO KEY UPDATE OF t
    """), {"id": claim["id"], "original": BATHINDA_ORIGINAL,
           "origin": BATHINDA_ORIGINAL_URL, "reference": BATHINDA_REFERENCE}).mappings().all()
    if len(originals) != 1:
        return False, False
    original = originals[0]
    known = conn.scalar(text("""
        SELECT EXISTS(SELECT FROM tender_documents
        WHERE tender_id=:id AND source_url=:url AND digest=:digest AND provenance='official_retrieval')
    """), {"id": original["tender_id"], "url": claim["url"], "digest": digest})
    if known:
        return False, False
    associate_findings(conn, claim, digest, {"items": []},
                       [{"id": original["tender_id"], "reference": BATHINDA_REFERENCE}], None)
    job = conn.scalar(text("""
        INSERT INTO verification_jobs(tender_id,action,initialized,reason)
        VALUES(:tender,'reprocess_saved',true,'Waiting to apply official HLL Bathinda supporting evidence.')
        ON CONFLICT DO NOTHING RETURNING id
    """), {"tender": original["tender_id"]})
    if job:
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,digest) VALUES(:job,'document',:origin,:original)
        """), {"job": job, "origin": original["source_url"], "original": BATHINDA_ORIGINAL})
    return True, bool(job)


def finish_extraction(claim, digest, findings, length, started, *, cached=False, error=None, recovery=None):
    stage = "extract_pdf" if claim["kind"] == "pdf" else "extract_spreadsheet"
    with database_engine().begin() as conn:
        if not locked_claim(conn, claim):
            return
        if not cached:
            measurement(conn, claim, stage, started, error is None, length)
        persistence_started = monotonic()
        if error:
            fail_attachment(conn, claim, error)
            return
        replay = claim.get("recovery_method") in LOCAL_PDF_REPLAY_METHODS
        decision = conn.execute(text("""
            SELECT action,digest,parent_document_id FROM attachment_review_decisions
            WHERE attachment_id=:id ORDER BY id DESC LIMIT 1
        """), claim).mappings().first()
        confirmed = bool(decision and decision["action"] == "confirm_match" and
                         decision["digest"] == digest and decision["parent_document_id"])
        findings = without_package_binding(findings)
        notes = [*findings.get("notes", []), *findings.get("ocr_review", {}).get("notes", [])]
        needs_ocr = any("very little extractable text" in note or note.startswith(
            ("OCR failed", "OCR was paused", "Page recovery found unread content")) for note in notes)
        if recovery is not None:
            needs_ocr = recovery["needs_ocr"]
        requires_review = (
            not findings.get("sheet_coverage", {}).get("complete", True)
            or findings.get("review_required")
            or any(note.startswith(("Conflicting values", "No readable notice", "Table geometry could not",
                                    "The published revised submission deadline could not"))
                   or "was capped" in note or "were capped" in note or "may be unread" in note for note in notes)
            or any("conflicting" in d.get("geography", {}).get("reason", "").lower()
                   for d in findings.get("destinations", []))
        )
        parents = [] if decision and not confirmed else matching_parents(
            conn, claim, findings, selected=decision["parent_document_id"] if confirmed else None)
        if parents:
            parent = parents[0]
            if not conn.scalar(text(f"""
                SELECT t.id FROM tenders t WHERE t.id=:tender AND t.review_state<>'excluded'
                  AND upper(coalesce(t.verified_reference,t.official_id))=upper(:reference)
                  AND {JAMMU_RECORD_ENABLED} FOR NO KEY UPDATE
            """), {"tender": parent["id"], "reference": parent["reference"]}):
                parents = []
        official_bytes = bool(parents and (claim["retrieval_state"] == "downloaded" or conn.scalar(text("""
            SELECT EXISTS(SELECT FROM tender_documents WHERE tender_id=:tender AND digest=:digest
                AND source_url=:url AND provenance='official_retrieval')
        """), {"tender": parents[0]["id"], "digest": digest, "url": claim["url"]})))
        if not official_bytes:
            parents = []
        manual_replay = claim.get("recovery_method") == MANUAL_REPLAY_VERSION
        if official_bytes or not manual_replay:
            conn.execute(text("""
                UPDATE document_files SET findings=CAST(:findings AS jsonb) WHERE digest=:digest
                  AND NOT (findings ? 'matched_purchase_specifications' OR findings ? 'reviewed_original_base'
                           OR findings ? 'buyer_finalization')
                  AND (:recovered OR (:boq AND findings->>'layout' IS DISTINCT FROM 'gem_boq_line_items')
                       OR findings->>'parser_version' IS DISTINCT FROM :parser
                       OR findings #>> '{sheet_coverage,resumable}'='true'
                       OR EXISTS(SELECT FROM jsonb_array_elements_text(findings->'notes') AS note(value)
                                 WHERE note.value LIKE 'OCR was paused%'))
            """), {"digest": digest, "parser": PARSER_VERSION, "findings": json.dumps(findings),
                   "recovered": bool(claim.get("recovery_method")), "boq": claim["role"] == "boq_line_items"})
        exact_amendment = legal_attachment_reference(conn, findings)
        amendment = bool(claim["role"] == "corrigendum" or findings.get("document_role") == "corrigendum"
                         or findings.get("amendment") or exact_amendment)
        # An exact notice can create an individual legal review hold. A retained
        # file does not settle the notice, its chronology or a purchaser's status.
        requires_review = requires_review or amendment
        purchase = claim["role"] in {"boq_document", "boq_line_items"} and bool(findings.get("items"))
        support = bool(replay and (confirmed or supporting_evidence(claim, findings)))
        relevant = bool(purchase or exact_amendment or (support and findings.get("destinations")))
        state, outcome, verification = "processed", "successfully_processed", "no_affirmative_change"
        detail = "Structured findings are available on the protected original."
        updated, queued = False, False
        bound, requeued = link_reviewed_bathinda_support(conn, claim, digest) if (
            official_bytes and not requires_review and not needs_ocr) else (False, False)
        if parents and not bound and (exact_amendment or not (needs_ocr or requires_review)):
            reliable = {**findings, "items": []} if needs_ocr or requires_review else findings
            updated, queued = associate_findings(conn, claim, digest, reliable, parents, exact_amendment)
        elif claim["url"] == HLL_HP_ATC_URL and digest == HLL_HP_ATC:
            # The exact ATC is a supporting original. This link does not clear general extraction review.
            associate_findings(conn, claim, digest, {"items": []},
                               [parent for parent in parents if parent["reviewed_hll_parent"]], None)
        queued = queued or requeued
        if bound:
            outcome, verification = "tender_updated", "evidence_linked"
            detail = "A checksum-matched HLL Bathinda supporting document was linked to the official bid."
        elif updated:
            outcome, verification = "tender_updated", "evidence_linked"
            detail = "Matched purchase-line evidence was linked to the existing tender for review."
        elif not parents or needs_ocr or requires_review or not (purchase or support):
            state, outcome, verification = "manual", "requires_manual_review", "unresolved"
            if not parents:
                detail = "The saved bytes or named tender need a matching official parent before verification."
            elif needs_ocr:
                detail = "At least one page remains unread after bounded text and OCR processing."
            elif amendment:
                detail = "Review this exact notice and its effective dates against the original and later amendments."
            elif requires_review:
                detail = "Extraction reported incomplete or conflicting information."
            else:
                detail = "The extraction did not establish a qualifying purchase line. Review the document in context."
        elif support:
            outcome, verification = "evidence_recovered", "evidence_linked"
            detail = "Matched supporting material retained with its official parent. Equipment and legal checks remain separate."
        elif claim["duplicate"]:
            outcome = "previously_processed_duplicate"
        if queued:
            verification = "verification_queued"
        conn.execute(text("""
            UPDATE attachment_inspections SET state=:state,outcome=:outcome,detail=:detail,last_error=NULL,http_status=NULL,
                relevant=:relevant,extraction_state=:extraction,verification_state=:verification,
                recovery_method=CASE WHEN :paused THEN NULL ELSE recovery_method END,
                lease_token=NULL,lease_until=NULL,updated_at=clock_timestamp()
            WHERE id=:id
        """), {**claim, "state": state, "outcome": outcome, "detail": detail, "relevant": relevant,
               "extraction": "ocr_required" if needs_ocr else "extracted", "verification": verification,
               "paused": bool(not manual_replay and recovery and recovery.get("resumable"))})
        measurement(conn, claim, "persist", persistence_started, True, length)


def recover_protected_pdf(claim, body, findings, *, allow_ocr=True):
    checkpoints, previous_checkpoints = {}, {}
    bilingual = (claim.get("recovery_method") == BILINGUAL_OCR_RECOVERY_VERSION or
                 (not allow_ocr and findings.get("ocr_recovery_version") == BILINGUAL_OCR_RECOVERY_VERSION))
    current = BILINGUAL_OCR_RECOVERY_VERSION if bilingual else OCR_RECOVERY_VERSION
    with database_engine().connect() as conn:
        for version, page_number, checkpoint in conn.execute(text("""
            SELECT parser_version,page_number,checkpoint FROM attachment_page_checkpoints
            WHERE digest=:digest AND parser_version=ANY(:versions)
            ORDER BY (checkpoint->>'status' IN ('blank','native_text','ocr')) ASC NULLS FIRST,
                     array_position(CAST(:versions AS text[]),parser_version)
        """), {"digest": claim["digest"], "versions": list(OCR_CHECKPOINT_VERSIONS)}):
            saved = checkpoints if version == current else previous_checkpoints
            saved[page_number] = checkpoint

    def save_page(page):
        with database_engine().begin() as conn:
            if not locked_claim(conn, claim):
                raise ValueError("The attachment lease expired during page recovery.")
            conn.execute(text("""
                INSERT INTO attachment_page_checkpoints(digest,parser_version,page_number,checkpoint)
                VALUES(:digest,:version,:page,CAST(:values AS jsonb))
                ON CONFLICT(digest,parser_version,page_number)
                DO UPDATE SET checkpoint=excluded.checkpoint,measured_at=clock_timestamp()
                WHERE attachment_page_checkpoints.checkpoint->>'reason'='ocr_language_data_unavailable'
            """), {"digest": claim["digest"], "version": current,
                    "page": page["page_number"], "values": json.dumps(page)})

    return recover_attachment_pdf(body, previous_findings=findings, checkpoints=checkpoints,
                                  previous_checkpoints=previous_checkpoints,
                                  save_checkpoint=save_page, allow_ocr=allow_ocr and document_space_available(),
                                  require_bilingual=bilingual)


def recover_protected_spreadsheet(claim, digest, body):
    checkpoints = {}
    with database_engine().connect() as conn:
        for sheet_index, checkpoint in conn.execute(text("""
            SELECT page_number,checkpoint FROM attachment_page_checkpoints
            WHERE digest=:digest AND parser_version=:version
        """), {"digest": digest, "version": SHEET_RECOVERY_VERSION}):
            checkpoints[sheet_index] = checkpoint

    def save_sheet(checkpoint):
        with database_engine().begin() as conn:
            if not locked_claim(conn, claim):
                raise ValueError("The attachment lease expired during spreadsheet recovery.")
            conn.execute(text("""
                INSERT INTO attachment_page_checkpoints(digest,parser_version,page_number,checkpoint)
                VALUES(:digest,:version,:sheet,CAST(:values AS jsonb))
                ON CONFLICT(digest,parser_version,page_number)
                DO UPDATE SET checkpoint=EXCLUDED.checkpoint,measured_at=clock_timestamp()
            """), {"digest": digest, "version": SHEET_RECOVERY_VERSION,
                    "sheet": checkpoint["sheet_index"], "values": json.dumps(checkpoint)})

    return extract_linked_document(body, claim, checkpoints=checkpoints, save_checkpoint=save_sheet)


def process_one_attachment(*, local_ocr_only=False, local_manual_only=False):
    if local_manual_only:
        claim = claim_attachment(local_manual_only=True)
    elif local_ocr_only:
        claim = claim_attachment(local_ocr_only=True)
    else:
        claim = claim_attachment()
    if claim is None:
        return False
    digest = claim["digest"]
    started = monotonic()
    manual_replay = claim.get("recovery_method") == MANUAL_REPLAY_VERSION
    if claim.get("recovery_method") in LOCAL_PDF_REPLAY_METHODS and digest is None:
        with database_engine().begin() as conn:
            if locked_claim(conn, claim):
                fail_attachment(conn, claim, FetchError("ORIGINAL_CHECKSUM_FAILED", "The local original is missing."))
        return True
    if digest is None:
        failed = None
        try:
            body = retrieve_attachment(claim["url"])
            digest = checkpoint_download(claim, body, started)
            if digest is None:
                return True
            claim["retrieval_state"] = "downloaded"
        except FetchError as error:
            failed = error
        except (ValueError, OSError, HTTPException):
            failed = FetchError("LOCAL_STORAGE_ERROR", "The official bytes could not be saved in protected local storage.")
        if failed:
            with database_engine().begin() as conn:
                owned = locked_claim(conn, claim)
                if owned:
                    release_host(conn, claim, failed)
                    measurement(conn, claim, "retrieve", started, False)
                    fail_attachment(conn, claim, failed, retrieval=True)
            return True
    else:
        body = read_protected_original(digest)
        if body is None:
            with database_engine().begin() as conn:
                if locked_claim(conn, claim):
                    error = FetchError("ORIGINAL_CHECKSUM_FAILED", "The protected local original is missing or failed its checksum.")
                    fail_attachment(conn, claim, error)
            return True

    with database_engine().connect() as conn:
        saved = conn.execute(text("""
            SELECT f.findings,a.duplicate FROM document_files f JOIN attachment_inspections a ON a.digest=f.digest
            WHERE a.id=:id
        """), claim).mappings().one()
    claim["duplicate"] = saved["duplicate"]
    findings = saved["findings"]
    cached = findings.get("parser_version") == PARSER_VERSION and not any(
        "failed" in note.lower() or note.startswith("OCR was paused") for note in findings.get("notes", [])
    )
    if claim["role"] == "boq_line_items":
        cached = cached and findings.get("layout") == "gem_boq_line_items"
    if claim["kind"] in SPREADSHEET_KINDS and findings.get("sheet_coverage", {}).get("resumable"):
        cached = False
    if claim.get("recovery_method") in {
        *LOCAL_PDF_REPLAY_METHODS, BOQ_RECOVERY_VERSION, ACCESS_RECOVERY_VERSION,
        WORD_RECOVERY_VERSION, SHEET_RECOVERY_VERSION,
    }:
        cached = False
    started = monotonic()
    error = None
    recovery = None
    if not cached:
        try:
            if claim["kind"] == "pdf" and claim.get("recovery_method") in LOCAL_PDF_REPLAY_METHODS:
                with measure_job("attachment", claim["id"], claim["host"], claim["attempts"]):
                    # Use the current parser for native layout and keep recovered
                    # raster text as separate page-cited review evidence.
                    native = extract_document(body, "pdf", allow_ocr=False)
                    if manual_replay or claim.get("recovery_method") == BILINGUAL_OCR_RECOVERY_VERSION:
                        for key in ("ocr_review", "prior_ocr_review", "ocr_recovery_version"):
                            if key in findings:
                                native[key] = findings[key]
                    if (not manual_replay or findings.get("ocr_recovery_version") or any(
                            "very little extractable text" in note or note.startswith("OCR was paused")
                            for note in native.get("notes", []))):
                        recovery = recover_protected_pdf(claim, body, native, allow_ocr=not manual_replay)
                    findings = recovery["findings"] if recovery else native
                if recovery and not recovery["complete"] and recovery["pages_ocr_attempted"] > 0:
                    with database_engine().begin() as conn:
                        if locked_claim(conn, claim):
                            conn.execute(text("""UPDATE attachment_inspections SET state='queued',lease_token=NULL,
                                lease_until=NULL,detail='Completed pages saved. Remaining pages are queued.',updated_at=clock_timestamp()
                                WHERE id=:id"""), claim)
                    return True
            elif claim["kind"] in SPREADSHEET_KINDS:
                findings = recover_protected_spreadsheet(claim, digest, body)
                coverage = findings.get("sheet_coverage") or {}
                if coverage.get("resumable") and coverage.get("made_progress"):
                    with database_engine().begin() as conn:
                        if locked_claim(conn, claim):
                            if not manual_replay:
                                conn.execute(text("""
                                    UPDATE document_files SET findings=CAST(:findings AS jsonb)
                                    WHERE digest=:digest AND NOT (findings ? 'matched_purchase_specifications')
                                """), {"digest": digest, "findings": json.dumps(without_package_binding(findings))})
                            conn.execute(text("""
                                UPDATE attachment_inspections SET state='queued',lease_token=NULL,lease_until=NULL,
                                    recovery_method=:method,
                                    detail='Completed spreadsheet sections saved. Remaining sections are queued.',
                                    updated_at=clock_timestamp()
                                WHERE id=:id
                            """), {**claim, "method": MANUAL_REPLAY_VERSION if manual_replay else SHEET_RECOVERY_VERSION})
                    return True
            else:
                findings = extract_linked_document(body, claim)
        except Exception as exc:
            log.info("Linked file extraction failed (%s).", type(exc).__name__)
            error = FetchError("DOCUMENT_PARSE_ERROR", "Extraction failed. The protected original is available for manual inspection.")
    finish_extraction(claim, digest, findings, len(body), started, cached=cached, error=error, recovery=recovery)
    return True
