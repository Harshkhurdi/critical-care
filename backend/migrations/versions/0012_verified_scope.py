"""Keep durable scope exclusions out of active metrics."""

from alembic import op

revision = "0012_verified_scope"
down_revision = "0011_completion_scans"
branch_labels = None
depends_on = None

ACTIVE = """
    CREATE OR REPLACE VIEW active_tenders AS
    SELECT t.* FROM tenders t
    WHERE t.review_state='confirmed' AND t.procurement_status='open'
        AND NOT t.auto_verification_conflict
        AND t.deadline_verified AND t.deadline>CURRENT_TIMESTAMP
        AND t.verification_at>=CURRENT_TIMESTAMP-interval '7 days'
        AND EXISTS (SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
        AND EXISTS (SELECT FROM tender_regions r WHERE r.tender_id=t.id)
"""


def upgrade():
    op.execute("""
        CREATE INDEX verification_institution_exclusion ON verification_jobs(tender_id)
            WHERE error_code='INSTITUTION_EXCLUDED';
        CREATE INDEX completed_gem_sightings ON scan_pages USING gin(tender_ids)
            WHERE source_key='gem' AND status='completed';
    """)
    op.execute(ACTIVE + """
        AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                        AND j.error_code='INSTITUTION_EXCLUDED')
    """)


def downgrade():
    op.execute(ACTIVE)
    op.execute("DROP INDEX completed_gem_sightings, verification_institution_exclusion")
