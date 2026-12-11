"""Exercise the storage worker with isolated files, database rows, and service pipes."""

from datetime import UTC, datetime, timedelta
import gzip
from hashlib import sha256
import io
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from sqlalchemy import text

from critical_app import operations
from critical_app.database import database_engine
from critical_app.service_logs import write_service_log
from critical_app.storage_lifecycle import cleanup_files
from .test_foundation import client, migrate, test_schema


def put(root, name, contents, age=0):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    stamp = (datetime.now(UTC) - timedelta(days=age)).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def settings(**overrides):
    values = operations.Settings(temporary_days=2, backup_retention=5, backup_interval_hours=0).model_dump()
    return {**values, **overrides}


def test_evidence_safe_expiry_lru_and_open_worker_files(tmp_path):
    root = tmp_path / "private"
    documents = {}
    copies = []
    originals = []
    for index, age in enumerate((3, 1, 12, 14)):
        contents = f"original {index}".encode()
        digest = sha256(contents).hexdigest()
        # The fourth file is the only intact copy. Its purported original differs.
        originals.append(put(root, f"documents/{digest[:2]}/{digest}", b"bad bytes!" if index == 3 else contents))
        copies.append(put(root, f"document-cache/{digest}.cache", contents, age))
        documents[digest] = {"pinned": index == 2, "bytes": len(contents)}
    abandoned = put(root, "downloads/interrupted.part", b"download", 3)
    fresh = put(root, "downloads/in-progress.part", b"fresh")
    held = put(root, "ocr-temp/worker.tmp", b"open", 4)
    browser = put(root, "browser-sessions/closed-cache/unused.cache", b"discard", 8)
    profile = put(root, "browser-sessions/profile/checkpoint.cache", b"session", 30)
    external = put(tmp_path, "outside/escaped.part", b"target", 30)
    (root / "downloads" / "symlink.part").symlink_to(external)
    (root / "downloads" / "external").symlink_to(external.parent)
    original_bytes = sum(p.stat().st_size for p in originals + copies)
    with held.open("rb"):
        report = cleanup_files(root, settings(original_budget_bytes=original_bytes - copies[0].stat().st_size,
                                              temporary_budget_bytes=1), documents)
    assert report["files_removed"] == 3
    assert report["reclaimed_bytes"] == len(b"original 0downloaddiscard")
    assert not abandoned.exists() and not browser.exists() and not copies[0].exists()
    assert all(p.exists() for p in [*originals, *copies[1:], held, fresh, profile, external])
    assert (root / "downloads" / "symlink.part").is_symlink()
    assert cleanup_files(root, settings(), documents)["files_removed"] == 1  # abandoned OCR, now closed


def test_rotated_service_and_postgres_logs_remain_lossless(tmp_path):
    payload = b"0123456789" * 9
    log_path = tmp_path / "web.log"
    log_path.write_bytes(b"start")
    write_service_log(io.BufferedReader(io.BytesIO(payload)), log_path, segment_bytes=64)
    previous = list((tmp_path / "log-archive").glob("*.log"))
    assert len(previous) == 1
    pg = "postgres-logs/postgresql-2026-10-02_230000.log"
    closed_pg = put(tmp_path, pg, b"closed postgres segment" * 10, 2)
    active_pg = put(tmp_path, "postgres-logs/postgresql-2026-10-03_230000.log", b"active", 2)
    report = cleanup_files(tmp_path, settings(), {}, postgres_current=active_pg.name)
    assert report["files_compressed"] == 2
    assert gzip.decompress(previous[0].with_suffix(".log.gz").read_bytes()) + log_path.read_bytes() == b"start" + payload
    assert gzip.decompress(closed_pg.with_suffix(".log.gz").read_bytes()) == b"closed postgres segment" * 10
    assert active_pg.read_bytes() == b"active"
    cleanup_files(tmp_path, settings(logs_cache_budget_bytes=1), {}, postgres_current=active_pg.name)
    assert not list(tmp_path.rglob("*.gz")) and active_pg.is_file() and log_path.is_file()


def test_cleanup_resumes_after_gzip_publication_and_preserves_unknown_bytes(tmp_path):
    raw = put(tmp_path, "log-archive/backend-" + "a"*32 + ".log", b"closed log" * 50)
    archived = raw.with_suffix(".log.gz")
    archived.write_bytes(gzip.compress(raw.read_bytes()))
    contents = b"real original"
    digest = sha256(contents).hexdigest()
    original = put(tmp_path, f"documents/{digest[:2]}/{digest}", contents, 10)
    mislabeled = put(tmp_path, f"document-cache/{digest}.cache", b"unrelated bytes", 10)
    docs = {digest: {"bytes": len(contents), "pinned": False}}
    result = cleanup_files(tmp_path, settings(original_budget_bytes=1), docs)
    assert result["reclaimed_bytes"] == len(b"closed log" * 50)
    assert not raw.exists() and gzip.decompress(archived.read_bytes()) == b"closed log" * 50
    assert original.read_bytes() == contents and mislabeled.read_bytes() == b"unrelated bytes"


def test_launcher_reports_service_pid_and_drains_its_pipe(tmp_path):
    starter = Path(__file__).resolve().parents[2] / "scripts" / "spawn_local.py"
    pidfile, logfile = tmp_path / "worker.pid", tmp_path / "worker.log"
    subprocess.run([sys.executable, str(starter), str(pidfile), str(logfile), sys.executable, "-c",
                    "import os,sys; print(os.getpid()); print('final stderr', file=sys.stderr)"], check=True, timeout=10)
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if logfile.exists() and len(logfile.read_text().splitlines()) == 2:
            break
        sleep(0.05)
    assert set(logfile.read_text().splitlines()) == {pidfile.read_text().strip(), "final stderr"}


def test_public_storage_settings_pins_and_scheduled_worker(test_schema, client, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    contents = b"official evidence"
    digest = sha256(contents).hexdigest()
    original = put(tmp_path, f"documents/{digest[:2]}/{digest}", contents, 20)
    duplicate = put(tmp_path, f"document-cache/{digest}.cache", contents, 20)
    with database_engine().begin() as conn:
        conn.execute(text("""INSERT INTO document_files(digest,bytes,kind,findings)
            VALUES (:hash,:size,'pdf','{}')"""), {"hash": digest, "size": len(contents)})
    first = client.get("/storage").json()
    assert {key: value["limit_bytes"] for key, value in first["budgets"].items()} == {
        "temporary": 2 * 1024**3, "originals": 5 * 1024**3, "logs_cache": 1024**3}
    assert first["settings"]["disposable_days"] == 7 and not first["daily_samples"]
    base = {"temporary_days": 2, "backup_retention": 4, "backup_interval_hours": 0}
    assert client.put("/storage/settings", json={**base, "original_budget_bytes": 1}).status_code == 200
    assert client.put("/storage/settings", json=base).json()["original_budget_bytes"] == 1
    assert client.put("/storage/settings", json={**base, "logs_cache_budget_bytes": -1}).status_code == 422
    assert client.put(f"/storage/documents/{digest}/pin", json={"pinned": True}).json() == {"digest": digest, "pinned": True}
    assert client.get("/storage/documents").json()["documents"][0]["protection_reasons"] == ["Canonical original", "Pinned by user"]
    assert client.get("/storage/documents?offset=1").json() == {"total": 1, "documents": []}
    assert client.put("/storage/documents/" + "0"*64 + "/pin", json={"pinned": True}).status_code == 404
    assert operations.clean_disposable(scheduled=True)["files_removed"] == 0 and duplicate.exists()
    report = client.get("/storage").json()
    assert report["protected_documents"]["pinned_count"] == 1 and "Protected originals alone" in report["warnings"][0]
    assert len(report["daily_samples"]) == 1 and report["daily_samples"][0]["protected_bytes"] == len(contents)
    assert client.put(f"/storage/documents/{digest}/pin", json={"pinned": False}).json()["pinned"] is False
    assert operations.clean_disposable(scheduled=True)["files_removed"] == 0
    assert client.post("/storage/cleanup").json()["reclaimed_bytes"] == len(contents)
    assert not duplicate.exists() and original.read_bytes() == contents
    final = client.get("/storage").json()
    assert len(final["daily_samples"]) == 1 and final["activity"][0]["bytes"] == len(contents)
    assert client.get("/storage/documents").json()["documents"][0]["protection_reasons"] == ["Canonical original"]
