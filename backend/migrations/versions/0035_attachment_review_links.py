"""Preserve the primary review for an attachment with identical official evidence."""

from alembic import op

revision = "0035_attachment_review_links"
down_revision = "0034_verify_upcoming_status"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE attachment_inspections ADD COLUMN duplicate_of uuid REFERENCES attachment_inspections(id),
          ADD CONSTRAINT attachment_duplicate_not_self CHECK (duplicate_of<>id);
    """)


def downgrade():
    op.execute("ALTER TABLE attachment_inspections DROP COLUMN duplicate_of")
