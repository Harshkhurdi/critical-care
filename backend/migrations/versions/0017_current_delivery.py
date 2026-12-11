"""Keep historical geography evidence while using the latest review of each original."""

from alembic import op

revision = "0017_current_delivery"
down_revision = "0016_storage_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE VIEW current_delivery_evidence AS
        WITH latest_batch AS (
            SELECT DISTINCT ON (tender_id,source_url,document_hash) tender_id,source_url,document_hash,job_id
            FROM verification_evidence
            WHERE field IN ('delivery_region','delivery_outside','delivery_unresolved','delivery_document_reviewed')
            ORDER BY tender_id,source_url,document_hash,id DESC
        )
        SELECT v.tender_id,bool_or(v.field='delivery_outside') AS outside,
            bool_or(v.field='delivery_unresolved') AS unresolved
        FROM latest_batch b JOIN verification_evidence v
          ON b.tender_id=v.tender_id AND b.source_url=v.source_url AND b.job_id=v.job_id
          AND b.document_hash IS NOT DISTINCT FROM v.document_hash
        WHERE v.field IN ('delivery_region','delivery_outside','delivery_unresolved','delivery_document_reviewed')
        GROUP BY v.tender_id;
    """)


def downgrade():
    op.execute("DROP VIEW current_delivery_evidence")
