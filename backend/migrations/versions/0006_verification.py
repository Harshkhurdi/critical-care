"""Provenance-backed operator verification and date precision."""

from alembic import op

revision = "0006_verification"
down_revision = "0005_scan_assistance"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE tenders DROP CONSTRAINT tenders_procurement_status_check;
        ALTER TABLE tenders ADD CONSTRAINT tenders_procurement_status_check
            CHECK (procurement_status IN ('open','unknown','closed','cancelled','withdrawn'));
        ALTER TABLE tenders ADD COLUMN deadline_date date,
            ADD COLUMN buyer text, ADD COLUMN consignee text,
            ADD COLUMN verified_reference text, ADD COLUMN verification_at timestamptz;
        CREATE UNIQUE INDEX verified_gem_reference ON tenders (verified_reference)
            WHERE verified_reference ~ '^GEM/[0-9]{4}/[BR]/[0-9]+$';
        CREATE TABLE tender_verifications (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders,
            status text NOT NULL CHECK (status IN ('open','unknown','closed','cancelled','withdrawn')),
            source_url text NOT NULL CHECK (source_url ~ '^https://'),
            notes text NOT NULL CHECK (btrim(notes) <> ''),
            region_key text REFERENCES regions,
            consignee text, buyer text, official_reference text, deadline_date date, deadline_time time,
            checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (deadline_time IS NULL OR deadline_date IS NOT NULL),
            CHECK (status <> 'open' OR deadline_date IS NOT NULL),
            CHECK (region_key IS NULL OR (consignee IS NOT NULL AND btrim(consignee) <> ''))
        );
        CREATE INDEX tender_verifications_timeline ON tender_verifications (tender_id,id DESC);
        CREATE TABLE listing_verification_checks (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders,
            listing_url text NOT NULL CHECK (listing_url ~ '^https://'),
            checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            status text NOT NULL CHECK (status IN ('unchanged','changed','not_on_page')),
            previous jsonb NOT NULL, observed jsonb
        );
        CREATE INDEX listing_verification_timeline ON listing_verification_checks(tender_id,id DESC);
        ALTER TABLE tender_regions ADD COLUMN verification_id bigint REFERENCES tender_verifications;
        ALTER TABLE manual_review_decisions ADD COLUMN item_ids bigint[] NOT NULL DEFAULT '{}';
        CREATE INDEX IF NOT EXISTS tender_fulltext ON tenders USING gin (
            to_tsvector('simple', title || ' ' || official_id || ' ' || coalesce(verified_reference,''))
        );
        CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;
        CREATE INDEX tender_title_trgm ON tenders USING gin (title public.gin_trgm_ops);
    """)


def downgrade():
    op.execute("""
        DROP INDEX tender_title_trgm, tender_fulltext;
        ALTER TABLE manual_review_decisions DROP COLUMN item_ids;
        ALTER TABLE tender_regions DROP COLUMN verification_id;
        DROP TABLE listing_verification_checks;
        DROP TABLE tender_verifications;
        DROP INDEX verified_gem_reference;
        ALTER TABLE tenders DROP COLUMN deadline_date, DROP COLUMN buyer, DROP COLUMN consignee,
            DROP COLUMN verified_reference, DROP COLUMN verification_at;
        UPDATE tenders SET procurement_status='cancelled' WHERE procurement_status='withdrawn';
        ALTER TABLE tenders DROP CONSTRAINT tenders_procurement_status_check;
        ALTER TABLE tenders ADD CONSTRAINT tenders_procurement_status_check
            CHECK (procurement_status IN ('open','unknown','closed','cancelled'));
    """)
