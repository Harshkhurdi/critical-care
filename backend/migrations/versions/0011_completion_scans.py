"""Store discovery scope and enforce fresh, conflict-free active status."""

from alembic import op

revision = "0011_completion_scans"
down_revision = "0010_auto_verification"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE scan_pages
            ADD COLUMN reported_results integer CHECK (reported_results >= 0),
            ADD COLUMN scope_limit text;
        DROP VIEW active_tenders;
        CREATE VIEW active_tenders AS
            SELECT t.* FROM tenders t
            WHERE t.review_state = 'confirmed' AND t.procurement_status = 'open'
                AND NOT t.auto_verification_conflict
                AND t.deadline_verified AND t.deadline > CURRENT_TIMESTAMP
                AND t.verification_at >= CURRENT_TIMESTAMP - interval '7 days'
                AND EXISTS (SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
                AND EXISTS (SELECT FROM tender_regions r WHERE r.tender_id=t.id);
    """)


def downgrade():
    op.execute("""
        ALTER TABLE scan_pages DROP COLUMN scope_limit, DROP COLUMN reported_results;
        DROP VIEW active_tenders;
        CREATE VIEW active_tenders AS
            SELECT t.id,t.identity_namespace,t.official_id,t.title,t.source_key,t.url,t.published,
                t.deadline,t.deadline_verified,t.procurement_status,t.review_state,t.first_seen
            FROM tenders t
            WHERE t.review_state = 'confirmed' AND t.procurement_status = 'open'
                AND t.deadline_verified AND t.deadline > CURRENT_TIMESTAMP
                AND EXISTS (SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
                AND EXISTS (SELECT FROM tender_regions r WHERE r.tender_id=t.id);
    """)
