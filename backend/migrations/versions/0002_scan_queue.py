"""Durable, fenced listing-page queue and historical scan events."""
from alembic import op

revision = '0002_scan_queue'
down_revision = '0001_foundation'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE scans (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(), mode text NOT NULL CHECK (mode IN ('quick','deep','verify')),
            status text NOT NULL CHECK (status IN ('queued','running','paused','completed','partial','failed','cancelled')),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(), finished_at timestamptz
        );
        CREATE UNIQUE INDEX one_active_scan ON scans ((true)) WHERE status IN ('queued','running','paused');
        CREATE INDEX scan_recency ON scans(started_at DESC);
        CREATE TABLE scan_sources (
            scan_id uuid REFERENCES scans, source_key text REFERENCES sources, supported boolean NOT NULL,
            PRIMARY KEY(scan_id,source_key)
        );
        CREATE TABLE scan_hosts (
            host text PRIMARY KEY, lease_token uuid, lease_until timestamptz,
            next_allowed timestamptz, block_code text,
            CHECK ((lease_token IS NULL) = (lease_until IS NULL))
        );
        CREATE TABLE scan_pages (
            scan_id uuid NOT NULL, source_key text NOT NULL, page_key text NOT NULL,
            page_number int NOT NULL CHECK(page_number > 0), url text NOT NULL, host text NOT NULL REFERENCES scan_hosts,
            status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','paused','deferred','completed','failed','cancelled')),
            attempts int NOT NULL DEFAULT 0, first_attempt timestamptz, last_attempt timestamptz,
            lease_token uuid, lease_until timestamptz, worker_id uuid,
            completed_at timestamptz, content_fingerprint text, parser_version text, tender_ids text[],
            candidates int NOT NULL DEFAULT 0, observation_count int NOT NULL DEFAULT 0, byte_length bigint NOT NULL DEFAULT 0,
            error_code text, detail text, http_status int, retry_at timestamptz, retryable boolean NOT NULL DEFAULT false,
            PRIMARY KEY(scan_id,source_key,page_key), UNIQUE(scan_id,source_key,page_number),
            FOREIGN KEY(scan_id,source_key) REFERENCES scan_sources,
            CHECK ((status='running') = (lease_token IS NOT NULL)),
            CHECK ((status='running') = (lease_until IS NOT NULL)),
            CHECK ((status='completed') = (completed_at IS NOT NULL))
        );
        CREATE INDEX scan_claim ON scan_pages(scan_id,status,page_number);
        CREATE TABLE scan_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, scan_id uuid NOT NULL REFERENCES scans,
            at timestamptz NOT NULL DEFAULT clock_timestamp(), source_key text REFERENCES sources,
            page_number int, kind text NOT NULL, detail text NOT NULL,
            error_code text, http_status int, attempt int, retry_at timestamptz
        );
        CREATE INDEX scan_activity ON scan_events(scan_id,id DESC);
        CREATE TABLE scan_workers (id uuid PRIMARY KEY, seen_at timestamptz NOT NULL);
        CREATE TABLE scan_assistance (
            scan_id uuid NOT NULL, source_key text NOT NULL, page_key text NOT NULL,
            detected_at timestamptz NOT NULL DEFAULT clock_timestamp(), reason text NOT NULL,
            PRIMARY KEY(scan_id,source_key,page_key),
            FOREIGN KEY(scan_id,source_key,page_key) REFERENCES scan_pages
        );
    """)


def downgrade():
    op.execute('DROP TABLE scan_assistance,scan_workers,scan_events,scan_pages,scan_hosts,scan_sources,scans')
