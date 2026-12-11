"""Preserve ordered listing comparisons and the origin of targeted reconciliation runs."""
from alembic import op

revision = '0007_scan_reconciliation'
down_revision = '0006_verification'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''
        ALTER TABLE scans DROP CONSTRAINT scans_mode_check;
        ALTER TABLE scans ADD CONSTRAINT scans_mode_check CHECK(mode IN ('quick','deep','verify','reconcile'));
        ALTER TABLE scans ADD COLUMN reconciles_scan_id uuid REFERENCES scans;
        ALTER TABLE scans ADD CONSTRAINT scan_reconciliation_origin CHECK((mode='reconcile')=(reconciles_scan_id IS NOT NULL));
        ALTER TABLE scan_pages ADD COLUMN listing_members jsonb, ADD COLUMN drift jsonb;
        CREATE INDEX scan_listing_comparison ON scan_pages(source_key,page_key,completed_at DESC)
            WHERE listing_members IS NOT NULL AND status='completed';
    ''')


def downgrade():
    # Reconciliation history requires this revision and cannot be silently relabelled as discovery.
    op.execute('''
        ALTER TABLE scans DROP CONSTRAINT scans_mode_check;
        ALTER TABLE scans ADD CONSTRAINT scans_mode_check CHECK(mode IN ('quick','deep','verify'));
        ALTER TABLE scans DROP COLUMN reconciles_scan_id;
        DROP INDEX scan_listing_comparison;
        ALTER TABLE scan_pages DROP COLUMN drift, DROP COLUMN listing_members;
    ''')
