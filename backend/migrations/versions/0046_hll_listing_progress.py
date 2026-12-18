"""Checkpoint the HLL lookup independently of its short worker lease."""

from alembic import op

revision = "0046_hll_listing_progress"
down_revision = "0045_hites_lots"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps ADD COLUMN continuation jsonb,
            ADD CONSTRAINT verification_hll_continuation CHECK (
                continuation IS NULL OR (kind='hll_listing' AND jsonb_typeof(continuation)='object')
            );
    """)


def downgrade():
    op.execute("ALTER TABLE verification_steps DROP COLUMN continuation")
