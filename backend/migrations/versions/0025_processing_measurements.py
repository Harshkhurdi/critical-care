"""Bounded measurements of actual scan and verification work."""
from alembic import op

revision = "0025_processing_measurements"
down_revision = "0024_phase6_attachments"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE processing_measurements (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            measured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            job_kind text NOT NULL, job_id text NOT NULL, source_key text NOT NULL,
            stage text NOT NULL, attempt int NOT NULL CHECK (attempt > 0), success boolean NOT NULL,
            calls int NOT NULL CHECK (calls > 0), duration_us bigint NOT NULL CHECK (duration_us >= 0),
            byte_length bigint CHECK (byte_length >= 0)
        );
        CREATE INDEX processing_measurement_time ON processing_measurements(measured_at);
        ALTER TABLE verification_steps ADD COLUMN measured_attempts int NOT NULL DEFAULT 0;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP COLUMN measured_attempts;
        DROP TABLE processing_measurements;
    """)
