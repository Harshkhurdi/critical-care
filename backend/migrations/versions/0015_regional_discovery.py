"""Add comprehensive scans and scope the Jammu hold to its institutional source."""

from alembic import op

revision = "0015_regional_discovery"
down_revision = "0014_official_stage_sources"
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
        AND EXISTS (SELECT FROM current_tender_regions r WHERE r.tender_id=t.id)
        AND (EXISTS (SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
             OR NOT EXISTS (SELECT FROM verification_listing_changes c WHERE c.tender_id=t.id
                            AND c.changed_at>t.verification_at))
"""


def upgrade():
    op.execute("""ALTER TABLE tender_regions ADD COLUMN superseded_at timestamptz;
        CREATE VIEW current_tender_regions AS SELECT * FROM tender_regions WHERE superseded_at IS NULL;""")
    op.execute("""ALTER TABLE scans DROP CONSTRAINT scans_mode_check,
        ADD CONSTRAINT scans_mode_check CHECK(mode IN ('quick','deep','comprehensive','verify','reconcile'))""")
    op.execute("""CREATE VIEW unresolved_related_amendments AS
        SELECT tender_id,url,state FROM (
            SELECT DISTINCT ON(j.tender_id,s.url) j.tender_id,s.url,s.state
            FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE s.kind='related' ORDER BY j.tender_id,s.url,j.id DESC,s.id DESC
        ) latest WHERE state<>'complete'""")
    op.execute(ACTIVE + """AND t.source_key<>'aiims-jammu'
        AND (EXISTS (SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
             OR NOT EXISTS (SELECT FROM unresolved_related_amendments a WHERE a.tender_id=t.id))""")


def downgrade():
    op.execute(ACTIVE.replace("current_tender_regions", "tender_regions") + """AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                                         AND j.error_code='INSTITUTION_EXCLUDED')""")
    op.execute("DROP VIEW unresolved_related_amendments")
    op.execute("DROP VIEW current_tender_regions; ALTER TABLE tender_regions DROP COLUMN superseded_at")
    op.execute("""ALTER TABLE scans DROP CONSTRAINT scans_mode_check,
        ADD CONSTRAINT scans_mode_check CHECK(mode IN ('quick','deep','verify','reconcile')) NOT VALID""")
