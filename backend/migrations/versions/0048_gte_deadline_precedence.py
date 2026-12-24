"""Use the same effective GTE closing in the register and both eligibility views."""

from importlib import import_module

from alembic import op

revision = "0048_gte_deadline_precedence"
down_revision = "0047_regional_listing_steps"
branch_labels = None
depends_on = None

SAFETY = import_module("migrations.versions.0043_submission_safety")
GTE = import_module("migrations.versions.0034_verify_upcoming_status")
# Freeze the exact view definitions installed at 0043, including every legal fence.
PREVIOUS = tuple(
    view.replace("current_submission_windows", "applicable_submission_windows")
    + SAFETY.PRIOR.EFFECTIVE_ELIGIBILITY.replace(
        "j.action<>'reprocess_saved' ORDER BY",
        "j.action<>'reprocess_saved' AND j.state NOT IN ('queued','running') ORDER BY")
    + SAFETY.LATEST_LEGAL_HOLD + SAFETY.WINDOW_CHECK
    for view in SAFETY.PRIOR.PRIOR_VIEWS
)

# A later exact extension must have a dated corrigendum on the same digest,
# a completed ordinary GeM step and the same bid in its ongoing response.
# Local replays are never new observations. Keep the original evidence intact.
EFFECTIVE_CLOSING = """
    CREATE VIEW effective_gte_closings AS
    SELECT t.id AS tender_id,e.value
    FROM tenders t JOIN (
        SELECT DISTINCT ON (tender_id) tender_id,value,observed_at
        FROM verification_evidence WHERE field='gte_listed_end'
        ORDER BY tender_id,observed_at DESC,id DESC
    ) e ON e.tender_id=t.id
    WHERE NOT EXISTS (
        SELECT FROM verification_evidence corr
        JOIN verification_jobs j ON j.id=corr.job_id AND j.tender_id=t.id AND j.action<>'reprocess_saved'
        JOIN verification_steps status ON status.job_id=corr.job_id
            AND status.kind='gem_status' AND status.state='complete'
            AND status.url='https://bidplus.gem.gov.in/all-bids'
        JOIN verification_evidence ongoing ON ongoing.job_id=corr.job_id AND ongoing.tender_id=t.id
            AND ongoing.field='ongoing_listing' AND ongoing.source_url=status.url
            AND ongoing.observed_at=corr.observed_at
            AND ongoing.value=upper(coalesce(t.verified_reference,t.official_id))
        JOIN verification_evidence amended ON amended.job_id=corr.job_id AND amended.tender_id=t.id
            AND amended.field='amended_deadline' AND amended.source_url=corr.source_url
            AND amended.document_hash=corr.document_hash
            AND amended.value=to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI:SS') || '+05:30'
        WHERE corr.tender_id=t.id AND corr.field='gem_corrigendum_result' AND corr.value='extension'
            AND corr.observed_at>e.observed_at AND corr.observed_at<=transaction_timestamp()
            AND t.deadline_verified AND t.procurement_status='open' AND t.verification_at>=corr.observed_at
            AND EXISTS (SELECT FROM verification_evidence issued WHERE issued.job_id=corr.job_id
                AND issued.field='effective_amendment_date' AND issued.source_url=corr.source_url
                AND issued.document_hash=corr.document_hash)
    )
"""
# Date-only observations can corroborate a day but can never supply an exact
# closing. The existing views still require an independently verified instant.
CONSISTENT_CLOSING = """
    AND NOT EXISTS (
        SELECT FROM effective_gte_closings g WHERE g.tender_id=t.id
          AND g.value IS DISTINCT FROM to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD')
          AND g.value IS DISTINCT FROM
              to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI') || ' IST'
    )
"""


# An original can reveal previously unread legal terms. A local success
# cannot settle a legal failure, even for the same URL.
PREVIOUS_STAGES = SAFETY.STAGE_HOLD_VIEW.replace("CREATE VIEW", "CREATE OR REPLACE VIEW")
REPLAY_STAGES = PREVIOUS_STAGES.replace(
    "WHERE j.action<>'reprocess_saved' AND s.state IN",
    "WHERE (j.action<>'reprocess_saved' OR s.state<>'complete') AND s.state IN",
)


def upgrade():
    assert REPLAY_STAGES != PREVIOUS_STAGES
    op.execute(REPLAY_STAGES)
    op.execute(EFFECTIVE_CLOSING)
    for view in PREVIOUS:
        assert view.count(GTE.CONSISTENT_GLOBAL_DEADLINE) == 1
        op.execute(view.replace(GTE.CONSISTENT_GLOBAL_DEADLINE, CONSISTENT_CLOSING))


def downgrade():
    for view in PREVIOUS:
        op.execute(view)
    op.execute("DROP VIEW effective_gte_closings")
    op.execute(PREVIOUS_STAGES)
