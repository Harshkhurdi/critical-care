"""Track an exact GeM cancelled-bid check separately from ongoing and auction checks."""

from alembic import op

revision = "0036_gem_cancellation"
down_revision = "0035_attachment_review_links"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',
                 'gte_status','ra_status','gem_cancellation'));
    """)


def downgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',
                 'gte_status','ra_status')) NOT VALID;
    """)
