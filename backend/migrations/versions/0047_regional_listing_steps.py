"""Permit exact reviewed regional listing checkpoints without changing legal eligibility."""

from alembic import op

revision = "0047_regional_listing_steps"
down_revision = "0046_hll_listing_progress"
branch_labels = None
depends_on = None

EXISTING_KINDS = (
    "document", "related", "bilaspur_listing", "gem_status", "rishikesh_listing",
    "chamba_submission", "gte_status", "ra_status", "gem_cancellation", "hll_listing",
    "jammu_listing",
)
REGIONAL_KINDS = (
    "skims_listing", "hmscl_listing", "amritsar_listing", "garhwal_listing",
    "gmsh_listing", "nerchowk_listing",
)


def replace_check(kinds, suffix=""):
    values = ",".join(f"'{kind}'" for kind in kinds)
    op.execute(f"""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN ({values})) {suffix};
    """)


def upgrade():
    # Only the admitted stage kinds change. No legal clearance or eligibility view is modified.
    replace_check(EXISTING_KINDS + REGIONAL_KINDS)


def downgrade():
    # Preserve any regional step evidence rather than deleting historical records.
    replace_check(EXISTING_KINDS, "NOT VALID")
