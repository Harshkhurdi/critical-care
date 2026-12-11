"""A pipe reader for service stdout/stderr. The launcher records the service PID."""

import os
from pathlib import Path
import stat
import sys
from uuid import uuid4


SERVICE_LOGS = ("backend.log", "web.log", "worker.log")
SEGMENT_BYTES = 16 * 1024**2


def write_service_log(stream, path, segment_bytes=SEGMENT_BYTES):
    if path.name not in SERVICE_LOGS or path.parent.is_symlink():
        raise ValueError("Unknown service log location.")
    archive = path.parent / "log-archive"
    archive.mkdir(mode=0o700, exist_ok=True)
    if archive.is_symlink():
        raise ValueError("The log archive must be a private directory.")
    # One writer owns this log, and the launcher serializes service startup.
    # Every published archive is closed. EOF follows the service's last write.
    handle = None
    try:
        for chunk in iter(lambda: stream.read1(64 * 1024), b""):
            while chunk:
                if handle is None:
                    fd = os.open(path, os.O_APPEND | os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        os.close(fd)
                        raise ValueError("Unsafe service log path.")
                    handle = os.fdopen(fd, "ab", buffering=0)
                remaining = max(0, segment_bytes - handle.tell())
                if remaining:
                    count = handle.write(chunk[:remaining])
                    chunk = chunk[count:]
                if handle.tell() >= segment_bytes:
                    handle.close()
                    handle = None
                    path.rename(archive / f"{path.stem}-{uuid4().hex}.log")
    finally:
        if handle:
            handle.close()


def archive_postgres_startup_log(path):
    """The launcher holds the service lock and confirmed PostgreSQL is stopped."""
    if path.name != "postgres.log" or path.parent.is_symlink():
        raise ValueError("Unknown PostgreSQL startup log.")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Unsafe PostgreSQL startup log path.")
    if not info.st_size:
        return
    archive = path.parent / "log-archive"
    archive.mkdir(mode=0o700, exist_ok=True)
    if archive.is_symlink():
        raise ValueError("The log archive must be a private directory.")
    path.rename(archive / f"postgres-{uuid4().hex}.log")


if __name__ == "__main__":
    if sys.argv[1] == "--archive-postgres-startup":
        archive_postgres_startup_log(Path(sys.argv[2]))
    else:
        write_service_log(sys.stdin.buffer, Path(sys.argv[1]))
