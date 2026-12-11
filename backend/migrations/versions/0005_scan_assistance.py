"""Track manual task disposition independently of source access and crawl checkpoints."""
from alembic import op

revision = '0005_scan_assistance'
down_revision = '0004_operations'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''ALTER TABLE scan_assistance
        ADD COLUMN id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
        ADD COLUMN status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','deferred','resolved')),
        ADD COLUMN updated_at timestamptz NOT NULL DEFAULT clock_timestamp()''')


def downgrade():
    op.execute('ALTER TABLE scan_assistance DROP COLUMN id, DROP COLUMN status, DROP COLUMN updated_at')
