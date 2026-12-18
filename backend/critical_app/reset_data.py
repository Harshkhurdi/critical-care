"""Offline, resumable removal of collected intelligence using the project launcher."""

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from sqlalchemy import text

from critical_app.database import database_engine, database_url
from critical_app.operations import ADMIN_PATHS, create_backup, managed_path, root_dir, sync_path, with_operation_lock

CONFIRMATION = "RESET COLLECTED TENDER DATA"
PENDING = "reset-progress.json"
FINAL = "last-reset.json"
TABLES = (
    "tender_submission_windows", "tender_lots",
    "verification_steps", "verification_evidence", "verification_jobs", "verification_source_cache", "verification_listing_changes",
    "tenders", "source_observations", "tender_items", "tender_regions", "tender_verifications", "listing_verification_checks",
    "processing_measurements", "attachment_measurements", "attachment_page_checkpoints", "attachment_inventory_checkpoints",
    "attachment_review_decisions", "attachment_parents", "attachment_inspections",
    "document_files", "tender_documents", "manual_review_decisions", "scan_assistance",
    "portal_route_revalidations", "portal_listing_holds", "scan_workers", "scan_events", "scan_pages", "scan_hosts", "scan_sources", "scans",
)
STEPS = (
    "Workers stopped", "Backup choice completed", "Selected records removed", "Protected files removed",
    "Temporary data cleaned", "Database maintenance completed", "Final verification completed",
)
TEMPORARY_FOLDERS = (*ADMIN_PATHS, "browser-sessions")


def read_journal(name):
    path = managed_path(name)
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 32768:
        raise ValueError("Invalid reset progress file.")
    return json.loads(path.read_text(encoding="utf-8"))


def save_journal(state):
    with NamedTemporaryFile("w", dir=root_dir(), delete=False, encoding="utf-8") as temporary:
        json.dump(state, temporary)
        temporary.flush()
        os.fsync(temporary.fileno())
    os.replace(temporary.name, managed_path(PENDING))
    sync_path(root_dir())


def identity(conn):
    database, schema, oid = conn.exec_driver_sql("""
        SELECT current_database(), current_schema(), oid FROM pg_database WHERE datname=current_database()
    """).one()
    if database != database_url().database or database not in {"criticalcare", "criticalcare_test"}:
        raise ValueError("The selected database is outside the reset scope.")
    if database == "criticalcare":
        socket, directory = conn.exec_driver_sql("SELECT inet_server_addr(), current_setting('data_directory')").one()
        if (schema != "public" or socket is not None or os.environ.get("PGHOST") != str(managed_path("pg-socket"))
                or Path(directory).resolve() != managed_path("postgres").resolve()):
            raise ValueError("Reset requires the project's private PostgreSQL cluster and database.")
    return [database, schema, oid]


def prepare(phrase, backup):
    if phrase != CONFIRMATION:
        raise ValueError("Confirmation did not match. No reset was started.")
    if read_journal(PENDING):
        raise ValueError("An interrupted reset is already waiting to resume.")
    with database_engine().connect() as conn:
        target = identity(conn)
    state = {"id": str(uuid4()), "started_at": datetime.now(UTC).isoformat(),
             "target": target, "backup": backup, "steps": []}
    save_journal(state)
    return state


def managed_files(folders):
    def raise_walk_error(error):
        raise error

    device = root_dir().stat().st_dev
    for folder in folders:
        base = managed_path(folder)
        if not base.exists():
            continue
        if not base.is_dir():
            raise ValueError("A managed storage directory has been replaced with a file.")
        if base.is_mount() or base.stat().st_dev != device:
            raise ValueError("Unmount the external volume inside application storage before resetting.")
        for directory, dirs, files in os.walk(base, followlinks=False, onerror=raise_walk_error):
            for name in dirs + files:
                entry = Path(directory) / name
                if entry.is_symlink():
                    raise ValueError("Remove the symbolic link from managed storage before resetting.")
                if entry.stat().st_dev != device:
                    raise ValueError("Unmount the external volume inside application storage before resetting.")
            for name in files:
                path = Path(directory) / name
                if not path.is_file():
                    raise ValueError("An unexpected special file exists in managed storage.")
                yield path


def complete_step(state, step):
    state["steps"].append(step)
    save_journal(state)
    print(step, flush=True)


def reset_offline():
    state = read_journal(PENDING)
    if not state or state.get("steps") != list(STEPS[:len(state.get("steps", []))]):
        raise ValueError("A valid confirmed reset journal is required.")
    engine = database_engine()
    with engine.connect() as conn:
        if identity(conn) != state["target"]:
            raise ValueError("The database changed since this reset was requested.")
        if state["target"][0] == "criticalcare":
            others = conn.exec_driver_sql("""
                SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                AND backend_type='client backend' AND pid <> pg_backend_pid()
            """).scalar_one()
            if others:
                raise ValueError("Close remaining connections to the application database, then resume.")
    for step in STEPS[len(state["steps"]):]:
        if step == STEPS[0]:
            # Preflight each file before the database can be changed.
            state["protected_bytes"] = sum(f.stat().st_size for f in managed_files(("documents",)))
            state["temporary_bytes"] = sum(f.stat().st_size for f in managed_files(TEMPORARY_FOLDERS))
            with engine.connect() as conn:
                state["database_bytes_before"] = conn.exec_driver_sql("SELECT pg_database_size(current_database())").scalar_one()
        elif step == STEPS[1] and state["backup"]:
            result = create_backup("complete", rotate=False, request_id=UUID(state["id"]))
            state["backup_file"] = result["filename"]
            state["backup_sha256"] = result["sha256"]
        elif step == STEPS[2]:
            with engine.begin() as conn:
                with_operation_lock(conn)
                # Explicit table names and RESTRICT protect every other application object.
                conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
                conn.exec_driver_sql("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY RESTRICT")
                conn.exec_driver_sql("UPDATE sources SET status='unscanned', detail='Awaiting a scan after the data reset.'")
        elif step in (STEPS[3], STEPS[4]):
            folders = ("documents",) if step == STEPS[3] else TEMPORARY_FOLDERS
            for file in managed_files(folders):
                file.unlink()
            for name in folders:
                directory = managed_path(name)
                if directory.is_dir():
                    for folder, _, _ in os.walk(directory, topdown=False):
                        Path(folder).rmdir()
        elif step == STEPS[5]:
            with engine.begin() as conn:
                for table in TABLES:
                    conn.exec_driver_sql("ANALYZE " + table)
        elif step == STEPS[6]:
            with engine.connect() as conn:
                if any(conn.exec_driver_sql("SELECT EXISTS (SELECT FROM " + table + ")").scalar_one() for table in TABLES):
                    raise ValueError("Some collected rows remain. Keep services stopped and inspect the reset.")
                state["database_bytes_after"] = conn.exec_driver_sql("SELECT pg_database_size(current_database())").scalar_one()
            if any(managed_files(("documents", *TEMPORARY_FOLDERS))):
                raise ValueError("Managed files still remain.")
            state["file_bytes_removed"] = state["protected_bytes"] + state["temporary_bytes"]
            state["completed_at"] = datetime.now(UTC).isoformat()
        complete_step(state, step)
    os.replace(managed_path(PENDING), managed_path(FINAL))
    sync_path(root_dir())
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "cancel"))
    action = parser.parse_args().action
    if action == "prepare":
        if read_journal(PENDING):
            print("An interrupted reset will resume from its last completed step.")
            return
        print("This removes all collected tenders, evidence, uploaded originals, scans and session files.")
        print("Source definitions, settings and backups are preserved.")
        answer = input("Create a complete backup first? [Y/n] ").strip().lower()
        if answer not in ("", "y", "yes", "n", "no"):
            raise SystemExit("Unrecognized backup choice. Reset cancelled.")
        phrase = input(f"Type {CONFIRMATION} to proceed: ")
        prepare(phrase, answer in ("", "y", "yes"))
    elif action == "cancel":
        state = read_journal(PENDING)
        if not state or STEPS[1] in state["steps"]:
            raise SystemExit("Cancellation is available only before the backup choice stage is complete.")
        managed_path(PENDING).unlink()
        sync_path(root_dir())
        print("Reset cancelled. Run start.command to reopen the application.")
    else:
        state = reset_offline()
        print(f"Verified reset. Managed file bytes removed: {state['file_bytes_removed']:,}.")


if __name__ == "__main__":
    main()
