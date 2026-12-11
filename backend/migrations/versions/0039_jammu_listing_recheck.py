"""Recognize reviewed AIIMS Jammu listings in post-change legal clearance."""

from importlib import import_module

from alembic import op

revision = "0039_jammu_listing_recheck"
down_revision = "0038_jammu_verified_register"
branch_labels = None
depends_on = None

PREVIOUS = import_module("migrations.versions.0037_hll_listing_verification")
JAMMU_LISTINGS = "listing.kind IN ('rishikesh_listing','bilaspur_listing','hll_listing','jammu_listing')"
EXISTING_STEPS = (
    "'document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',"
    "'gte_status','ra_status','gem_cancellation','hll_listing'"
)


def replace_step_check(kinds, suffix=""):
    op.execute(f"""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN ({kinds})) {suffix};
    """)


def upgrade():
    replace_step_check(EXISTING_STEPS + ",'jammu_listing'")
    op.execute(PREVIOUS.UPDATED.replace(PREVIOUS.NEW_LISTINGS, JAMMU_LISTINGS, 1))


def downgrade():
    op.execute(PREVIOUS.UPDATED)
    replace_step_check(EXISTING_STEPS, "NOT VALID")
