"""Hold material amendments even when the institution lists one as its primary PDF."""
from importlib import import_module

from alembic import op

revision = "0021_phase5_legal"
down_revision = "0020_gem_legal_routes"
branch_labels = None
depends_on = None

gem = import_module("migrations.versions.0020_gem_legal_routes")
PREVIOUS = gem.PREVIOUS.replace("e.source_url=c.url", gem.SAME_SOURCE)
MATERIAL = """
            UNION ALL
            SELECT j.tender_id,'amendment',s.url,coalesce(s.evidence_checked_at,s.finished_at,j.created_at)
            FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE s.kind='document' AND s.code='MATERIAL_AMENDMENT_REVIEW'
"""


def upgrade():
    op.execute(PREVIOUS.replace("        )\n        SELECT tender_id,kind,url,max(observed_at)",
                                MATERIAL + "        )\n        SELECT tender_id,kind,url,max(observed_at)"))


def downgrade():
    op.execute(PREVIOUS)
