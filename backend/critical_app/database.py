"""The API and migration runner share one loopback-only PostgreSQL configuration."""

import os
from functools import cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url


def _worker_limit(name: str, default: int, maximum: int) -> int:
    value = os.getenv(name, str(default))
    if not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= maximum:
        raise ValueError(f"{name} must be an integer between 1 and {maximum}.")
    return int(value)


# Leave connections available for the verifier pool, heartbeats and housekeeping.
MAX_CONCURRENT_HOSTS = _worker_limit("CRITICALCARE_MAX_CONCURRENT_HOSTS", 8, 16)
VERIFY_WORKERS = _worker_limit("CRITICALCARE_VERIFY_WORKERS", 2, 3)
_HOST_ADMISSION_LOCK = 712054310


def host_slot_available(conn) -> bool:
    """Check capacity in the transaction about to acquire a new scan_hosts lease.

    Accept a psycopg or SQLAlchemy connection. A competing admission must back
    off without waiting. Keep the lock through the host row update and commit
    before fetching. The second statement needs a fresh READ COMMITTED snapshot.
    """
    execute = getattr(conn, "exec_driver_sql", conn.execute)
    if not execute(f"SELECT pg_try_advisory_xact_lock({_HOST_ADMISSION_LOCK})").fetchone()[0]:
        return False
    leased = execute("SELECT count(*) FROM scan_hosts WHERE lease_until>clock_timestamp()").fetchone()[0]
    return leased < MAX_CONCURRENT_HOSTS


def lock_host_renewals(conn) -> None:
    """Fence a short psycopg renewal transaction before locking any rows.

    An admission must not count an expiring lease as free while its extension
    is still uncommitted. Renewals can run together. A new admission backs off
    while they commit. Bound lock waits and check both expiries after the lock.
    """
    conn.execute("SET LOCAL lock_timeout = '3s'")
    conn.execute(f"SELECT pg_advisory_xact_lock_shared({_HOST_ADMISSION_LOCK})")


def database_url() -> URL:
    url = make_url(os.getenv("DATABASE_URL", "postgresql:///criticalcare_tenders"))
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise ValueError("Set DATABASE_URL to the local PostgreSQL database.")
    # libpq accepts environment or query-string overrides for connection routing.
    if any(key in url.query for key in ("service", "hostaddr", "dbname")) or any(
        os.environ.get(key) for key in ("PGSERVICE", "PGHOSTADDR")
    ):
        raise ValueError("Use the local PostgreSQL host or socket directly.")
    for host in (url.host, url.query.get("host"), os.environ.get("PGHOST")):
        if host and (not isinstance(host, str) or "," in host or (
            host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("/")
        )):
            raise ValueError("The database must use loopback or a local Unix socket.")
    if not url.database or "=" in url.database or "://" in url.database:
        raise ValueError("Set a local PostgreSQL database name.")
    return url.set(drivername="postgresql+psycopg")


@cache
def database_engine() -> Engine:
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        pool_size=12,
        max_overflow=12,
        pool_timeout=3,
        connect_args={"connect_timeout": 3, "application_name": "criticalcare"},
        hide_parameters=True,
    )
