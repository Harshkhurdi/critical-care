"""Keep publisher-authorized revalidation scoped to one saved listing route."""

from alembic import op

revision = "0040_portal_route_revalidation"
down_revision = "0039_jammu_listing_recheck"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE portal_route_revalidations (
            id uuid PRIMARY KEY,
            host text NOT NULL REFERENCES scan_hosts(host),
            scan_id uuid NOT NULL,
            source_key text NOT NULL,
            page_key text NOT NULL,
            url text NOT NULL,
            original_block_code text NOT NULL,
            permission_url text NOT NULL,
            permission_summary text NOT NULL,
            state text NOT NULL CHECK (state IN ('checking','validated','failed','revoked')),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            checked_at timestamptz,
            expires_at timestamptz,
            error_code text,
            detail text,
            observation_count integer CHECK (observation_count >= 0),
            fingerprint text CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
            FOREIGN KEY (scan_id, source_key, page_key) REFERENCES scan_pages(scan_id, source_key, page_key),
            CHECK ((state='checking')=(checked_at IS NULL)),
            CHECK (state<>'validated' OR
                (expires_at IS NOT NULL AND expires_at>checked_at AND fingerprint IS NOT NULL))
        );
        CREATE INDEX portal_route_latest ON portal_route_revalidations
            (host,source_key,page_key,url,started_at DESC,id DESC);
        CREATE INDEX portal_revalidation_host_latest ON portal_route_revalidations (host,started_at DESC);
    """)


def downgrade():
    op.execute("DROP TABLE portal_route_revalidations")
