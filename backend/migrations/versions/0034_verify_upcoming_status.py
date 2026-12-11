"""Keep a published future window distinct from an independently verified opportunity."""

from importlib import import_module

from alembic import op

revision = "0034_verify_upcoming_status"
down_revision = "0033_verification_job_fencing"
branch_labels = None
depends_on = None

GLOBAL = import_module("migrations.versions.0032_global_overlap_clearance")
ACTIVE = GLOBAL.PREVIOUS.NON_AUCTION + GLOBAL.GLOBAL_LEGAL_CLEARANCE
CONSISTENT_GLOBAL_DEADLINE = """
    AND NOT EXISTS (
        SELECT FROM (
            SELECT value FROM verification_evidence
            WHERE tender_id=t.id AND field='gte_listed_end'
            ORDER BY observed_at DESC,id DESC LIMIT 1
        ) latest_gte
        WHERE latest_gte.value IS DISTINCT FROM
            to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI') || ' IST'
    )
"""
UPCOMING = """
    CREATE OR REPLACE VIEW upcoming_tenders AS
    SELECT t.id,w.opens_at,w.closes_at,w.observed_at,w.source_url FROM current_submission_windows w
    JOIN tenders t ON t.id=w.tender_id
    WHERE t.review_state='confirmed' AND t.source_key<>'aiims-jammu' AND NOT t.auto_verification_conflict
      AND w.opens_at>now() AND w.observed_at BETWEEN now()-interval '7 days' AND now()
      AND EXISTS (SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id)
      AND NOT EXISTS (SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
"""


def upgrade():
    op.execute(UPCOMING + """
      AND t.procurement_status='open' AND t.deadline_verified AND t.deadline=w.closes_at
      AND t.verification_at BETWEEN now()-interval '7 days' AND now()
      AND upper(coalesce(t.verified_reference,t.official_id)) !~ '^GEM/[0-9]{4}/R/'
      AND t.url !~ '^https://bidplus[.]gem[.]gov[.]in/(showradocumentPdf|showdirectradocumentPdf)/'
    """ + GLOBAL.GLOBAL_LEGAL_CLEARANCE + CONSISTENT_GLOBAL_DEADLINE)
    op.execute(ACTIVE + CONSISTENT_GLOBAL_DEADLINE)


def downgrade():
    op.execute(ACTIVE)
    op.execute(UPCOMING + """
      AND t.procurement_status IN ('open','unknown') AND (NOT t.deadline_verified OR t.deadline=w.closes_at)
    """)
