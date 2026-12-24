from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters import ADAPTERS
from critical_app.database import database_engine, database_url
from critical_app.scan_planning import checkpoint_access
from critical_app.scans import mode_plans


class Check(BaseModel):
    name: str
    status: Literal["ready", "failed", "waiting", "warning"]
    detail: str


class Health(BaseModel):
    status: Literal["ready", "degraded"]
    checks: list[Check]
    data_available: bool
    worker_readiness: Literal["ready", "unavailable"]
    scanning_readiness: Literal["ready", "partial", "unavailable"]
    scheduler_ready: bool
    scheduler_enabled: bool
    source_access: "SourceAccess"


class SourceAccess(BaseModel):
    registered: int = 0
    implemented: int = 0
    held_hosts: int = 0
    held_routes: int = 0
    early_availability_known: bool = False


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
              "storage_samples", "attachment_inspections", "processing_measurements", "tender_submission_windows",
              "local_scan_schedule", "portal_route_revalidations", "portal_listing_holds", "tender_lots", "applicable_submission_windows",
              "unresolved_verification_legal_stages")
    all_present = conn.scalar(text("""
        SELECT bool_and(to_regclass(name) IS NOT NULL)
        FROM unnest(CAST(:names AS text[])) AS names(name)
    """), {"names": list(tables)})
    if not all_present:
        return False
    revisions = set(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
    return revisions == migration_heads()


def ocr_readiness() -> Check:
    if find_spec("pymupdf") is None:
        return Check(name="Local OCR", status="warning", detail="The local PDF parser is unavailable.")

    from critical_app.attachment_ocr import bilingual_ocr_ready, local_language_data

    _, languages = local_language_data()
    if "eng" not in languages:
        return Check(name="Local OCR", status="warning", detail="English OCR language data is unavailable.")
    if "hin" in languages and not bilingual_ocr_ready():
        return Check(name="Local OCR", status="warning",
                     detail="The English and Hindi OCR models could not both be loaded. Bilingual replay is paused.")
    detail = (
        "English and Hindi OCR language data are installed." if "hin" in languages else
        "English OCR language data is installed. Hindi data is unavailable in the selected OCR directory."
    )
    return Check(name="Local OCR", status="ready", detail=detail)


def health_report() -> Health:
    checks = [Check(name="Python backend", status="ready", detail="FastAPI is serving this request.")]
    schema = Check(name="Database schema", status="waiting", detail="Waiting for the database connection.")
    registry = Check(name="Source registry", status="waiting", detail="Waiting for the application schema.")
    db = Check(name="PostgreSQL", status="waiting", detail="Waiting for local database configuration.")
    worker = Check(name="Background workers", status="waiting", detail="Waiting for the scan worker registry.")
    scheduling = Check(name="Scan scheduler", status="waiting", detail="Waiting for local schedule settings.")
    recovery = Check(name="Interrupted scan recovery", status="waiting", detail="Waiting for the checkpoint tables.")
    assistance = Check(name="CAPTCHA assistance", status="waiting", detail="Waiting for the manual assistance queue.")
    access = SourceAccess()
    scheduler_enabled = scheduler_ready = False
    any_available_adapter = False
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
                assistance = Check(name="CAPTCHA assistance", status="warning" if manual else "ready",
                                   detail=f"The manual assistance queue has {manual} outstanding portal task(s).")
                n = conn.scalar(text("SELECT count(*) FROM sources"))
                registry = Check(name="Source registry", status="ready" if n else "warning",
                                 detail=f"{n} saved procurement sources." if n else "No sources have been registered.")
                implemented = conn.scalar(text("""
                    SELECT count(*) FROM sources WHERE key=ANY(:adapters)
                        AND status NOT IN ('user_disabled','permission_required','manual_only')
                """), {"adapters": sorted(ADAPTERS)})
                # Source catalogue URLs are not always actual request hosts.
                # Use the exact planner gates (including opt-ins and legacy
                # restrictions) without issuing any publisher request.
                raw = conn.connection.driver_connection
                with raw.cursor(row_factory=dict_row) as cur:
                    for mode in ("quick", "comprehensive", "deep"):
                        plans = mode_plans(raw, mode)
                        gates = checkpoint_access(cur, [(key, page) for key, pages in plans.items() for page in pages])
                        if any(not gate["block_code"] and not gate["next_allowed"] for gate in gates.values()):
                            any_available_adapter = True
                            break
                held = conn.scalar(text("SELECT count(*) FROM scan_hosts WHERE block_code IS NOT NULL"))
                held_routes = conn.scalar(text("""
                    SELECT count(*) FROM portal_listing_holds
                    WHERE cleared_at IS NULL AND cooldown_until > clock_timestamp()
                """))
                access = SourceAccess(registered=n, implemented=implemented, held_hosts=held,
                                      held_routes=held_routes,
                                      early_availability_known=True)
                frequency = conn.scalar(text("SELECT frequency FROM local_scan_schedule WHERE id"))
                scheduler_enabled = frequency in {"weekly", "daily"}
                scheduler_ready = bool(active and frequency is not None)
                if frequency == "off":
                    scheduling = Check(name="Scan scheduler", status="ready", detail="The scan schedule is off.")
                elif frequency is None:
                    scheduling = Check(name="Scan scheduler", status="warning", detail="Local schedule settings are missing.")
                else:
                    scheduling = Check(name="Scan scheduler", status="ready" if scheduler_ready else "warning",
                                       detail="The worker can run the configured schedule." if scheduler_ready else
                                       "The configured schedule needs a running worker.")
            else:
                schema = Check(name="Database schema", status="failed", detail="Run setup to apply the current database migrations.")
    except (ValueError, SQLAlchemyError, psycopg.Error):
        if len(checks) == 1:
            checks.append(Check(name="Configuration", status="failed", detail="Check the local DATABASE_URL and PostgreSQL host settings."))
        elif db.status != "ready":
            db = Check(name="PostgreSQL", status="failed", detail="Connection failed. Start local PostgreSQL and verify the database settings.")
        else:
            schema = Check(name="Database schema", status="failed", detail="Unable to read application tables. Check migrations and database permissions.")
    checks.extend((db, schema, registry, worker, recovery, assistance, scheduling))
    dependencies = ("pymupdf", "openpyxl", "xlrd")
    missing = [module for module in dependencies if find_spec(module) is None]
    checks.append(Check(name="Document processing", status="warning" if missing else "ready",
                        detail=f"Missing local parsers: {', '.join(missing)}." if missing else
                        "Local PDF, HTML, CSV, XLS and XLSX extraction libraries are available."))
    checks.append(ocr_readiness())
    data_available = db.status == schema.status == "ready"
    worker_ready = data_available and worker.status == "ready"
    scanning = ("unavailable" if not worker_ready or not any_available_adapter
                else "partial" if access.held_hosts or access.held_routes else "ready")
    return Health(status="ready" if worker_ready else "degraded", checks=checks,
                  data_available=data_available, worker_readiness="ready" if worker_ready else "unavailable",
                  scanning_readiness=scanning, scheduler_enabled=scheduler_enabled, scheduler_ready=scheduler_ready,
                  source_access=access)
