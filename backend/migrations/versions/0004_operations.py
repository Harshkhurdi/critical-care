"""Application storage and backup controls."""

from alembic import op

revision = "0004_operations"
down_revision = "0003_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE storage_settings (
            id boolean PRIMARY KEY DEFAULT true CHECK (id),
            temporary_days int NOT NULL DEFAULT 2 CHECK (temporary_days BETWEEN 1 AND 30),
            backup_retention int NOT NULL DEFAULT 5 CHECK (backup_retention BETWEEN 1 AND 30),
            backup_interval_hours int NOT NULL DEFAULT 0 CHECK (backup_interval_hours IN (0,24,168)),
            last_cleanup_at timestamptz,
            last_scheduled_backup_at timestamptz
        );
        INSERT INTO storage_settings DEFAULT VALUES;
        CREATE TABLE local_backups (
            id uuid PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('database','complete')),
            filename text NOT NULL UNIQUE,
            bytes bigint NOT NULL CHECK (bytes > 0),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE storage_activity (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            at timestamptz NOT NULL DEFAULT now(),
            kind text NOT NULL,
            bytes bigint NOT NULL DEFAULT 0 CHECK (bytes >= 0),
            detail text NOT NULL
        );
    """)


def downgrade():
    op.execute("DROP TABLE storage_activity, local_backups, storage_settings")
