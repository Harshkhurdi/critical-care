"""A single opt-in local schedule, including the next due instant across restarts."""
from alembic import op

revision = '0008_local_schedule'
down_revision = '0007_scan_reconciliation'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''
        CREATE TABLE local_scan_schedule (
            id boolean PRIMARY KEY DEFAULT true CHECK(id),
            frequency text NOT NULL DEFAULT 'off' CHECK(frequency IN ('off','daily','weekly')),
            mode text NOT NULL DEFAULT 'quick' CHECK(mode IN ('quick','deep')),
            local_time time NOT NULL DEFAULT '09:00',
            weekday smallint NOT NULL DEFAULT 0 CHECK(weekday BETWEEN 0 AND 6),
            next_due_at timestamptz,
            last_enqueued_at timestamptz,
            CHECK ((frequency = 'off') = (next_due_at IS NULL))
        );
        INSERT INTO local_scan_schedule DEFAULT VALUES;
    ''')


def downgrade():
    op.execute('DROP TABLE local_scan_schedule')
