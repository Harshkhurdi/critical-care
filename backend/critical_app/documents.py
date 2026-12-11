"""Local imports and explicitly recorded manual decisions."""

from datetime import datetime
import fcntl
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from shutil import disk_usage
import stat
from tempfile import NamedTemporaryFile
from typing import Annotated, Literal
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine
from critical_app.document_extract import DOCUMENT_TYPES, MAX_DOCUMENT_BYTES, extract_document
from critical_app.loopback import API_URL
from critical_app.reviewed_purchase_packages import without_package_binding

router = APIRouter()
logger = logging.getLogger(__name__)


class DocumentRecord(BaseModel):
    id: UUID
    filename: str
    source_url: str | None
    imported_at: datetime
    provenance: str
    status: str
    findings: dict


class ReviewDecision(BaseModel):
    decision: Literal["confirm", "exclude", "review"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = ""
    item_ids: list[Annotated[str, StringConstraints(pattern=r"^[0-9]{1,19}$")]] = Field(
        default_factory=list, max_length=100,
    )


class ReviewRecord(ReviewDecision):
    created_at: datetime


DOCUMENT_SELECT = """
    SELECT d.id, d.filename, d.source_url, d.imported_at, d.provenance, f.findings,
        CASE WHEN jsonb_array_length(f.findings -> 'notes') > 0
            OR jsonb_array_length(f.findings -> 'items') = 0
            THEN 'review_required' ELSE 'extracted' END AS status
    FROM tender_documents d JOIN document_files f USING (digest)
"""


def runtime_directory():
    configured = os.environ.get("CRITICALCARE_RUNTIME_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / ".runtime"


def document_path(digest):
    return runtime_directory() / "documents" / digest[:2] / digest


def original_path_is_private(path):
    return not any(member.is_symlink() for member in (path, path.parent, path.parent.parent, runtime_directory()))


def document_space_available(bytes_needed=0):
    path = runtime_directory()
    while not path.exists() and path != path.parent:
        path = path.parent
    usage = disk_usage(path)
    return usage.free - bytes_needed >= max(15 * 1024**3, usage.total // 10)


def read_protected_original(digest):
    path = document_path(digest)
    try:
        if not original_path_is_private(path):
            return None
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return None
            blob = handle.read(MAX_DOCUMENT_BYTES + 1)
    except OSError:
        return None
    if 0 < len(blob) <= MAX_DOCUMENT_BYTES and sha256(blob).hexdigest() == digest:
        return blob
    return None


def read_documents(connection, tender_id):
    rows = connection.execute(text(
        DOCUMENT_SELECT + " WHERE d.tender_id = :id ORDER BY d.imported_at DESC, d.id LIMIT 50"
    ), {"id": tender_id}).mappings()
    return [DocumentRecord.model_validate(row) for row in rows]


def read_review_history(connection, tender_id):
    rows = connection.execute(text("""
        SELECT decision, note, created_at, CAST(item_ids AS text[]) AS item_ids FROM manual_review_decisions
        WHERE tender_id = :id ORDER BY id DESC LIMIT 50
    """), {"id": tender_id}).mappings()
    return [ReviewRecord.model_validate(row) for row in rows]


def metadata(request):
    name = unquote(request.headers.get("x-document-name", ""))
    if not name or len(name) > 180 or any(c in name for c in "/\\") or not name.isprintable():
        raise HTTPException(400, "Choose a valid document filename.")
    kind = Path(name).suffix.casefold().lstrip(".")
    if kind not in DOCUMENT_TYPES:
        raise HTTPException(415, "Choose a PDF, HTML, CSV, XLSX or XLS document.")
    url = unquote(request.headers.get("x-official-source", "")).strip()
    if url:
        try:
            parsed = urlsplit(url)
            valid = (
                0 < len(url) <= 1600 and url.isprintable()
                and parsed.scheme in {"https", "http"} and parsed.hostname
                and not parsed.username and not parsed.password and not parsed.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(400, "Enter the public document or tender URL.")
    return name, kind, url or None


def keep_original(path, blob):
    if read_protected_original(path.name) is not None:
        return
    if not original_path_is_private(path):
        raise OSError("Protected document storage contains a symbolic link.")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not document_space_available(len(blob)):
        raise HTTPException(507, "Disk space is below the document storage threshold. The upload was not saved.")
    temp = None
    try:
        staging = runtime_directory() / "downloads"
        staging.mkdir(mode=0o700, exist_ok=True)
        if staging.is_symlink() or runtime_directory().is_symlink():
            raise OSError("The document staging directory cannot be a symbolic link.")
        with NamedTemporaryFile(mode="wb", prefix=".import-", suffix=".part", dir=staging, delete=False) as handle:
            temp = Path(handle.name)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
            if not original_path_is_private(path):
                raise OSError("Protected document storage contains a symbolic link.")
            temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def store_document_in_transaction(connection, tender_id, name, kind, source_url, blob, supplied_findings=None):
    digest = sha256(blob).hexdigest()
    if not connection.scalar(text("SELECT 1 FROM tenders WHERE id = :id FOR UPDATE"), {"id": tender_id}):
        raise HTTPException(404, "Tender record not found.")
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:digest, 0))"), {"digest": digest})
    existing = connection.execute(text("""
        SELECT kind, findings FROM document_files WHERE digest = :digest
    """), {"digest": digest}).mappings().first()
    if existing and existing["kind"] != kind and {existing["kind"], kind} != {"html", "htm"}:
        raise HTTPException(409, "These bytes were already imported with a different file type.")
    cached = existing["findings"] if existing else None
    usable = isinstance(cached, dict) and {"fields", "items", "notes"} <= cached.keys() and cached["notes"] != ["Extraction pending."]
    findings = cached if usable else supplied_findings
    if findings is None:
        try:
            findings = extract_document(blob, kind, allow_ocr=document_space_available(len(blob)))
        except Exception as error:
            logger.info("Document extraction requires review (%s).", type(error).__name__)
            findings = {"items": [], "fields": {}, "notes": [
                "Extraction failed. Check the file format or use the protected original for manual review."
            ]}
    findings = without_package_binding(findings)
    keep_original(document_path(digest), blob)
    if not usable:
        connection.execute(text("""
            INSERT INTO document_files(digest, kind, bytes, findings)
            VALUES (:digest, :kind, :size, CAST(:findings AS jsonb))
            ON CONFLICT (digest) DO UPDATE SET findings=EXCLUDED.findings
        """), {"digest": digest, "kind": kind, "size": len(blob), "findings": json.dumps(findings)})
    document_id = connection.scalar(text("""
        INSERT INTO tender_documents(tender_id, digest, filename, source_url, manual_amendment_at)
        SELECT t.id, f.digest, :name, :source_url,
            CASE WHEN recognized_tender_amendment_reference(f.findings)=upper(coalesce(t.verified_reference,t.official_id))
                THEN clock_timestamp() END
        FROM tenders t JOIN document_files f ON f.digest=:digest WHERE t.id=:tender_id
        ON CONFLICT (tender_id, digest, source_url) DO UPDATE SET
            manual_amendment_at=coalesce(tender_documents.manual_amendment_at,EXCLUDED.manual_amendment_at)
        RETURNING id
    """), {"tender_id": tender_id, "digest": digest, "name": name, "source_url": source_url})
    for index, item in enumerate(findings["items"]):
        quantity = item.get("quantity")
        connection.execute(text("""
            INSERT INTO tender_items(tender_id, item_key, description, category_key, classification, evidence, evidence_url, quantity)
            VALUES (:id, :key, :description, :category, 'review', :evidence, :url, :quantity)
            ON CONFLICT (tender_id, item_key) DO NOTHING
        """), {
            "id": tender_id, "key": f"doc:{digest}:{index}",
            "description": item["description"], "category": item["category"],
            "quantity": quantity if type(quantity) is int and 0 < quantity <= 2**31-1 else None,
            "evidence": f'{name} · {item["location"]}',
            "url": f"{API_URL}/documents/{document_id}/download",
        })
    saved = connection.execute(text(DOCUMENT_SELECT + " WHERE d.id = :id"),
                               {"id": document_id}).mappings().one()
    return DocumentRecord.model_validate(saved)


def store_document(tender_id, name, kind, source_url, blob):
    try:
        with database_engine().begin() as connection:
            return store_document_in_transaction(connection, tender_id, name, kind, source_url, blob)
    except (OSError, SQLAlchemyError):
        raise HTTPException(503, "Could not save the document in local storage.") from None


async def read_document_body(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/octet-stream":
        raise HTTPException(415, "Upload the original document as application/octet-stream.")
    length = request.headers.get("content-length")
    if length is not None and (not length.isascii() or not length.isdigit() or len(length) > 9):
        raise HTTPException(400, "The document length is invalid.")
    expected = int(length) if length is not None else None
    if expected is not None and expected > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Documents must be 16 MiB or smaller.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_DOCUMENT_BYTES:
            raise HTTPException(413, "Documents must be 16 MiB or smaller.")
        body.extend(chunk)
    if not body:
        raise HTTPException(400, "The selected document is empty.")
    if expected is not None and len(body) != expected:
        raise HTTPException(400, "The original document did not arrive in full.")
    return bytes(body)


@router.post("/tenders/{tender_id}/documents", response_model=DocumentRecord)
async def import_document(tender_id: UUID, request: Request):
    name, kind, source_url = metadata(request)
    body = await read_document_body(request)
    return await run_in_threadpool(store_document, tender_id, name, kind, source_url, body)


@router.get("/documents/{document_id}/download")
def download_document(document_id: UUID):
    with database_engine().connect() as connection:
        row = connection.execute(text("SELECT digest, filename FROM tender_documents WHERE id = :id"),
                                 {"id": document_id}).mappings().first()
    if row:
        blob = read_protected_original(row["digest"])
        if blob is not None:
            return Response(blob, media_type="application/octet-stream", headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"], safe=""),
                "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            })
    raise HTTPException(404, "The protected original is unavailable or did not match its saved checksum.")


@router.post("/tenders/{tender_id}/review", response_model=ReviewRecord)
def decide_review(tender_id: UUID, decision: ReviewDecision):
    if decision.decision in {"confirm", "exclude"} and not decision.note:
        raise HTTPException(422, "Add a note to confirm or exclude a tender.")
    state = {"confirm": "confirmed", "exclude": "excluded", "review": "review"}[decision.decision]
    item_ids = sorted({int(value) for value in decision.item_ids})
    if decision.decision != "confirm" and item_ids:
        raise HTTPException(422, "Equipment selections apply only when confirming.")
    if decision.decision == "confirm" and (
        not item_ids or any(value <= 0 or value > 2**63 - 1 for value in item_ids)
    ):
        raise HTTPException(409, "Select the exact purchased item or items supported by the document.")
    with database_engine().begin() as connection:
        if not connection.scalar(text("SELECT 1 FROM tenders WHERE id = :id FOR UPDATE"), {"id": tender_id}):
            raise HTTPException(404, "Tender record not found.")
        if decision.decision == "confirm":
            found = connection.execute(text("""
                UPDATE tender_items SET classification = 'confirmed'
                WHERE tender_id = :id AND item_key LIKE 'doc:%' AND classification <> 'excluded'
                    AND id = ANY(CAST(:item_ids AS bigint[]))
            """), {"id": tender_id, "item_ids": item_ids}).rowcount
            if found != len(item_ids):
                raise HTTPException(409, "One or more selected items no longer have confirmable document evidence.")
        elif decision.decision == "review":
            connection.execute(text("""
                UPDATE tender_items SET classification = 'review'
                WHERE tender_id = :id AND item_key LIKE 'doc:%' AND classification = 'confirmed'
            """), {"id": tender_id})
        connection.execute(text("UPDATE tenders SET review_state = :state WHERE id = :id"),
                           {"state": state, "id": tender_id})
        record = connection.execute(text("""
            INSERT INTO manual_review_decisions(tender_id, decision, note, item_ids)
            VALUES (:id, :decision, :note, CAST(:item_ids AS bigint[]))
            RETURNING decision, note, created_at, CAST(item_ids AS text[]) AS item_ids
        """), {"id": tender_id, **decision.model_dump(), "item_ids": item_ids}).mappings().one()
        return ReviewRecord.model_validate(record)
