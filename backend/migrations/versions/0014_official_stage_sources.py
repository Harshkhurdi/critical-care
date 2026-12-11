"""Allow verification stages for additional first-party listing routes."""

from alembic import op

revision = "0014_official_stage_sources"
down_revision = "0013_listing_revisions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (
                kind IN ('document','related','bilaspur_listing','gem_status','rishikesh_listing'));
    """)


def downgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (
                kind IN ('document','related','bilaspur_listing','gem_status')) NOT VALID;
    """)
