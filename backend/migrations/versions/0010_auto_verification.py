"""Durable tender verification, stage checkpoints, and document field provenance."""
from alembic import op

revision = "0010_auto_verification"
down_revision = "0009_issuer_reference"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE tenders ADD COLUMN auto_verification_conflict boolean NOT NULL DEFAULT false;
        ALTER TABLE tender_regions ADD COLUMN automatically_verified boolean NOT NULL DEFAULT false;
        ALTER TABLE tender_items ADD COLUMN quantity integer CHECK (quantity > 0),
            ADD COLUMN quantity_unit text;
        CREATE TABLE verification_jobs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders, action text NOT NULL,
            state text NOT NULL DEFAULT 'queued'
                CHECK (state IN ('queued','running','complete','partial','blocked','failed')),
            reason text NOT NULL DEFAULT '', error_code text,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz, finished_at timestamptz, initialized boolean NOT NULL DEFAULT false,
            not_before timestamptz NOT NULL DEFAULT clock_timestamp(), lease_token uuid, lease_until timestamptz,
            CHECK ((state='running')=(lease_token IS NOT NULL)), CHECK ((lease_token IS NULL)=(lease_until IS NULL))
        );
        CREATE UNIQUE INDEX verification_live_action ON verification_jobs(tender_id,action) WHERE state IN ('running','queued');
        CREATE INDEX verification_claim ON verification_jobs(not_before,id) WHERE state IN ('queued','running');
        CREATE INDEX verification_history ON verification_jobs(tender_id,id DESC);
        CREATE TABLE verification_steps (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job_id bigint NOT NULL REFERENCES verification_jobs,
            kind text NOT NULL CHECK(kind IN ('document','related','bilaspur_listing','gem_status')),
            url text NOT NULL, state text NOT NULL DEFAULT 'queued', code text, detail text NOT NULL DEFAULT '',
            digest text, finished_at timestamptz, UNIQUE(job_id,kind,url)
        );
        CREATE TABLE verification_evidence (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job_id bigint NOT NULL REFERENCES verification_jobs,
            tender_id uuid NOT NULL REFERENCES tenders, field text NOT NULL, value text NOT NULL, location text NOT NULL,
            excerpt text NOT NULL, source_url text NOT NULL, document_hash text, parser_version text NOT NULL,
            observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX verification_fields ON verification_evidence(tender_id,field,id DESC);
        CREATE INDEX verification_evidence_job ON verification_evidence(job_id);
        CREATE TABLE verification_source_cache (
            cache_key text PRIMARY KEY, checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            payload jsonb NOT NULL, digest text NOT NULL
        );
    """)


def downgrade():
    op.execute("""
        DROP TABLE verification_evidence, verification_steps, verification_jobs, verification_source_cache;
        ALTER TABLE tender_items DROP COLUMN quantity, DROP COLUMN quantity_unit;
        ALTER TABLE tender_regions DROP COLUMN automatically_verified;
        ALTER TABLE tenders DROP COLUMN auto_verification_conflict;
    """)
