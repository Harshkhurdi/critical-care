"""Separate reviewed route failures from host request pacing and policy."""

from alembic import op

revision = "0044_portal_listing_holds"
down_revision = "0043_submission_safety"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION scan_listing_method(source_key text, page_key text)
        RETURNS text LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE RETURN CASE
            WHEN source_key IN ('gem', 'gem-global', 'bfuhs')
              OR (source_key='bps-gmc' AND page_key<>'procurement-news:1')
              OR starts_with(page_key, 'closing-week:')
              OR (page_key='latest-home' AND source_key IN ('chandigarh-etenders','jk-etenders'))
            THEN 'POST' ELSE 'GET' END;

        CREATE TABLE portal_listing_holds (
            host text NOT NULL REFERENCES scan_hosts(host),
            source_key text NOT NULL CHECK (source_key <> ''),
            page_key text NOT NULL CHECK (page_key <> ''),
            url text NOT NULL CHECK (url LIKE 'https://%'),
            method text NOT NULL CHECK (method IN ('GET','POST')),
            block_code text NOT NULL CHECK (block_code IN ('CAPTCHA_REQUIRED','ACCESS_DENIED')),
            first_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            cooldown_until timestamptz NOT NULL,
            cleared_at timestamptz,
            PRIMARY KEY (host,source_key,page_key,url,method)
        );
        CREATE INDEX portal_listing_holds_uncleared ON portal_listing_holds(host, cooldown_until)
            WHERE cleared_at IS NULL;

        -- A legacy page_failed event describes the checkpoint, but may have
        -- come from robots.txt or another request made inside that checkpoint.
        -- Keep all existing host policy and migrate only explicit route evidence.
        WITH observed AS (
            SELECT p.host,p.source_key,p.page_key,p.url,e.error_code AS block_code,e.at,e.id,h.next_allowed,
                min(e.at) OVER (PARTITION BY p.host,p.source_key,p.page_key,p.url) AS first_seen_at
            FROM scan_pages p
            JOIN scan_hosts h ON h.host=p.host
            JOIN scan_events e ON e.scan_id=p.scan_id AND e.source_key=p.source_key
              AND e.page_number=p.page_number AND e.kind='route_restricted'
            WHERE e.attempt BETWEEN 1 AND p.attempts
              AND e.error_code IN ('CAPTCHA_REQUIRED','ACCESS_DENIED')
              AND (e.http_status IS NULL OR e.http_status IN (200,403))
              AND p.url LIKE 'https://%' AND split_part(p.url,'/',3)=p.host
        ), latest AS (
            SELECT DISTINCT ON (host,source_key,page_key,url) * FROM observed
            ORDER BY host,source_key,page_key,url,at DESC,id DESC
        )
        INSERT INTO portal_listing_holds
            (host,source_key,page_key,url,method,block_code,first_seen_at,last_seen_at,cooldown_until,cleared_at)
        SELECT a.host,a.source_key,a.page_key,a.url,scan_listing_method(a.source_key,a.page_key),a.block_code,
            a.first_seen_at,a.at,greatest(a.next_allowed,a.at+interval '30 minutes'),
            (SELECT min(p.completed_at) FROM scan_pages p WHERE p.host=a.host AND p.source_key=a.source_key
                AND p.page_key=a.page_key AND p.url=a.url AND p.completed_at>a.at)
        FROM latest a;
    """)


def downgrade():
    op.execute("""
        UPDATE scan_hosts h SET block_code = latest.block_code
        FROM (
            SELECT DISTINCT ON (host) host,block_code FROM portal_listing_holds
            WHERE cleared_at IS NULL ORDER BY host,last_seen_at DESC,source_key,page_key,url,method
        ) latest WHERE h.host=latest.host AND h.block_code IS NULL;
        DROP TABLE portal_listing_holds;
        DROP FUNCTION scan_listing_method(text,text);
    """)
