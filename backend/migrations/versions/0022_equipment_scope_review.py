"""Keep tender-level manual locations from overriding documented delivery schedules."""

from importlib import import_module

from alembic import op

revision = "0022_equipment_scope_review"
down_revision = "0021_phase5_legal"
branch_labels = None
depends_on = None

PREVIOUS = import_module("migrations.versions.0018_equipment_destinations").EQUIPMENT_DESTINATIONS.replace(
    "CREATE VIEW verified_equipment_destinations", "CREATE OR REPLACE VIEW verified_equipment_destinations"
)
DOCUMENTED_SCHEDULE = """NOT EXISTS (
            SELECT FROM tender_documents known JOIN document_files original USING(digest)
            WHERE known.tender_id=i.tender_id AND jsonb_typeof(original.findings->'destinations')='array'
              AND original.findings->'destinations' <> '[]'::jsonb
        )"""


def upgrade():
    op.execute(PREVIOUS.replace("OR (NOT r.automatically_verified AND (",
                                f"OR (NOT r.automatically_verified AND {DOCUMENTED_SCHEDULE} AND ("))


def downgrade():
    op.execute(PREVIOUS)
