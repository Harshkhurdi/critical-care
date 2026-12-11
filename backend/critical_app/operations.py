"""Storage inspection and project-owned backup/cleanup operations."""

from datetime import UTC, datetime, timedelta
from hashlib import file_digest
import logging
import os
from pathlib import Path
import re
import select
from shutil import disk_usage, which
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from critical_app.database import database_engine, database_url
from critical_app.documents import runtime_directory
from critical_app.storage_lifecycle import BROWSER_DIR, CACHE_DIR, TEMP_DIRS, budgets, cleanup_files, files, inventory

router = APIRouter(prefix="/storage")
log = logging.getLogger(__name__)
OPERATION_LOCK = 72804717
BACKUP_LIMIT_SECONDS = 180
MAX_DUMP = 2 * 1024**3
MAX_ARCHIVE = 8 * 1024**3
MAX_ENTRIES = 100_000
ADMIN_PATHS = (*TEMP_DIRS, CACHE_DIR)
PAYLOAD_SAMPLE_LIMIT = 1_000


class Settings(BaseModel):
    temporary_days: int = Field(ge=1, le=30)
    backup_retention: int = Field(ge=1, le=30)
    backup_interval_hours: Literal[0, 24, 168]
    temporary_budget_bytes: int = Field(default=2 * 1024**3, ge=1, le=2**53 - 1)
    original_budget_bytes: int = Field(default=5 * 1024**3, ge=1, le=2**53 - 1)
    logs_cache_budget_bytes: int = Field(default=1024**3, ge=1, le=2**53 - 1)
    disposable_days: int = Field(default=7, ge=1, le=365)
    log_retention_days: int = Field(default=14, ge=1, le=365)


class PinChoice(BaseModel):
    pinned: bool


class BackupChoice(BaseModel):
    kind: Literal["database", "complete"]


def root_dir():
    root = runtime_directory()
    if root.is_symlink():
        raise ValueError("The application storage directory cannot be a symbolic link.")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    return root


def managed_path(*parts):
    """Reject links at every layer below the private storage boundary."""
    path = root_dir()
    for part in parts:
        if not part or Path(part).name != part or part in {".", ".."}:
            raise ValueError("Invalid managed path.")
        path = path / part
        if path.is_symlink():
            raise ValueError("A managed path is a symbolic link.")
    return path


def file_sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def sync_path(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def checksum_receipt(digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid backup checksum.")
    return managed_path("backup-receipts", digest)


def native_tool(name):
    candidates = (
        os.environ.get("CRITICALCARE_PG_BIN"),
        "/opt/homebrew/opt/postgresql@18/bin",
        "/usr/local/opt/postgresql@18/bin",
    )
    for directory in candidates:
        if directory:
            executable = Path(directory) / name
            if executable.is_file():
                return str(executable)
    executable = which(name)
    if not executable:
        raise HTTPException(503, "The PostgreSQL backup tools are unavailable.")
    return executable


def backup_path(filename):
    return managed_path("backups", filename)


def backup_info(connection):
    rows = connection.execute(text("""
        SELECT id, filename, kind, bytes, created_at FROM local_backups ORDER BY created_at DESC
    """)).mappings()
    results = []
    checksums = {}
    directory = managed_path("backup-receipts")
    if directory.is_dir():
        for receipt in directory.iterdir():
            if (not receipt.is_symlink() and re.fullmatch("[0-9a-f]{64}", receipt.name)
                    and receipt.is_file() and receipt.stat().st_size <= 256):
                checksums[receipt.read_text(encoding="utf-8").strip()] = receipt.name
    for row in rows:
        try:
            if backup_path(row["filename"]).is_file():
                results.append({**row, "sha256": checksums.get(row["filename"])})
        except ValueError:
            log.warning("Unsafe managed backup path for %s.", row["id"])
    return results


def postgres_diagnostics(connection):
    settings = connection.execute(text("""
        SELECT statement_timestamp() AS observed_at,
            current_setting('autovacuum')::boolean AS autovacuum_enabled,
            current_setting('track_counts')::boolean AS track_counts
    """)).mappings().one()
    tables = connection.execute(text("""
        SELECT relname AS name, pg_table_size(relid) AS table_bytes,
            pg_indexes_size(relid) AS index_bytes, pg_total_relation_size(relid) AS total_bytes,
            n_live_tup AS estimated_live_rows, n_dead_tup AS estimated_dead_rows,
            last_autovacuum, last_autoanalyze
        FROM pg_catalog.pg_stat_user_tables WHERE schemaname=current_schema()
        ORDER BY total_bytes DESC, relname
    """)).mappings()
    indexes = connection.execute(text("""
        SELECT indexrelname AS name, relname AS table_name, pg_relation_size(indexrelid) AS bytes
        FROM pg_catalog.pg_stat_user_indexes WHERE schemaname=current_schema()
        ORDER BY bytes DESC, indexrelname
    """)).mappings()
    wal = dict(connection.execute(text("""
        SELECT wal_bytes AS generated_bytes_since_reset, stats_reset AS stats_reset_at
        FROM pg_catalog.pg_stat_wal
    """)).mappings().one())
    # Check privileges before issuing the optional filesystem query on restricted connections.
    can_read_wal = connection.scalar(text("""
        SELECT has_function_privilege('pg_catalog.pg_ls_waldir()', 'EXECUTE')
    """))
    wal["retained_bytes"] = connection.scalar(text("""
        SELECT coalesce(sum(size), 0) FROM pg_catalog.pg_ls_waldir()
    """)) if can_read_wal else None
    # The stored content hash can include the listing URL. Compare the JSONB payloads
    # themselves as well, and bound both comparisons by primary-key order.
    payloads = connection.execute(text("""
        WITH recent AS MATERIALIZED (
            SELECT id, content_hash, payload FROM source_observations ORDER BY id DESC LIMIT :lookahead
        ), sample AS (
            SELECT content_hash, payload FROM recent ORDER BY id DESC LIMIT :sample_limit
        )
        SELECT count(*) AS sampled_rows, count(DISTINCT content_hash) AS distinct_content_hashes,
            count(*) - count(DISTINCT content_hash) AS repeated_hash_rows,
            count(DISTINCT payload) AS distinct_payloads, count(*) - count(DISTINCT payload) AS repeated_payload_rows,
            (SELECT count(*) > :sample_limit FROM recent) AS has_older_rows
        FROM sample
    """), {"sample_limit": PAYLOAD_SAMPLE_LIMIT, "lookahead": PAYLOAD_SAMPLE_LIMIT + 1}).mappings().one()
    return {
        **settings,
        "tables": [dict(row) for row in tables],
        "indexes": [dict(row) for row in indexes],
        "wal": {**wal, "scope": "cluster"},
        "observation_payloads": {**payloads, "sample_limit": PAYLOAD_SAMPLE_LIMIT},
    }


@router.get("")
def storage_report():
    root = root_dir()
    disk = disk_usage(root)
    with database_engine().connect() as connection:
        postgres = connection.scalar(text("SELECT pg_database_size(current_database())"))
        documents = connection.execute(text("""SELECT count(*) AS count, coalesce(sum(bytes),0)::bigint AS bytes,
            count(*) FILTER (WHERE pinned) AS pinned_count FROM document_files""")).mappings().one()
        settings = connection.execute(text("SELECT * FROM storage_settings")).mappings().one()
        activity = connection.execute(text("""
            SELECT at,kind,bytes,detail FROM storage_activity ORDER BY id DESC LIMIT 15
        """)).mappings().all()
        entries = inventory(root)
        usage = budgets(entries, settings)
        browser = sum(e.info.st_size for e in entries if e.path.is_relative_to(root / BROWSER_DIR))
        warnings = []
        protected_disk_bytes = sum(e.info.st_size for e in entries if e.path.is_relative_to(root / "documents"))
        if max(protected_disk_bytes, documents["bytes"]) > settings["original_budget_bytes"]:
            warnings.append("Protected originals alone exceed the document cache budget. All originals are retained.")
        for bucket, label in (("originals", "Document storage"), ("temporary", "Temporary files"),
                              ("logs_cache", "Logs and disposable caches")):
            if usage[bucket]["over_budget_bytes"]:
                warnings.append(f"{label} exceeds its configured budget.")
        samples = connection.execute(text("""
            SELECT * FROM (SELECT * FROM storage_samples ORDER BY sample_day DESC LIMIT 31) recent
            ORDER BY sample_day
        """)).mappings().all()
        return {
            "disk_free": disk.free, "disk_total": disk.total,
            "low_disk_threshold": max(15 * 1024**3, disk.total // 10),
            "postgres_bytes": postgres, "postgres_diagnostics": postgres_diagnostics(connection),
            "protected_documents": dict(documents),
            "temporary_bytes": usage["temporary"]["used_bytes"],
            "browser_bytes": browser,
            "log_bytes": usage["logs_cache"]["used_bytes"] - browser,
            "budgets": usage, "warnings": warnings, "daily_samples": [dict(row) for row in samples],
            "backups": backup_info(connection), "settings": dict(settings),
            "activity": [dict(row) for row in activity],
            "last_reset": read_reset_receipt(),
        }


def activity(connection, kind, detail, size=0):
    connection.execute(text("""
        INSERT INTO storage_activity(kind,detail,bytes) VALUES (:kind,:detail,:size)
    """), {"kind": kind, "detail": detail, "size": size})


@router.put("/settings")
def update_settings(settings: Settings):
    with database_engine().begin() as connection:
        # Field names come exclusively from the validated model. Older UI builds
        # can still save backup settings without overwriting customized budgets.
        changes = settings.model_dump(exclude_unset=True)
        assignments = ", ".join(f"{field}=:{field}" for field in changes)
        return dict(connection.execute(text("UPDATE storage_settings SET " + assignments + " RETURNING *"),
                                       changes).mappings().one())


@router.get("/documents")
def inspect_originals(offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    with database_engine().connect() as connection:
        total = connection.scalar(text("SELECT count(*) FROM document_files"))
        rows = connection.execute(text("""
            SELECT f.digest, f.kind, f.bytes, f.pinned, f.added_at, d.filename, d.document_id,
                d.reference_count, array_remove(ARRAY['Canonical original'::text,
                    CASE WHEN f.pinned THEN 'Pinned by user' END,
                    CASE WHEN d.official THEN 'Official retrieval' END,
                    CASE WHEN d.manual THEN 'Manual import' END,
                    CASE WHEN EXISTS(SELECT FROM verification_evidence v WHERE v.document_hash=f.digest)
                        THEN 'Referenced by verification evidence' END,
                    CASE WHEN EXISTS(SELECT FROM verification_steps s WHERE s.digest=f.digest AND s.kind='related')
                        THEN 'Related notice evidence' END], NULL) AS protection_reasons
            FROM (SELECT * FROM document_files ORDER BY added_at DESC, digest LIMIT :limit OFFSET :offset) f
            CROSS JOIN LATERAL (
                SELECT (array_agg(filename ORDER BY imported_at DESC, id))[1] AS filename,
                    (array_agg(id ORDER BY imported_at DESC, id))[1] AS document_id, count(*) AS reference_count,
                    bool_or(provenance='official_retrieval') AS official, bool_or(provenance='manual_upload') AS manual
                FROM tender_documents WHERE digest=f.digest
            ) d ORDER BY f.added_at DESC, f.digest
        """), {"limit": limit, "offset": offset}).mappings().all()
        return {"total": total, "documents": [dict(row) for row in rows]}


@router.put("/documents/{digest}/pin")
def pin_original(digest: str, choice: PinChoice):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise HTTPException(422, "Enter a valid document digest.")
    with database_engine().begin() as connection:
        with_operation_lock(connection)
        row = connection.execute(text("""
            UPDATE document_files SET pinned=:pinned WHERE digest=:digest RETURNING digest,pinned
        """), {"digest": digest, "pinned": choice.pinned}).mappings().first()
        if row is None:
            raise HTTPException(404, "The protected original was not found.")
        return dict(row)


def with_operation_lock(connection, *, check=True):
    acquired = connection.scalar(text("SELECT pg_try_advisory_xact_lock(:lock)"), {"lock": OPERATION_LOCK})
    if not acquired and check:
        raise HTTPException(409, "A local storage operation is already running.")
    return acquired


def run_native(arguments, *, env=None):
    try:
        subprocess.run(arguments, check=True, timeout=BACKUP_LIMIT_SECONDS, env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, "PostgreSQL could not complete or validate the backup.") from None


def expanded_dump_size(dump):
    """Decode to a bounded pipe, without connecting to or executing SQL on any database."""
    deadline = monotonic() + BACKUP_LIMIT_SECONDS
    total = 0
    with subprocess.Popen([native_tool("pg_restore"), "--file=-", str(dump)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                    raise ValueError("Native backup validation timed out.")
                block = os.read(process.stdout.fileno(), 1024**2)
                if not block:
                    break
                total += len(block)
                if total > MAX_ARCHIVE:
                    raise ValueError("Expanded native database content exceeds the recovery limit.")
            if process.wait(timeout=max(0.1, deadline - monotonic())) != 0:
                raise ValueError("The native database archive is incomplete or unreadable.")
        finally:
            if process.poll() is None:
                process.kill()
    return total


def clear_old_backups(connection):
    count = connection.scalar(text("SELECT backup_retention FROM storage_settings"))
    for row in backup_info(connection)[count:]:
        path = backup_path(row["filename"])
        try:
            path.unlink()
        except OSError:
            log.warning("Could not rotate backup %s.", row["id"])
            continue
        connection.execute(text("DELETE FROM local_backups WHERE id=:id"), {"id": row["id"]})
        activity(connection, "backup_rotated", row["filename"], row["bytes"])


def create_backup(kind, *, scheduled=False, rotate=True, request_id: UUID | None = None):
    root = root_dir()
    disk = disk_usage(root)
    location = managed_path("backups")
    location.mkdir(mode=0o700, exist_ok=True)
    identifier = request_id or uuid4()
    db = database_url()
    with database_engine().begin() as connection:
        connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if not with_operation_lock(connection, check=not scheduled):
            return None
        db_name = connection.scalar(text("SELECT current_database()"))
        if db_name != db.database or db_name not in {"criticalcare", "criticalcare_test"}:
            raise HTTPException(409, "Backups are limited to the configured CriticalCare database.")
        if request_id:
            previous = connection.execute(text("SELECT filename,bytes,kind FROM local_backups WHERE id=:id"),
                                          {"id": request_id}).mappings().first()
            if previous:
                previous_file = backup_path(previous["filename"])
                if previous["kind"] != kind or not previous_file.is_file():
                    raise HTTPException(409, "The previously recorded backup is unavailable.")
                checksum = file_sha256(previous_file)
                if not checksum_receipt(checksum).is_file():
                    raise HTTPException(409, "The previously recorded backup failed its checksum.")
                return {"id": request_id, **previous, "sha256": checksum}
        if scheduled:
            schedule = connection.execute(text("""
                SELECT backup_interval_hours, last_scheduled_backup_at FROM storage_settings
            """)).mappings().one()
            last = schedule["last_scheduled_backup_at"]
            hours = schedule["backup_interval_hours"]
            if not hours or (last and datetime.now(UTC) - last < timedelta(hours=hours)):
                return None
        if disk.free < max(15 * 1024**3, disk.total // 10):
            raise HTTPException(507, "Disk space is below the backup threshold.")
        suffix = ".dump" if kind == "database" else ".tar.gz"
        filename = f"criticalcare-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{identifier.hex[:8]}{suffix}"
        if request_id:
            filename = f"criticalcare-reset-{identifier.hex}{suffix}"
        final_path = backup_path(filename)
        documents_size = 0
        if kind == "complete":
            count, documents_size = connection.exec_driver_sql("SELECT count(*),coalesce(sum(bytes),0) FROM document_files").one()
            if count + 1 > MAX_ENTRIES or documents_size >= MAX_ARCHIVE:
                raise HTTPException(413, "Protected originals exceed the complete backup recovery limits.")
        db_size = connection.exec_driver_sql("SELECT pg_database_size(current_database())").scalar_one()
        estimated_space = db_size * (2 if kind == "complete" else 1) + documents_size
        if disk.free - estimated_space < max(15 * 1024**3, disk.total // 10):
            raise HTTPException(507, "Available disk space is below the estimated backup workspace requirement.")
        snapshot = connection.scalar(text("SELECT pg_export_snapshot()"))
        with TemporaryDirectory(prefix=".backup-", dir=location) as temporary:
            dump = Path(temporary) / "database.dump"
            # The launcher's libpq variables select the application's private socket.
            run_native([native_tool("pg_dump"), "--format=custom", "--no-password", "--no-owner",
                        f"--dbname={db_name}", f"--snapshot={snapshot}", f"--file={dump}"])
            if dump.stat().st_size > MAX_DUMP or dump.stat().st_size + documents_size > MAX_ARCHIVE:
                raise HTTPException(413, "This database exceeds the native backup recovery size limits.")
            # Decode all archive sections so truncated data cannot displace a valid backup.
            expanded_dump_size(dump)
            staged = dump
            if kind == "complete":
                staged = dump.with_name("complete.tar.gz")
                with tarfile.open(staged, "w:gz") as bundle:
                    bundle.add(dump, arcname="database.dump", recursive=False)
                    for digest, expected_size in connection.execute(text("SELECT digest, bytes FROM document_files ORDER BY digest")):
                        source = managed_path("documents", digest[:2], digest)
                        if not source.is_file() or source.stat().st_size != expected_size or file_sha256(source) != digest:
                            raise HTTPException(409, "A protected original is missing or damaged. Complete backup was stopped.")
                        bundle.add(source, arcname=f"documents/{digest[:2]}/{digest}", recursive=False)
                with tarfile.open(staged, "r:gz") as bundle:
                    if not bundle.getmember("database.dump").isfile():
                        raise HTTPException(503, "Complete backup could not be verified.")
            if staged.stat().st_size > MAX_ARCHIVE:
                raise HTTPException(413, "The archive exceeds the 8 GiB recovery limit.")
            staged.chmod(0o600)
            checksum = file_sha256(staged)
            receipt = checksum_receipt(checksum)
            receipt.parent.mkdir(mode=0o700, exist_ok=True)
            receipt.write_text(filename + "\n", encoding="utf-8")
            receipt.chmod(0o600)
            sync_path(receipt)
            sync_path(receipt.parent)
            sync_path(staged)
            staged.replace(final_path)
            sync_path(location)
        size = final_path.stat().st_size
        connection.execute(text("""
            INSERT INTO local_backups(id,kind,filename,bytes) VALUES (:id,:kind,:name,:size)
        """), {"id": identifier, "kind": kind, "name": filename, "size": size})
        activity(connection, "backup_created", filename, size)
        if scheduled:
            connection.execute(text("UPDATE storage_settings SET last_scheduled_backup_at=now()"))
    # A committed newer backup exists before rotation can remove an older file.
    with database_engine().begin() as connection:
        if rotate and with_operation_lock(connection, check=False):
            clear_old_backups(connection)
    return {"id": identifier, "filename": filename, "kind": kind, "bytes": size, "sha256": checksum}


@router.post("/backups")
def backup_endpoint(choice: BackupChoice):
    return create_backup(choice.kind)


@router.get("/backups/{backup_id}")
def download_backup(backup_id: UUID):
    with database_engine().connect() as connection:
        filename = connection.scalar(text("SELECT filename FROM local_backups WHERE id=:id"), {"id": backup_id})
    try:
        path = backup_path(filename) if filename else None
    except ValueError:
        path = None
    if not path or not path.is_file():
        raise HTTPException(404, "Backup file is unavailable.")
    return FileResponse(path, filename=filename, media_type="application/octet-stream",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


def clean_disposable(*, scheduled=False):
    root = root_dir()
    with database_engine().begin() as connection:
        if not with_operation_lock(connection, check=not scheduled):
            return {"reclaimed_bytes": 0, "files_removed": 0}
        settings = connection.execute(text("SELECT * FROM storage_settings")).mappings().one()
        last = settings["last_cleanup_at"]
        if scheduled and last and datetime.now(UTC) - last < timedelta(hours=12):
            return {"reclaimed_bytes": 0, "files_removed": 0}
        copies = [path.stem for path, _ in files(root, CACHE_DIR)
                  if path.parent == root / CACHE_DIR and re.fullmatch(r"[0-9a-f]{64}\.cache", path.name)]
        documents = {row["digest"]: row for row in connection.execute(text("""
            SELECT digest,bytes,pinned FROM document_files WHERE digest=ANY(CAST(:copies AS text[]))
        """), {"copies": copies}).mappings()} if copies else {}
        pg_log = connection.scalar(text("""SELECT CASE WHEN
            has_function_privilege('pg_catalog.pg_current_logfile()', 'EXECUTE') THEN pg_current_logfile() END"""))
        result = cleanup_files(root, settings, documents, postgres_current=Path(pg_log).name if pg_log else None)
        connection.execute(text("UPDATE storage_settings SET last_cleanup_at=now()"))
        activity(connection, "cleanup", f"Removed {result['files_removed']} disposable files and compressed "
                 f"{result['files_compressed']} closed logs.", result["reclaimed_bytes"])
        entries = inventory(root)
        usage = budgets(entries, settings)
        connection.execute(text("""
            INSERT INTO storage_samples(sample_day,observed_at,postgres_bytes,table_bytes,index_bytes,
                cluster_wal_bytes,wal_stats_reset_at,protected_bytes,temporary_bytes,logs_cache_bytes,backup_bytes)
            SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date,now(),pg_database_size(current_database()),
                (SELECT coalesce(sum(pg_table_size(relid)),0) FROM pg_stat_user_tables WHERE schemaname=current_schema()),
                (SELECT coalesce(sum(pg_indexes_size(relid)),0) FROM pg_stat_user_tables WHERE schemaname=current_schema()),
                wal_bytes,stats_reset,:protected,:temporary,:logs_cache,:backup FROM pg_stat_wal
            ON CONFLICT(sample_day) DO UPDATE SET observed_at=excluded.observed_at, postgres_bytes=excluded.postgres_bytes,
                table_bytes=excluded.table_bytes,index_bytes=excluded.index_bytes,cluster_wal_bytes=excluded.cluster_wal_bytes,
                wal_stats_reset_at=excluded.wal_stats_reset_at,protected_bytes=excluded.protected_bytes,
                temporary_bytes=excluded.temporary_bytes,logs_cache_bytes=excluded.logs_cache_bytes,
                backup_bytes=excluded.backup_bytes
        """), {"protected": sum(e.info.st_size for e in entries if e.path.is_relative_to(root / "documents")),
               "temporary": usage["temporary"]["used_bytes"], "logs_cache": usage["logs_cache"]["used_bytes"],
               "backup": sum(info.st_size for _, info in files(root, "backups"))})
    return result


@router.post("/cleanup")
def cleanup_endpoint():
    return clean_disposable()


@router.post("/clear-old-scan-history")
def clear_old_scan_history():
    with database_engine().begin() as connection:
        with_operation_lock(connection)
        removed = connection.execute(text("""
            DELETE FROM scan_events e USING scans s
            WHERE e.scan_id=s.id AND s.finished_at < now() - interval '30 days'
                AND s.status IN ('completed','partial','failed','cancelled')
        """)).rowcount
        activity(connection, "scan_history_trimmed", f"Removed {removed} old scan events. Checkpoints retained.")
    return {"events_removed": removed}


def maintenance_tick():
    try:
        clean_disposable(scheduled=True)
        create_backup("database", scheduled=True)
    except (HTTPException, OSError):
        log.warning("Scheduled local storage operation was deferred.")


def read_reset_receipt():
    from critical_app.reset_data import read_journal
    return read_journal("last-reset.json")
