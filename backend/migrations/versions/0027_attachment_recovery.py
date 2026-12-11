"""Keep local attachment recovery work and page checkpoints across restarts."""

from alembic import op

revision = "0027_attachment_recovery"
down_revision = "0026_submission_windows"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE attachment_inspections ADD COLUMN recovery_method text;
        CREATE TABLE attachment_page_checkpoints (
            digest text NOT NULL REFERENCES document_files(digest),
            parser_version text NOT NULL,
            page_number int NOT NULL CHECK(page_number>0),
            checkpoint jsonb NOT NULL CHECK(jsonb_typeof(checkpoint)='object'),
            measured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(digest,parser_version,page_number)
        );
    """)


def downgrade():
    op.execute("DROP TABLE attachment_page_checkpoints; ALTER TABLE attachment_inspections DROP COLUMN recovery_method")
