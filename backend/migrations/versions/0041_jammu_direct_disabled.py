"""Retain Jammu's archived data and require an independent official publication."""

from importlib import import_module

from alembic import op

revision = "0041_jammu_direct_disabled"
down_revision = "0040_portal_route_revalidation"
branch_labels = None
depends_on = None

PRIOR = import_module("migrations.versions.0038_jammu_verified_register")
INDEPENDENT = """(t.source_key<>'aiims-jammu' OR EXISTS (
    SELECT FROM source_observations jammu
    WHERE jammu.tender_id=t.id AND jammu.source_key IN ('gem','gem-global','cppp','cppp-epublish')
))"""


def upgrade():
    for view in (PRIOR.PREVIOUS_UPCOMING, PRIOR.PREVIOUS_ACTIVE):
        assert view.count(PRIOR.LEGACY) == 1
        op.execute(view.replace(PRIOR.LEGACY, INDEPENDENT, 1))
    op.execute("""
        UPDATE sources SET status='user_disabled',
            detail='Direct institutional automation disabled. Historical observations and evidence remain available. Use permitted GeM and CPPP publications.'
        WHERE key='aiims-jammu'
    """)


def downgrade():
    PRIOR.upgrade()
    op.execute("UPDATE sources SET status='partial' WHERE key='aiims-jammu' AND status='user_disabled'")
