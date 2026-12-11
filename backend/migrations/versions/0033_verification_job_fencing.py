"""Fence simultaneous verification producers at the tender level."""

from alembic import op

revision = "0033_verification_job_fencing"
down_revision = "0032_global_overlap_clearance"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        WITH live AS (
            SELECT id,row_number() OVER (PARTITION BY tender_id ORDER BY
                (state='running' AND lease_until>clock_timestamp()) DESC,started_at NULLS LAST,id) AS position
            FROM verification_jobs WHERE state IN ('queued','running')
        )
        UPDATE verification_jobs j SET state='partial',finished_at=clock_timestamp(),
            lease_token=NULL,lease_until=NULL,
            reason='A concurrent check owns this tender. This job retains its recorded checkpoints.'
        FROM live WHERE live.id=j.id AND live.position>1;
        CREATE UNIQUE INDEX verification_live_tender ON verification_jobs(tender_id)
            WHERE state IN ('queued','running');
    """)


def downgrade():
    op.drop_index("verification_live_tender", table_name="verification_jobs")
