"""Create a review candidate from an operator-supplied document."""

from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.adapters.listings import GEM_ISSUER_REFERENCE
from critical_app.database import database_engine
from critical_app.document_extract import extract_document
from critical_app.documents import DocumentRecord, document_space_available, metadata, read_document_body, store_document_in_transaction
from critical_app.loopback import WEB_URL

router = APIRouter()
LOCAL_REGISTER = f"{WEB_URL}/#review-queue"


class ImportedTender(BaseModel):
    tender_id: UUID
    created: bool
    document: DocumentRecord


def save_import(name, kind, url, blob):
    digest = sha256(blob).hexdigest()
    try:
        with database_engine().begin() as connection:
            existing = connection.execute(text("SELECT findings FROM document_files WHERE digest=:digest"),
                                          {"digest": digest}).scalar()
            if existing is None:
                try:
                    existing = extract_document(blob, kind, allow_ocr=document_space_available(len(blob)))
                except (ValueError, OSError, RuntimeError):
                    existing = {"items": [], "fields": {}, "notes": ["The original requires manual document review."]}
            reference = existing.get("fields", {}).get("bid_reference", {}).get("value", "")
            is_gem = bool(isinstance(reference, str) and GEM_ISSUER_REFERENCE.fullmatch(reference))
            reference = reference.upper() if is_gem else f"listing:import:{digest[:18]}"
            namespace = f"gem:issuer-id:{reference}" if is_gem else f"manual:{digest}"
            # Use the same per-reference lock as the GeM and Bilaspur listing writers.
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,101))"),
                               {"scope": namespace})
            if is_gem:
                saved = connection.scalar(text(f"""
                    SELECT id FROM tenders t
                    WHERE {JAMMU_RECORD_ENABLED} AND (
                        verified_reference=:ref OR (identity_namespace=:scope AND upper(official_id)=:ref)
                        OR (source_key IN ('gem','gem-global','aiims-bilaspur','hll','icmr','manual-import')
                        AND upper(official_id)=:ref)
                    )
                    ORDER BY verification_at DESC NULLS LAST,first_seen,id LIMIT 1
                """), {"ref": reference, "scope": namespace})
            else:
                saved = connection.scalar(text("SELECT id FROM tenders WHERE identity_namespace=:scope"),
                                          {"scope": namespace})
            created = saved is None
            if created:
                host = urlsplit(url).hostname if url else None
                source = {"bidplus.gem.gov.in": "gem", "aiimsbilaspur.edu.in": "aiims-bilaspur",
                          "www.aiimsbilaspur.edu.in": "aiims-bilaspur"}.get(host, "manual-import")
                connection.execute(text("""
                    INSERT INTO sources(key,name,url,status,detail)
                    VALUES ('manual-import','Local document imports',:url,'manual_only',
                        'Operator-supplied evidence. Does not establish automated source coverage.')
                    ON CONFLICT (key) DO NOTHING
                """), {"url": LOCAL_REGISTER})
                saved = connection.scalar(text("""
                    INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
                    VALUES (:scope,:ref,:title,:source,:url) RETURNING id
                """), {"scope": namespace, "ref": reference, "title": Path(name).stem,
                       "source": source, "url": url or LOCAL_REGISTER})
            document = store_document_in_transaction(connection, saved, name, kind, url, blob, existing)
            if created and not url:
                connection.execute(text("UPDATE tenders SET url=:url WHERE id=:id"),
                                   {"url": f"{WEB_URL}/backend/documents/{document.id}/download", "id": saved})
            if created and url and source in {"gem", "aiims-bilaspur"}:
                connection.execute(text("""
                    INSERT INTO verification_jobs(tender_id,action,reason)
                    VALUES (:id,'verify','Starting official checks for the imported candidate.')
                    ON CONFLICT DO NOTHING
                """), {"id": saved})
            return ImportedTender(tender_id=saved, created=created, document=document)
    except (SQLAlchemyError, OSError):
        raise HTTPException(503, "The local document could not be saved.") from None


@router.post("/tenders/import", response_model=ImportedTender)
async def import_tender(request: Request):
    name, kind, url = metadata(request)
    blob = await read_document_body(request)
    return await run_in_threadpool(save_import, name, kind, url, blob)
