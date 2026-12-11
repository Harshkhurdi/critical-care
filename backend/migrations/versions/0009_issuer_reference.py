"""Index recognized issuer references used to join public mirror observations."""

from alembic import op

revision = "0009_issuer_reference"
down_revision = "0008_local_schedule"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE INDEX tender_gem_listing_reference ON tenders (upper(official_id))
            WHERE source_key IN ('gem','aiims-bilaspur');
    """)


def downgrade():
    op.execute("DROP INDEX tender_gem_listing_reference")
