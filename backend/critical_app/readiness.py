from functools import cache
from importlib.util import find_spec
import os
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine, database_url


class Check(BaseModel):
    name: str
    status: Literal["ready", "failed", "waiting", "warning"]
    detail: str


class Health(BaseModel):
    status: Literal["ready", "degraded"]
    checks: list[Check]


@cache
def migration_heads() -> set[str]:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    return set(ScriptDirectory.from_config(config).get_heads())


def schema_ready(conn: Connection) -> bool:
    tables = ("alembic_version", "tenders", "sources", "categories", "regions",
              "source_observations", "tender_regions", "tender_items", "active_tenders",
              "scans", "scan_sources", "scan_pages", "scan_hosts", "scan_workers", "scan_events", "scan_assistance",
              "tender_documents", "document_files", "manual_review_decisions", "storage_settings", "local_backups", "storage_activity",
              "verification_jobs", "verification_steps", "verification_evidence", "verification_source_cache",
              "current_delivery_evidence", "verified_equipment_destinations", "pending_tender_legal_review",
              "storage_samples", "attachment_inspections", "processing_measurements", "tender_submission_windows")
    all_present = conn.scalar(text("""
        SELECT bool_and(to_regclass(name) IS NOT NULL)
        FROM unnest(CAST(:names AS text[])) AS names(name)
    """), {"names": list(tables)})
    if not all_present:
        return False
    revisions = set(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
    return revisions == migration_heads()


def health_report() -> Health:
    checks = [Check(name="Python backend", status="ready", detail="FastAPI is serving this request.")]
    schema = Check(name="Database schema", status="waiting", detail="Waiting for the database connection.")
    registry = Check(name="Source registry", status="waiting", detail="Waiting for the application schema.")
    db = Check(name="PostgreSQL", status="waiting", detail="Waiting for local database configuration.")
    worker = Check(name="Background workers", status="waiting", detail="Waiting for the scan worker registry.")
    recovery = Check(name="Interrupted scan recovery", status="waiting", detail="Waiting for the checkpoint tables.")
    assistance = Check(name="CAPTCHA assistance", status="waiting", detail="Waiting for the manual assistance queue.")
    try:
        database_url()
        checks.append(Check(name="Configuration", status="ready", detail="Local PostgreSQL connection settings are valid."))
        with database_engine().connect() as conn:
            version = conn.scalar(text("SELECT current_setting('server_version')"))
            db = Check(name="PostgreSQL", status="ready", detail=f"Connected to PostgreSQL {version}.")
            if schema_ready(conn):
                schema = Check(name="Database schema", status="ready", detail="Application tables and migration revision checked.")
                active = conn.scalar(text("SELECT count(*) FROM scan_workers WHERE seen_at > now() - interval '45 seconds'"))
                worker = Check(name="Background workers", status="ready" if active else "warning",
                               detail=f"{active} scan worker(s) reported a heartbeat in the past 45 seconds.")
                expired = conn.scalar(text("SELECT count(*) FROM scan_pages WHERE status='running' AND lease_until <= now()"))
                recovery = Check(name="Interrupted scan recovery", status="warning" if expired else "ready",
                                 detail=f"Durable page checkpoints available. {expired} expired lease(s) await recovery.")
                manual = conn.scalar(text("SELECT count(*) FROM scan_assistance WHERE status <> 'resolved'"))
                assistance = Check(name="CAPTCHA assistance", status="warning" if manual else "ready", detail=f"Manual task queue available with {manual} outstanding task(s). Manual portal access only.")
                n = conn.scalar(text("SELECT count(*) FROM sources"))
                registry = Check(name="Source registry", status="ready" if n else "warning",
                                 detail=f"{n} saved procurement sources." if n else "No sources have been registered.")
            else:
                schema = Check(name="Database schema", status="failed", detail="Run setup to apply the current database migrations.")
    except (ValueError, SQLAlchemyError):
        if len(checks) == 1:
            checks.append(Check(name="Configuration", status="failed", detail="Check the local DATABASE_URL and PostgreSQL host settings."))
        elif db.status != "ready":
            db = Check(name="PostgreSQL", status="failed", detail="Connection failed. Start local PostgreSQL and verify the database settings.")
        else:
            schema = Check(name="Database schema", status="failed", detail="Unable to read application tables. Check migrations and database permissions.")
    checks.extend((db, schema, registry, worker, recovery, assistance))
    dependencies = ("pymupdf", "openpyxl", "xlrd")
    missing = [module for module in dependencies if find_spec(module) is None]
    checks.append(Check(name="Document processing", status="warning" if missing else "ready",
                        detail=f"Missing local parsers: {', '.join(missing)}." if missing else
                        "Local PDF, HTML, CSV, XLS and XLSX extraction libraries are available."))
    prefix = os.environ.get("TESSDATA_PREFIX")
    locations = [prefix] if prefix else ["/opt/homebrew/share/tessdata", "/usr/local/share/tessdata"]
    ocr = not missing and any((Path(folder) / "eng.traineddata").is_file() for folder in locations)
    checks.append(Check(name="Local OCR", status="ready" if ocr else "warning",
                        detail="English OCR language data is installed." if ocr else
                        "English OCR language data or the PDF parser is unavailable."))
    # Essential failures block data access. Optional warnings stay individually visible.
    ready = schema.status == "ready" and registry.status == "ready"
    return Health(status="ready" if ready else "degraded", checks=checks)
