"""Track original pins and the budgets for disposable local storage."""

from alembic import op

revision = "0016_storage_lifecycle"
down_revision = "0015_regional_discovery"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE storage_settings
            ADD COLUMN temporary_budget_bytes bigint NOT NULL DEFAULT 2147483648 CHECK (temporary_budget_bytes > 0),
            ADD COLUMN original_budget_bytes bigint NOT NULL DEFAULT 5368709120 CHECK (original_budget_bytes > 0),
            ADD COLUMN logs_cache_budget_bytes bigint NOT NULL DEFAULT 1073741824 CHECK (logs_cache_budget_bytes > 0),
            ADD COLUMN disposable_days int NOT NULL DEFAULT 7 CHECK (disposable_days BETWEEN 1 AND 365),
            ADD COLUMN log_retention_days int NOT NULL DEFAULT 14 CHECK (log_retention_days BETWEEN 1 AND 365);
        ALTER TABLE document_files ADD COLUMN pinned boolean NOT NULL DEFAULT false;
        CREATE INDEX tender_documents_digest ON tender_documents(digest, imported_at DESC, id);
        CREATE TABLE storage_samples (
            sample_day date PRIMARY KEY, observed_at timestamptz NOT NULL,
            postgres_bytes bigint NOT NULL, table_bytes bigint NOT NULL, index_bytes bigint NOT NULL,
            cluster_wal_bytes numeric NOT NULL, wal_stats_reset_at timestamptz,
            protected_bytes bigint NOT NULL, temporary_bytes bigint NOT NULL,
            logs_cache_bytes bigint NOT NULL, backup_bytes bigint NOT NULL
        );
    """)


def downgrade():
    op.execute("""
        DROP TABLE storage_samples;
        DROP INDEX tender_documents_digest;
        ALTER TABLE document_files DROP COLUMN pinned;
        ALTER TABLE storage_settings DROP COLUMN temporary_budget_bytes, DROP COLUMN original_budget_bytes,
            DROP COLUMN logs_cache_budget_bytes, DROP COLUMN disposable_days, DROP COLUMN log_retention_days;
    """)
