"""Allow an identity-matched Jammu register record through the existing active gates."""

from importlib import import_module

from alembic import op

revision = "0038_jammu_verified_register"
down_revision = "0037_hll_listing_verification"
branch_labels = None
depends_on = None

PREVIOUS = import_module("migrations.versions.0034_verify_upcoming_status")
PREVIOUS_ACTIVE = PREVIOUS.ACTIVE + PREVIOUS.CONSISTENT_GLOBAL_DEADLINE
PREVIOUS_UPCOMING = PREVIOUS.UPCOMING + """
      AND t.procurement_status='open' AND t.deadline_verified AND t.deadline=w.closes_at
      AND t.verification_at BETWEEN now()-interval '7 days' AND now()
      AND upper(coalesce(t.verified_reference,t.official_id)) !~ '^GEM/[0-9]{4}/R/'
      AND t.url !~ '^https://bidplus[.]gem[.]gov[.]in/(showradocumentPdf|showdirectradocumentPdf)/'
    """ + PREVIOUS.GLOBAL.GLOBAL_LEGAL_CLEARANCE + PREVIOUS.CONSISTENT_GLOBAL_DEADLINE
LEGACY = "t.source_key<>'aiims-jammu'"
SCOPED = """(t.source_key<>'aiims-jammu' OR EXISTS (
    SELECT FROM source_observations jammu
    WHERE jammu.tender_id=t.id AND jammu.source_key='aiims-jammu'
      AND jammu.payload ? 'listing_title'
))"""


def upgrade():
    for view in (PREVIOUS_UPCOMING, PREVIOUS_ACTIVE):
        assert view.count(LEGACY) == 1
        op.execute(view.replace(LEGACY, SCOPED, 1))


def downgrade():
    op.execute(PREVIOUS_UPCOMING)
    op.execute(PREVIOUS_ACTIVE)
