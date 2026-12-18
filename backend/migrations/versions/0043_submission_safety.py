"""Respect the published closing instant and unresolved recent legal checks."""

from importlib import import_module

from alembic import op

revision = "0043_submission_safety"
down_revision = "0042_effective_eligibility"
branch_labels = None
depends_on = None

PRIOR = import_module("migrations.versions.0042_effective_eligibility")
WINDOW_PRECEDENCE = """
    CREATE VIEW applicable_submission_windows AS
    SELECT w.id,w.tender_id,w.source_url,w.observed_at,w.opens_at,
        CASE WHEN t.deadline>w.opens_at AND EXISTS (
        SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='amended_deadline'
          AND e.observed_at>w.observed_at AND e.observed_at<=transaction_timestamp()
          AND e.value IN (t.deadline::text,
              to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI:SS') || '+05:30')
        ) THEN t.deadline ELSE w.closes_at END AS closes_at,
        w.document_hash,w.evidence_location
    FROM current_submission_windows w JOIN tenders t ON t.id=w.tender_id
    WHERE w.observed_at<=transaction_timestamp()
"""
STAGE_HOLD_VIEW = """
    CREATE VIEW unresolved_verification_legal_stages AS
    WITH latest AS (
        SELECT DISTINCT ON (j.tender_id,s.kind,s.url) j.tender_id,s.kind,s.url,s.state,s.code,
            coalesce(s.finished_at,j.finished_at,j.created_at) AS failed_at
        FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
        WHERE j.action<>'reprocess_saved' AND s.state IN ('complete','partial','failed','blocked')
          AND (s.state='complete' OR s.code IN (
            'MATERIAL_AMENDMENT_REVIEW','AMENDMENT_REVIEW','AMENDMENT_DATE_UNVERIFIED',
            'AMENDMENT_DEADLINE_UNVERIFIED','FIELD_CONFLICT','IDENTITY_MISMATCH','TERMINAL_STATUS_UNRESOLVED',
            'BUYER_CLARIFICATION','BUYER_CLARIFICATION_REQUIRED','RA_STAGE_UNVERIFIED'
          ))
        ORDER BY j.tender_id,s.kind,s.url,s.id DESC
    )
    SELECT l.tender_id,l.kind,l.url,l.code,l.failed_at FROM latest l
    WHERE l.state<>'complete' AND NOT EXISTS (
        SELECT FROM tender_verifications v WHERE v.tender_id=l.tender_id AND v.source_url=l.url
          AND v.checked_at>l.failed_at
    )
"""
LATEST_LEGAL_HOLD = """
    AND NOT EXISTS (SELECT FROM unresolved_verification_legal_stages l WHERE l.tender_id=t.id)
"""
WINDOW_CHECK = """
    AND NOT EXISTS (
        SELECT FROM applicable_submission_windows w WHERE w.tender_id=t.id AND w.closes_at<>t.deadline
    )
"""


def upgrade():
    op.execute(WINDOW_PRECEDENCE)
    op.execute(STAGE_HOLD_VIEW)
    for view in PRIOR.PRIOR_VIEWS:
        op.execute(view.replace("current_submission_windows", "applicable_submission_windows")
                   + PRIOR.EFFECTIVE_ELIGIBILITY.replace(
                       "j.action<>'reprocess_saved' ORDER BY",
                       "j.action<>'reprocess_saved' AND j.state NOT IN ('queued','running') ORDER BY")
                   + LATEST_LEGAL_HOLD + WINDOW_CHECK)


def downgrade():
    PRIOR.upgrade()
    op.execute("DROP VIEW applicable_submission_windows")
    op.execute("DROP VIEW unresolved_verification_legal_stages")
