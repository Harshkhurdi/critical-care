"""Small database readiness readings for local startup."""

from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import Connection, text


class OverviewSummary(BaseModel):
    schema_ready: bool
    evaluated_at: datetime
    registered_sources: int
    worker_heartbeat_recent: bool


def read_overview_summary(conn: Connection) -> OverviewSummary:
    row = conn.execute(text("""
        SELECT transaction_timestamp() AS evaluated_at,
            (SELECT count(*) FROM sources) AS registered_sources,
            EXISTS (
                SELECT FROM scan_workers WHERE seen_at > now() - interval '45 seconds'
            ) AS worker_heartbeat_recent
    """)).mappings().one()
    return OverviewSummary(schema_ready=True, **row)
