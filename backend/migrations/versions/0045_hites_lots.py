"""Record issuer lot evidence without changing the parent tender's legal status."""

from alembic import op

revision = "0045_hites_lots"
down_revision = "0044_portal_listing_holds"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE tender_lots (
            tender_id uuid NOT NULL REFERENCES tenders(id) ON DELETE CASCADE,
            source_key text NOT NULL REFERENCES sources(key),
            lot_key text NOT NULL CHECK (btrim(lot_key) <> ''),
            lot_label text NOT NULL CHECK (btrim(lot_label) <> ''),
            deadline_date date,
            deadline_at timestamptz,
            legal_status text NOT NULL DEFAULT 'unknown'
                CHECK (legal_status IN ('unknown','open','closed','cancelled','withdrawn')),
            official_url text NOT NULL CHECK (official_url LIKE 'https://%'),
            source_digest text CHECK (source_digest ~ '^[a-f0-9]{64}$'),
            observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence)='object'),
            PRIMARY KEY (tender_id,source_key,lot_key),
            CHECK (deadline_at IS NULL OR (deadline_at AT TIME ZONE 'Asia/Kolkata')::date
                IS NOT DISTINCT FROM deadline_date)
        );
        ALTER TABLE sources ADD COLUMN direct_opt_in boolean NOT NULL DEFAULT false;
    """)


def downgrade():
    op.execute("ALTER TABLE sources DROP COLUMN direct_opt_in")
    op.drop_table("tender_lots")
