"""Native restore and interruption tests run on a disposable PostgreSQL 18 cluster."""

from hashlib import sha256
import gzip
import io
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
import psycopg
import pytest
from sqlalchemy import text

from critical_app import operations, recover, reset_data
from critical_app.database import database_engine


@pytest.mark.parametrize("relative", [".runtime", ".runtime/postgres", ".runtime/pg-socket"])
def test_launcher_refuses_linked_runtime_or_postgres_paths(tmp_path, relative):
    root = tmp_path / "desktop"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    launcher = scripts / "local.sh"
    launcher.write_bytes((Path(__file__).resolve().parents[2] / "scripts" / "local.sh").read_bytes())
    other = tmp_path / "other-runtime"
    other.mkdir()
    path = root / relative
    path.parent.mkdir(exist_ok=True)
    path.symlink_to(other, target_is_directory=True)

    result = subprocess.run(
        ["bash", "-ec", 'source "$1"; printf "started\\n"', "local-test", str(launcher)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert "needs a private runtime and PostgreSQL path" in result.stderr
    assert result.stdout == "" and list(other.iterdir()) == []


@pytest.fixture
def private_cluster(monkeypatch):
    # A short socket path also fits macOS's sockaddr_un on a long project path.
    with TemporaryDirectory(prefix="ccops-", dir="/private/tmp") as work:
        root = Path(work)
        socket = root / "pg-socket"
        socket.mkdir(mode=0o700)
        pgdata = root / "test-cluster"
        for key in ("PGOPTIONS", "PGHOSTADDR", "PGSERVICE", "PGPASSWORD", "PGDATABASE"):
            monkeypatch.delenv(key, raising=False)
        for key, value in {"PGHOST": str(socket), "PGPORT": "55433", "PGUSER": "ops_test_owner",
                           "DATABASE_URL": "postgresql+psycopg:///criticalcare_test",
                           "CRITICALCARE_RUNTIME_DIR": work}.items():
            monkeypatch.setenv(key, value)
        database_engine.cache_clear()
        def tool(name, *args):
            return subprocess.run([operations.native_tool(name), *args], check=True, capture_output=True, timeout=60)
        tool("initdb", "-D", pgdata, "--username=ops_test_owner", "--locale=C", "--encoding=UTF8", "--auth-local=trust")
        launcher = Path(__file__).resolve().parents[2] / "scripts" / "local.sh"
        log_options = subprocess.check_output(
            ["/bin/bash", "-c", 'source "$1"; printf "%s" "$PG_LOG_OPTIONS"', "bash", str(launcher)], text=True)
        tool("pg_ctl", "-D", pgdata, "-l", root / "test.log", "-o",
             f"-h '' -p 55433 -k {socket} {log_options}", "-w", "start")
        try:
            tool("createdb", "criticalcare_test")
            command.upgrade(Config("alembic.ini"), "head")
            yield root
        finally:
            if database_engine.cache_info().currsize:
                database_engine().dispose()
                database_engine.cache_clear()
            tool("pg_ctl", "-D", pgdata, "-m", "fast", "-w", "stop")


def test_private_postgres_native_rotation_and_closed_segment_compression(private_cluster):
    with database_engine().connect() as conn:
        path = Path(conn.exec_driver_sql("SELECT pg_current_logfile()").scalar_one())
        conn.exec_driver_sql("DO $$ BEGIN RAISE LOG 'Storage rotation fixture'; END $$")
        # PostgreSQL log filenames have second resolution. Request the native
        # rotation again if the first request falls within the same second.
        deadline = monotonic() + 5
        current = path
        while current == path and monotonic() < deadline:
            assert conn.exec_driver_sql("SELECT pg_rotate_logfile()").scalar_one()
            sleep(0.15)
            current = Path(conn.exec_driver_sql("SELECT pg_current_logfile()").scalar_one())
    assert current != path
    report = operations.clean_disposable()
    pg_logs = private_cluster / "postgres-logs"
    assert report["files_compressed"] >= 1
    assert b"Storage rotation fixture" in gzip.decompress((pg_logs / (path.name + ".gz")).read_bytes())
    assert (pg_logs / current.name).is_file() and not (pg_logs / path.name).exists()


def test_storage_diagnostics_from_public_route_and_readonly_role(private_cluster, monkeypatch):
    monkeypatch.setattr(operations, "PAYLOAD_SAMPLE_LIMIT", 3)
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('fixture','Fixture','https://example.invalid/source');
            INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash)
            VALUES
                ('fixture','https://example.invalid/1','old','{"value":1}','hash-1'),
                ('fixture','https://example.invalid/1','second','{"value":2}','hash-2'),
                ('fixture','https://example.invalid/2','third','{"value":2}','hash-3'),
                ('fixture','https://example.invalid/1','fourth','{"value":1}','hash-1');
            CREATE ROLE storage_reader;
            GRANT SELECT ON source_observations TO storage_reader;
        """)
    app = FastAPI()
    app.include_router(operations.router)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/storage")
        assert response.status_code == 200, response.text
        report = response.json()
    assert report["postgres_bytes"] > 0
    assert report["settings"]["temporary_days"] > 0
    result = report["postgres_diagnostics"]
    assert result["observed_at"] and result["autovacuum_enabled"] and result["track_counts"]
    table = next(row for row in result["tables"] if row["name"] == "source_observations")
    assert table["total_bytes"] == table["table_bytes"] + table["index_bytes"]
    assert table["table_bytes"] > 0 and table["index_bytes"] > 0
    assert {"estimated_dead_rows", "estimated_live_rows", "last_autovacuum", "last_autoanalyze"} <= table.keys()
    index = next(row for row in result["indexes"] if row["name"] == "observations_tender")
    assert index["bytes"] > 0 and index["table_name"] == table["name"]
    assert result["wal"]["scope"] == "cluster"
    assert result["wal"]["retained_bytes"] > 0
    assert result["wal"]["generated_bytes_since_reset"] >= 0 and result["wal"]["stats_reset_at"]
    assert result["observation_payloads"] == {
        "sample_limit": 3, "sampled_rows": 3, "has_older_rows": True,
        "distinct_content_hashes": 3, "repeated_hash_rows": 0,
        "distinct_payloads": 2, "repeated_payload_rows": 1,
    }
    with database_engine().connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        conn.exec_driver_sql("SET LOCAL ROLE storage_reader")
        restricted = operations.postgres_diagnostics(conn)
        assert restricted["wal"]["retained_bytes"] is None
        assert restricted["observation_payloads"] == result["observation_payloads"]


def test_two_backup_formats_restricted_restore_and_restartable_reset(private_cluster, monkeypatch):
    root = private_cluster
    contents = b"Document original for the isolated restore fixture."
    digest = sha256(contents).hexdigest()
    original = root / "documents" / digest[:2] / digest
    original.parent.mkdir(parents=True)
    original.write_bytes(contents)
    ephemeral = root / "temporary" / "download.part"
    ephemeral.parent.mkdir()
    ephemeral.write_bytes(b"staged")
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('fixture','Fixture','https://example.invalid/source');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('fixture','test-id','Test tender','fixture','https://example.invalid/notice');
            UPDATE storage_settings SET temporary_days=11, backup_retention=2;
            INSERT INTO scans (mode,status,finished_at) VALUES ('quick','completed',now()-interval '35 days');
            INSERT INTO scan_events(scan_id,kind,detail) SELECT id,'scan','Old fixture event' FROM scans;
        """)
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,'html',:size,'{}')
        """), {"digest": digest, "size": len(contents)})
    assert operations.clear_old_scan_history() == {"events_removed": 1}
    database = operations.create_backup("database")
    complete = operations.create_backup("complete")
    assert all(operations.checksum_receipt(x["sha256"]).is_file() for x in (database, complete))
    for backup in (database, complete):
        if backup["kind"] == "complete":
            original.unlink()
        database_name, dest, count, missing = recover.recover(root / "backups" / backup["filename"])
        assert count == 1 and missing == 0
        assert (dest / "documents" / digest[:2] / digest).read_bytes() == contents
        role = "criticalcare_reader_" + database_name.removeprefix("criticalcare_recovered_")
        with psycopg.connect(dbname=database_name, user=role) as conn:
            assert conn.execute("""
                SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,
                    has_database_privilege(current_user,current_database(),'create')
                FROM pg_roles WHERE rolname=current_user
            """).fetchone() == (False, False, False, False, False, False)
            assert conn.execute("SELECT tableowner FROM pg_tables WHERE schemaname='public' AND tablename='tenders'").fetchone() == (role,)
    original.write_bytes(contents)
    with pytest.raises(ValueError, match="Confirmation"):
        reset_data.prepare("reset", False)
    assert not (root / reset_data.PENDING).exists()
    reset_data.prepare(reset_data.CONFIRMATION, True)
    mark = reset_data.complete_step
    with monkeypatch.context() as patch:
        def interrupt_after_backup(state, step):
            if step == "Backup choice completed":
                raise InterruptedError("Simulated stop after the native backup was committed")
            mark(state, step)
        patch.setattr(reset_data, "complete_step", interrupt_after_backup)
        with pytest.raises(InterruptedError):
            reset_data.reset_offline()
    def interrupt(state, step):
        if step == "Selected records removed":
            raise InterruptedError("Simulated stop after committed truncation")
        mark(state, step)
    with monkeypatch.context() as patch:
        patch.setattr(reset_data, "complete_step", interrupt)
        with pytest.raises(InterruptedError):
            reset_data.reset_offline()
    assert original.is_file() and (root / reset_data.PENDING).exists()
    result = reset_data.reset_offline()
    assert result["steps"] == list(reset_data.STEPS)
    assert result["file_bytes_removed"] == len(contents) + 6
    assert not original.exists() and not ephemeral.exists()
    assert (root / "backups" / result["backup_file"]).is_file()
    assert (root / "backups" / database["filename"]).is_file()
    assert reset_data.read_journal(reset_data.FINAL)["completed_at"]
    assert not (root / reset_data.PENDING).exists()
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM sources").scalar_one() == 1
        assert conn.exec_driver_sql("SELECT temporary_days FROM storage_settings").scalar_one() == 11
        assert conn.exec_driver_sql("SELECT count(*) FROM local_backups").scalar_one() == 3
        for table in reset_data.TABLES:
            assert conn.exec_driver_sql("SELECT count(*) FROM " + table).scalar_one() == 0


def test_backup_path_and_reset_refuse_symlinks(tmp_path, monkeypatch):
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path / "private"))
    root = operations.root_dir()
    external = tmp_path / "external"
    external.mkdir()
    (root / "backups").symlink_to(external)
    with pytest.raises(ValueError, match="symbolic"):
        operations.backup_path("file.dump")
    (root / "temporary").mkdir()
    (root / "temporary" / "link").symlink_to(external)
    with pytest.raises(ValueError, match="symbolic"):
        list(reset_data.managed_files(("temporary",)))
    assert external.is_dir()


def test_foreign_backup_requires_independent_checksum_before_any_sql(tmp_path, monkeypatch):
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("PGHOST", str(tmp_path / "pg-socket"))
    (tmp_path / "pg-socket").mkdir()
    archive = tmp_path / "unknown.dump"
    archive.write_bytes(b"PGDMP test fixture")
    with pytest.raises(ValueError, match="No local checksum"):
        recover.recover(archive)
    with pytest.raises(ValueError, match="does not match"):
        recover.recover(archive, trusted_sha256="0" * 64)
    assert not list((tmp_path / "recoveries").iterdir())


@pytest.mark.parametrize("name,typeflag", [("../file",tarfile.REGTYPE), ("database.dump",tarfile.SYMTYPE)])
def test_recovery_archive_rejects_unexpected_members(tmp_path, name, typeflag):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as package:
        info = tarfile.TarInfo(name)
        info.type = typeflag
        package.addfile(info)
    archive.seek(0)
    with tarfile.open(fileobj=archive) as package, pytest.raises(ValueError):
        recover.unpack_backup(package, tmp_path)
    assert not list(tmp_path.iterdir())


def test_recovery_caps_and_digest_are_checked(tmp_path, monkeypatch):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as package:
        member = tarfile.TarInfo("database.dump")
        member.size = 3
        package.addfile(member, io.BytesIO(b"aaa"))
    archive.seek(0)
    monkeypatch.setattr(recover, "MAX_ARCHIVE", 2)
    with tarfile.open(fileobj=archive) as package, pytest.raises(ValueError, match="limits"):
        recover.unpack_backup(package, tmp_path)
    assert not list(tmp_path.iterdir())
