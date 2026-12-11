"""Recognize HLL public listing checks for HLL listing-change legal clearance."""

from importlib import import_module

from alembic import op

revision = "0037_hll_listing_verification"
down_revision = "0036_gem_cancellation"
branch_labels = None
depends_on = None

manual = import_module("migrations.versions.0023_manual_amendment_review")
PREVIOUS = manual.PREVIOUS + """
        UNION ALL
        SELECT tender_id,'amendment','manual-document:' || document_id,observed_at
        FROM pending_manual_amendment_reviews
"""
OLD_LISTINGS = "listing.kind IN ('rishikesh_listing','bilaspur_listing')"
NEW_LISTINGS = "listing.kind IN ('rishikesh_listing','bilaspur_listing','hll_listing')"
assert PREVIOUS.count(OLD_LISTINGS) == 1
UPDATED = PREVIOUS.replace(OLD_LISTINGS, NEW_LISTINGS, 1)


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',
                 'gte_status','ra_status','gem_cancellation','hll_listing'));
    """)
    op.execute(UPDATED)


def downgrade():
    op.execute(PREVIOUS)
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (kind IN
                ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission',
                 'gte_status','ra_status','gem_cancellation')) NOT VALID;
    """)
