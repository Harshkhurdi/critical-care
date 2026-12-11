"""Track reappearing source values and legal changes awaiting verification."""

from alembic import op

revision = "0013_listing_revisions"
down_revision = "0012_verified_scope"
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
        AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                        AND j.error_code='INSTITUTION_EXCLUDED')
"""


def upgrade():
    op.execute("""
        ALTER TABLE source_observations ADD COLUMN reappeared_at timestamptz;
        CREATE TABLE verification_listing_changes (
            tender_id uuid PRIMARY KEY REFERENCES tenders (id),
            changed_at timestamptz NOT NULL
        );
        CREATE INDEX verification_listing_changes_recent ON verification_listing_changes(changed_at);
    """)
    op.execute(ACTIVE + """
        AND (EXISTS (SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
             OR NOT EXISTS (SELECT FROM verification_listing_changes c WHERE c.tender_id=t.id
                            AND c.changed_at>t.verification_at))
    """)


def downgrade():
    op.execute(ACTIVE)
    op.execute("DROP TABLE verification_listing_changes; ALTER TABLE source_observations DROP COLUMN reappeared_at")
