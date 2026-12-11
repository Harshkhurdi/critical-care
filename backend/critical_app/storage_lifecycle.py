"""Inventory private storage and remove closed, explicitly disposable files."""

from dataclasses import dataclass
import fcntl
import gzip
from hashlib import file_digest
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from tempfile import NamedTemporaryFile
from time import time

from critical_app.service_logs import SERVICE_LOGS

TEMP_DIRS = ("downloads", "temporary", "ocr-temp")
CACHE_DIR = "document-cache"
BROWSER_DIR = "browser-sessions"
PG_LOG_DIR = "postgres-logs"
LOG_DIR = "log-archive"
PG_LOG = re.compile(r"postgresql-\d{4}-\d{2}-\d{2}_\d{6}\.log(?:\.gz)?")
SERVICE_ARCHIVE = re.compile(r"(?:worker|backend|web|postgres)-[a-f0-9]{32}\.log(?:\.gz)?")


@dataclass(frozen=True)
class Entry:
    path: Path
    info: os.stat_result
    bucket: str
    kind: str

    @property
    def last_access(self):
        return max(self.info.st_mtime, self.info.st_atime)


def files(root, folder):
    """Stay on the runtime device and skip all links and special files."""
    base = root / folder
    device = root.stat().st_dev
    stack = [base]
    while stack:
        directory = stack.pop()
        try:
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_dev != device or directory.is_mount():
                continue
            with os.scandir(directory) as children:
                for child in children:
                    try:
                        info = child.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if info.st_dev != device:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        stack.append(Path(child.path))
                    elif stat.S_ISREG(info.st_mode):
                        yield Path(child.path), info
        except FileNotFoundError:
            continue


def inventory(root):
    entries = []
    folders = {
        **dict.fromkeys(TEMP_DIRS, "temporary"), "documents": "originals", CACHE_DIR: "originals",
        BROWSER_DIR: "logs_cache", LOG_DIR: "logs_cache", PG_LOG_DIR: "logs_cache",
    }
    for folder, bucket in folders.items():
        for path, info in files(root, folder):
            kind = "protected"
            # Files outside these narrowly defined staging/archive paths count
            # against usage but cannot be removed by the online worker.
            flat = path.parent == root / folder
            if flat and folder in TEMP_DIRS:
                if path.suffix in {".tmp", ".part", ".crdownload"}:
                    kind = "unfinished"
                elif path.suffix == ".cache":
                    kind = "temporary"
            elif flat and folder == CACHE_DIR and re.fullmatch(r"[0-9a-f]{64}\.cache", path.name):
                kind = "duplicate"
            elif folder == BROWSER_DIR and path.parent == root / folder / "closed-cache" and path.suffix == ".cache":
                kind = "browser"
            elif flat and folder in {LOG_DIR, PG_LOG_DIR} and path.name.startswith(".compress-") and path.suffix == ".writing":
                kind = "unfinished"
            elif ((flat and folder == LOG_DIR and SERVICE_ARCHIVE.fullmatch(path.name))
                    or (flat and folder == PG_LOG_DIR and PG_LOG.fullmatch(path.name))):
                kind = "archive" if path.suffix == ".gz" else "raw_log"
            entries.append(Entry(path, info, bucket, kind))
    for name in (*SERVICE_LOGS, "postgres.log"):
        path = root / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            entries.append(Entry(path, info, "logs_cache", "protected"))
    return entries


def budgets(entries, settings):
    totals = {bucket: 0 for bucket in ("temporary", "originals", "logs_cache")}
    for entry in entries:
        totals[entry.bucket] += entry.info.st_size
    limits = {"temporary": settings["temporary_budget_bytes"], "originals": settings["original_budget_bytes"],
              "logs_cache": settings["logs_cache_budget_bytes"]}
    return {name: {"used_bytes": size, "limit_bytes": limits[name], "over_budget_bytes": max(0, size - limits[name])}
            for name, size in totals.items()}


def closed_files(entries):
    """macOS lsof also sees older writers that predate the file-lock protocol."""
    executable = shutil.which("lsof") or "/usr/sbin/lsof"
    for start in range(0, len(entries), 128):
        batch = entries[start:start + 128]
        try:
            result = subprocess.run([executable, "-nP", "-FfDi", "--", *(e.path for e in batch)],
                                    capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode not in {0, 1} or result.stderr:
            continue
        # Paths can have aliases (for example /var and /private/var on macOS).
        # Identify a descriptor by its device and inode. An incomplete lsof
        # response cannot authorize disposal of any member of this batch.
        opened = set()
        descriptors = 0
        device = None
        try:
            for line in result.stdout.splitlines():
                if line.startswith(b"f"):
                    descriptors += 1
                    device = None
                elif line.startswith(b"D"):
                    device = int(line[1:], 16)
                elif line.startswith(b"i") and device is not None:
                    opened.add((device, int(line[1:])))
                    descriptors -= 1
                    device = None
        except ValueError:
            continue
        if descriptors or (result.returncode == 0 and not opened):
            continue
        for entry in batch:
            if (entry.info.st_dev, entry.info.st_ino) not in opened:
                yield entry


def duplicate_is_disposable(root, entry, documents):
    digest = entry.path.stem
    record = documents.get(digest)
    if not record or record["pinned"]:
        return False
    original = root / "documents" / digest[:2] / digest
    if original.parent.is_symlink() or original.parent.parent.is_symlink():
        return False
    try:
        fd = os.open(original, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(fd)
            return (stat.S_ISREG(info.st_mode) and info.st_size == record["bytes"]
                    and file_digest(source, "sha256").hexdigest() == digest)
    except OSError:
        return False


def compress_source(source, entry, directory):
    """Publish complete gzip data before unlinking a closed raw segment."""
    target = entry.path.name + ".gz"
    try:
        previous = os.open(target, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
    except FileNotFoundError:
        pass
    else:
        # If the worker stopped after publication, reuse the existing archive
        # only if its decoded contents exactly match. Preserve conflicting logs.
        with os.fdopen(previous, "rb") as handle:
            if not stat.S_ISREG(os.fstat(previous).st_mode):
                return None
            with gzip.GzipFile(fileobj=handle, mode="rb") as archived:
                try:
                    while block := source.read(65536):
                        if archived.read(len(block)) != block:
                            return None
                    if archived.read(1):
                        return None
                except (OSError, EOFError):
                    return None
        return entry.info.st_size
    with NamedTemporaryFile(dir=entry.path.parent, prefix=".compress-", suffix=".writing", delete=False) as staged:
        try:
            with gzip.GzipFile(fileobj=staged, mode="wb", filename="", compresslevel=5) as output:
                shutil.copyfileobj(source, output)
            staged.flush()
            os.fsync(staged.fileno())
            os.utime(staged.fileno(), ns=(entry.info.st_atime_ns, entry.info.st_mtime_ns))
            # The storage operation lock serializes publication of gzip files.
            os.rename(Path(staged.name).name, target, src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
            return entry.info.st_size - staged.tell()
        finally:
            Path(staged.name).unlink(missing_ok=True)


def consume(root, entry, *, compress=False):
    """Keep a lock from identity verification through unlink or atomic gzip publication."""
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, flags)
    try:
        for part in entry.path.parent.relative_to(root).parts:
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(entry.path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as source:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.path.samestat(info, entry.info)
                    or info.st_mtime_ns != entry.info.st_mtime_ns or info.st_size != entry.info.st_size):
                return None
            saved = info.st_size
            if entry.kind == "duplicate" and file_digest(source, "sha256").hexdigest() != entry.path.stem:
                return None
            if compress:
                saved = compress_source(source, entry, directory)
                if saved is None:
                    return None
            current = os.stat(entry.path.name, dir_fd=directory, follow_symlinks=False)
            if not os.path.samestat(info, current) or current.st_mtime_ns != info.st_mtime_ns:
                return None
            os.unlink(entry.path.name, dir_fd=directory)
            return saved
    except OSError:
        return None
    finally:
        os.close(directory)


def cleanup_files(root, settings, documents, *, postgres_current=None):
    entries = inventory(root)
    now = time()
    # PostgreSQL itself chooses the active log. Only process collector logs when
    # its current log is positively identified. Other open descriptors also win.
    removed = compressed = reclaimed = 0
    raw = [e for e in entries if e.kind == "raw_log" and (e.path.parent.name != PG_LOG_DIR
           or (postgres_current and e.path.name != postgres_current))]
    for e in closed_files(raw):
        saved = consume(root, e, compress=True)
        if saved is not None:
            compressed += 1
            reclaimed += saved
    if compressed:
        entries = inventory(root)
    limits = budgets(entries, settings)
    used = {name: row["used_bytes"] for name, row in limits.items()}
    eligible = (e for e in entries if e.kind not in {"protected", "raw_log"})
    ordered = sorted(eligible, key=lambda e: (e.last_access, e.path))
    for e in closed_files(ordered):
        limit = limits[e.bucket]["limit_bytes"]
        if e.kind in {"unfinished", "temporary"}:
            days = settings["temporary_days"]
        elif e.kind == "archive":
            days = settings["log_retention_days"]
        else:
            days = settings["disposable_days"]
        cutoff = now - days * 86400
        # Downloads may pause between writes. Fresh partial files stay until
        # the grace period expires even under pressure.
        if e.kind == "unfinished" and e.info.st_mtime >= cutoff:
            continue
        age_clock = e.info.st_mtime if e.kind in {"unfinished", "archive"} else e.last_access
        if age_clock >= cutoff and used[e.bucket] <= limit:
            continue
        if e.kind == "duplicate" and not duplicate_is_disposable(root, e, documents):
            continue
        saved = consume(root, e)
        if saved is not None:
            removed += 1
            used[e.bucket] -= saved
            reclaimed += saved
    return {"reclaimed_bytes": max(0, reclaimed), "files_removed": removed, "files_compressed": compressed}
