"""Retain the official submission window and distinguish future opportunities."""

from importlib import import_module

from alembic import op

revision = "0026_submission_windows"
down_revision = "0025_processing_measurements"
branch_labels = None
depends_on = None

PREVIOUS_ACTIVE = import_module("migrations.versions.0019_legal_review").ACTIVE + """
    AND NOT EXISTS (SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
"""


def upgrade():
    op.execute("""
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (
                kind IN ('document','related','bilaspur_listing','gem_status','rishikesh_listing','chamba_submission'));
        CREATE TABLE tender_submission_windows (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tender_id uuid NOT NULL REFERENCES tenders,
            source_url text NOT NULL CHECK (source_url LIKE 'https://%'),
            observed_at timestamptz NOT NULL,
            opens_at timestamptz NOT NULL,
            closes_at timestamptz NOT NULL CHECK (closes_at>opens_at),
            document_hash text NOT NULL CHECK (document_hash ~ '^[0-9a-f]{64}$'),
            evidence_location text NOT NULL,
            UNIQUE(tender_id,source_url,document_hash)
        );
        CREATE INDEX submission_window_latest ON tender_submission_windows(tender_id,observed_at DESC,id DESC);
        CREATE VIEW current_submission_windows AS
            SELECT DISTINCT ON (tender_id) * FROM tender_submission_windows
            ORDER BY tender_id,observed_at DESC,id DESC;
        CREATE VIEW upcoming_tenders AS
            SELECT t.id,w.opens_at,w.closes_at,w.observed_at,w.source_url FROM current_submission_windows w
            JOIN tenders t ON t.id=w.tender_id
            WHERE t.review_state='confirmed' AND t.procurement_status IN ('unknown','open')
              AND t.source_key<>'aiims-jammu' AND NOT t.auto_verification_conflict
              AND w.opens_at>now() AND w.observed_at BETWEEN now()-interval '7 days' AND now()
              AND (NOT t.deadline_verified OR t.deadline=w.closes_at)
              AND EXISTS (SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id)
              AND NOT EXISTS (SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id);
    """)
    op.execute(PREVIOUS_ACTIVE + """
        AND NOT EXISTS (SELECT FROM current_submission_windows w WHERE w.tender_id=t.id
            AND (w.opens_at>CURRENT_TIMESTAMP OR t.verification_at<w.opens_at))
    """)


def downgrade():
    op.execute(PREVIOUS_ACTIVE)
    op.execute("""
        DROP VIEW upcoming_tenders, current_submission_windows;
        DROP TABLE tender_submission_windows;
        ALTER TABLE verification_steps DROP CONSTRAINT verification_steps_kind_check,
            ADD CONSTRAINT verification_steps_kind_check CHECK (
                kind IN ('document','related','bilaspur_listing','gem_status','rishikesh_listing')) NOT VALID;
    """)
