"""Content-addressed documents and manual tender decisions."""

from alembic import op

revision = "0003_documents"
down_revision = "0002_scan_queue"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE document_files (
            digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
            kind text NOT NULL,
            bytes bigint NOT NULL CHECK (bytes > 0),
            findings jsonb NOT NULL CHECK (jsonb_typeof(findings) = 'object'),
            added_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE tender_documents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tender_id uuid NOT NULL REFERENCES tenders(id),
            digest text NOT NULL REFERENCES document_files(digest),
            filename text NOT NULL,
            source_url text CHECK (source_url ~ '^https?://'),
            provenance text NOT NULL DEFAULT 'manual_upload' CHECK (provenance IN ('manual_upload','official_retrieval')),
            imported_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE NULLS NOT DISTINCT (tender_id, digest, source_url)
        );
        CREATE INDEX tender_document_recent ON tender_documents(tender_id, imported_at DESC);
        CREATE TABLE manual_review_decisions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders(id),
            decision text NOT NULL CHECK (decision IN ('confirm','exclude','review')),
            note text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX tender_decisions_recent ON manual_review_decisions(tender_id, id DESC);
    """)


def downgrade():
    op.execute("DROP TABLE manual_review_decisions, tender_documents, document_files")
