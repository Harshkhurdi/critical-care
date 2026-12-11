"""Track the bounded inspection of official parents outside the historical link audit."""

from alembic import op

revision = "0028_attachment_inventory"
down_revision = "0027_attachment_recovery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE attachment_inventory_checkpoints (
            parent_document_id uuid PRIMARY KEY REFERENCES tender_documents(id) ON DELETE CASCADE,
            status text NOT NULL CHECK(status IN ('inspected','page_limit','original_unavailable','unreadable_pdf')),
            inspected_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)


def downgrade():
    op.drop_table("attachment_inventory_checkpoints")
