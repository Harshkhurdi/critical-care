"""Apply the same legal precedence to opportunity eligibility and reporting."""

from importlib import import_module

from alembic import op

revision = "0042_effective_eligibility"
down_revision = "0041_jammu_direct_disabled"
branch_labels = None
depends_on = None

JAMMU = import_module("migrations.versions.0041_jammu_direct_disabled")
PRIOR_VIEWS = tuple(view.replace(JAMMU.PRIOR.LEGACY, JAMMU.INDEPENDENT, 1)
                    for view in (JAMMU.PRIOR.PREVIOUS_UPCOMING, JAMMU.PRIOR.PREVIOUS_ACTIVE))
EFFECTIVE_ELIGIBILITY = """
    AND (t.verification_at IS NULL OR t.verification_at<=transaction_timestamp())
    AND NOT EXISTS (
        SELECT FROM verification_evidence e WHERE e.tender_id=t.id
          AND e.field IN ('effective_terminal_status','effective_procurement_status')
          AND e.value IN ('cancelled','withdrawn','closed','under_evaluation','awarded','retendered')
          AND e.observed_at<=transaction_timestamp()
          AND (t.verification_at IS NULL OR e.observed_at>=t.verification_at)
    )
    AND NOT EXISTS (
        SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='buyer_clarification'
    )
    AND coalesce((
        SELECT j.error_code FROM verification_jobs j
        WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
    ),'') NOT IN ('BUYER_CLARIFICATION','BUYER_CLARIFICATION_REQUIRED')
"""


def upgrade():
    for view in PRIOR_VIEWS:
        op.execute(view + EFFECTIVE_ELIGIBILITY)


def downgrade():
    for view in PRIOR_VIEWS:
        op.execute(view)
