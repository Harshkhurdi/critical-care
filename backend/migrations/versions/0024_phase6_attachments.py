"""Durable linked-document inventory and fenced inspection stages."""

from alembic import op

revision = "0024_phase6_attachments"
down_revision = "0023_manual_amendment_review"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE attachment_inspections (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            url text NOT NULL UNIQUE CHECK (url LIKE 'https://%' AND length(url) <= 1600),
            host text NOT NULL REFERENCES scan_hosts(host),
            kind text NOT NULL,
            role text NOT NULL,
            legacy boolean NOT NULL DEFAULT false,
            priority int NOT NULL,
            state text NOT NULL CHECK (state IN ('pending','queued','running','processed','manual','blocked','failed')),
            outcome text,
            retrieval_state text NOT NULL DEFAULT 'pending',
            extraction_state text NOT NULL DEFAULT 'pending',
            verification_state text NOT NULL DEFAULT 'pending',
            access_requirement text NOT NULL,
            duplicate boolean NOT NULL DEFAULT false,
            relevant boolean NOT NULL DEFAULT false,
            attempts int NOT NULL DEFAULT 0,
            digest text REFERENCES document_files(digest),
            retry_at timestamptz,
            last_error text,
            detail text,
            http_status smallint,
            lease_token uuid,
            lease_until timestamptz,
            discovered_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((state='running')=(lease_token IS NOT NULL)),
            CHECK ((state='running')=(lease_until IS NOT NULL)),
            CHECK (retry_at IS NULL OR state='failed')
        );
        CREATE TABLE attachment_parents (
            attachment_id uuid NOT NULL REFERENCES attachment_inspections(id) ON DELETE CASCADE,
            parent_document_id uuid NOT NULL REFERENCES tender_documents(id) ON DELETE CASCADE,
            published_at timestamptz,
            page_number int NOT NULL CHECK (page_number > 0),
            priority int NOT NULL,
            PRIMARY KEY (attachment_id,parent_document_id,page_number)
        );
        CREATE INDEX attachment_pending ON attachment_inspections(state,priority DESC,id)
            WHERE state IN ('pending','queued','running','failed');
        CREATE INDEX attachment_contents ON attachment_inspections(digest) WHERE digest IS NOT NULL;
        CREATE TABLE attachment_measurements (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            attachment_id uuid NOT NULL REFERENCES attachment_inspections(id) ON DELETE CASCADE,
            measured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            stage text NOT NULL CHECK (stage IN ('retrieve','extract_pdf','extract_spreadsheet','persist')),
            success boolean NOT NULL,
            duration_ms bigint NOT NULL CHECK (duration_ms >= 0),
            byte_length bigint CHECK (byte_length >= 0),
            attempt int NOT NULL
        );
        CREATE INDEX attachment_measurement_time ON attachment_measurements(measured_at);
    """)


def downgrade():
    op.execute("DROP TABLE attachment_measurements, attachment_parents, attachment_inspections")
