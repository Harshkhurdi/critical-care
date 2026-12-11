"""Accept ordinary status for a GTE overlap only after the same job clears its amendments."""

from importlib import import_module

from alembic import op

revision = "0032_global_overlap_clearance"
down_revision = "0031_purchase_and_status_gates"
branch_labels = None
depends_on = None

PREVIOUS = import_module("migrations.versions.0031_purchase_and_status_gates")


GLOBAL_LEGAL_CLEARANCE = """
        AND (NOT (t.source_key='gem-global' OR EXISTS (
            SELECT FROM source_observations o WHERE o.tender_id=t.id AND o.source_key='gem-global'
              AND o.payload->>'reference'=upper(coalesce(t.verified_reference,t.official_id))
        )) OR EXISTS (
            SELECT FROM verification_evidence e
            JOIN verification_steps s ON s.job_id=e.job_id AND s.kind='gem_status' AND s.state='complete'
              AND s.url=e.source_url
            JOIN verification_evidence corr ON corr.job_id=e.job_id AND corr.tender_id=e.tender_id
              AND corr.field='gem_corrigendum_result' AND corr.value IN ('none','extension')
              AND corr.observed_at=e.observed_at
            WHERE e.tender_id=t.id AND e.field='ongoing_listing' AND e.source_url='https://bidplus.gem.gov.in/all-bids'
              AND e.value=upper(coalesce(t.verified_reference,t.official_id)) AND e.observed_at>=t.verification_at
        ))
"""


def upgrade():
    op.execute(PREVIOUS.NON_AUCTION + GLOBAL_LEGAL_CLEARANCE)


def downgrade():
    op.execute(PREVIOUS.ACTIVE)
