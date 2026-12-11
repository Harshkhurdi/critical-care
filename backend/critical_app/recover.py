"""Recover an authenticated application snapshot to a separate, restricted database."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import stat
import tarfile
from uuid import uuid4

import psycopg
from psycopg import sql
from fastapi import HTTPException

from critical_app.document_extract import MAX_DOCUMENT_BYTES
from critical_app.operations import (
    MAX_ARCHIVE, MAX_DUMP, MAX_ENTRIES, checksum_receipt, expanded_dump_size, file_sha256,
    managed_path, native_tool, root_dir, run_native,
)

DOCUMENT_PATH = re.compile(r"documents/([0-9a-f]{2})/([0-9a-f]{64})")


def reserve_space(path, required):
    usage = shutil.disk_usage(path)
    if usage.free - required < max(15 * 1024**3, usage.total // 10):
        raise ValueError("Available disk space is below the recovery threshold.")


def copy_selected(path, target):
    # Open once before authenticating: the selected file may be on removable storage.
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_ARCHIVE:
            raise ValueError("Select a regular backup file within the 8 GiB recovery limit.")
        reserve_space(target.parent, info.st_size)
        size = 0
        digest = sha256()
        with target.open("xb") as handle:
            while chunk := source.read(1024**2):
                size += len(chunk)
                if size > info.st_size:
                    raise ValueError("The selected backup changed while it was being read.")
                digest.update(chunk)
                handle.write(chunk)
        if size != info.st_size:
            raise ValueError("The selected backup is incomplete.")
        return digest.hexdigest()


def unpack_backup(archive, target):
    dump = target / "database.dump"
    total = 0
    for index, member in enumerate(archive):
        total += member.size
        if index >= MAX_ENTRIES or member.size < 0 or total > MAX_ARCHIVE:
            raise ValueError("The expanded backup exceeds the recovery limits.")
        match = DOCUMENT_PATH.fullmatch(member.name)
        if not member.isfile() or member.issparse():
            raise ValueError("Only ordinary files are accepted in application backups.")
        if member.name == "database.dump" and 0 < member.size <= MAX_DUMP:
            out = dump
        elif match and match[1] == match[2][:2] and 0 < member.size <= MAX_DOCUMENT_BYTES:
            out = target / member.name
            out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        else:
            raise ValueError("Unexpected backup entry or entry size.")
        reserve_space(target, member.size)
        with archive.extractfile(member) as source, out.open("xb") as handle:
            shutil.copyfileobj(source, handle, length=1024**2)
        out.chmod(0o600)
        if match and file_sha256(out) != match[2]:
            raise ValueError("Document checksum verification failed.")
    if not dump.is_file():
        raise ValueError("The archive has no database dump.")
    return dump


def provision_recovery(admin, database, role):
    db, user = sql.Identifier(database), sql.Identifier(role)
    admin.execute(sql.SQL(
        "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
    ).format(user))
    try:
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(db))
    except BaseException:
        admin.execute(sql.SQL("DROP ROLE {}").format(user))
        raise
    try:
        admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
        admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, user))
        # Bootstrap only known schema privileges, before any restored SQL is run.
        with psycopg.connect(dbname=database) as setup:
            setup.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
            setup.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(user))
    except BaseException:
        remove_recovery(admin, database, role)
        raise


def remove_recovery(admin, database, role):
    admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def validate_recovery(database, role, target, *, complete):
    missing = 0
    with psycopg.connect(dbname=database, user=role, options="-c search_path=pg_catalog") as conn:
        identity = conn.execute("""
            SELECT current_user, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls
            FROM pg_catalog.pg_roles WHERE rolname = current_user
        """).fetchone()
        if identity != (role, False, False, False, False, False):
            raise ValueError("Recovery requires an unprivileged validation role.")
        count = conn.execute("SELECT count(*) FROM public.tenders").fetchone()[0]
        with conn.cursor(name="originals") as cursor:
            cursor.execute("SELECT digest, bytes FROM public.document_files")
            total = 0
            for index, (digest, size) in enumerate(cursor):
                if index >= MAX_ENTRIES or not re.fullmatch(r"[0-9a-f]{64}", digest) or not 0 < size <= MAX_DOCUMENT_BYTES:
                    raise ValueError("Invalid protected document metadata in restored database.")
                total += size
                if total > MAX_ARCHIVE:
                    raise ValueError("Protected originals exceed the recovery limit.")
                destination = target / "documents" / digest[:2] / digest
                if destination.is_file() and destination.stat().st_size == size and file_sha256(destination) == digest:
                    continue
                if complete:
                    raise ValueError("A protected original is missing from the complete backup.")
                source = managed_path("documents", digest[:2], digest)
                if not source.is_file() or source.stat().st_size != size or file_sha256(source) != digest:
                    missing += 1
                    continue
                reserve_space(target, size)
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
                destination.chmod(0o600)
    return count, missing


def recover(path, *, trusted_sha256=None):
    root = root_dir()
    socket = managed_path("pg-socket")
    if Path(os.environ.get("PGHOST", "")) != socket or not socket.is_dir():
        raise ValueError("Start recovery through restore_backup.sh on the private application socket.")
    recovery_id = uuid4().hex[:12]
    database = f"criticalcare_recovered_{recovery_id}"
    role = f"criticalcare_reader_{recovery_id}"
    target = managed_path("recoveries", recovery_id)
    target.mkdir(parents=True, mode=0o700)
    try:
        selected = target / "selected.backup"
        digest = copy_selected(path, selected)
        if trusted_sha256 is not None:
            if not re.fullmatch("[0-9a-f]{64}", trusted_sha256) or digest != trusted_sha256:
                raise ValueError("The selected backup does not match the supplied trusted SHA-256.")
        elif not checksum_receipt(digest).is_file():
            raise ValueError("No local checksum receipt matches this file. Supply an independently saved trusted SHA-256.")
        with selected.open("rb") as stream:
            magic = stream.read(5)
        if magic == b"PGDMP" and selected.stat().st_size <= MAX_DUMP:
            dump = selected
            complete = False
        elif magic[:2] == bytes.fromhex("1f8b"):
            complete = True
            with tarfile.open(selected, "r|gz") as package:
                dump = unpack_backup(package, target)
            selected.unlink()
        else:
            raise ValueError("Choose a native PostgreSQL custom dump or complete application backup.")
        reserve_space(root, max(dump.stat().st_size * 3, expanded_dump_size(dump) * 2))
        with psycopg.connect(dbname="postgres", autocommit=True) as admin:
            provision_recovery(admin, database, role)
            try:
                env = {**os.environ, "PGUSER": role, "PGOPTIONS": "-c statement_timeout=120000 -c lock_timeout=5000"}
                run_native([native_tool("pg_restore"), "--no-owner", "--no-privileges", "--no-tablespaces",
                            "--no-comments", "--no-security-labels",
                            "--no-subscriptions", "--no-publications", "--no-password", "--single-transaction",
                            f"--username={role}", f"--dbname={database}", str(dump)], env=env)
                count, missing = validate_recovery(database, role, target, complete=complete)
                dump.unlink()
            except BaseException:
                remove_recovery(admin, database, role)
                raise
        return database, target, count, missing
    except BaseException:
        shutil.rmtree(target)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--sha256", help="Trusted checksum recorded independently when the backup was created.")
    args = parser.parse_args()
    try:
        database, folder, count, missing = recover(args.backup, trusted_sha256=args.sha256)
    except (ValueError, OSError, psycopg.Error, tarfile.TarError, HTTPException) as exc:
        parser.exit(1, f"Recovery stopped: {exc}\n")
    print(f"Recovered {count} tenders into {database}.")
    print(f"Recovery files: {folder}")
    if missing:
        print(f"{missing} protected originals were unavailable in the backup and current local storage.")
