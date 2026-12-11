"""Keep independent Global Tender Enquiry and reverse-auction checks in the worker history."""

from alembic import op

revision = "0029_independent_legal_stages"
down_revision = "0028_attachment_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',
                 'gte_status','ra_status'));
    """)


def downgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission')) NOT VALID;
    """)
