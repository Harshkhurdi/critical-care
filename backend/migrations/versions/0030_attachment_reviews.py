"""Keep operator attachment decisions separate from tender legal verification."""

from alembic import op

revision = "0030_attachment_reviews"
down_revision = "0029_independent_legal_stages"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE attachment_review_decisions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            attachment_id uuid NOT NULL REFERENCES attachment_inspections(id),
            action text NOT NULL CHECK(action IN ('confirm_match','mark_duplicate','mark_irrelevant','keep_unresolved')),
            note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 1000),
            digest text REFERENCES document_files(digest),
            parent_document_id uuid REFERENCES tender_documents(id),
            duplicate_attachment_id uuid REFERENCES attachment_inspections(id),
            reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX attachment_review_history ON attachment_review_decisions(attachment_id,id DESC);
    """)


def downgrade():
    op.drop_table("attachment_review_decisions")
