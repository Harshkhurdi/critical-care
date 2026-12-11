"""The API and migration runner share one loopback-only PostgreSQL configuration."""

import os
from functools import cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url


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
        pool_size=4,
        max_overflow=4,
        pool_timeout=3,
        connect_args={"connect_timeout": 3, "application_name": "criticalcare"},
        hide_parameters=True,
    )
