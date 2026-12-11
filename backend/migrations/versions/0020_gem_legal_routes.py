"""Recognize an exact GeM ongoing-bid check for an Advanced Search change."""

from importlib import import_module

from alembic import op

revision = "0020_gem_legal_routes"
down_revision = "0019_legal_review"
branch_labels = None
depends_on = None

# Keep the previous view's post-change timestamps, document stages, and corrigendum checks.
PREVIOUS = import_module("migrations.versions.0019_legal_review").PENDING_REVIEW.replace(
    "CREATE VIEW pending_tender_legal_review", "CREATE OR REPLACE VIEW pending_tender_legal_review"
)
SAME_SOURCE = """(e.source_url=c.url OR (
    c.url='https://bidplus.gem.gov.in/advance-search'
    AND e.source_url='https://bidplus.gem.gov.in/all-bids' AND listing.kind='gem_status'
    AND EXISTS(SELECT FROM tenders t WHERE t.id=c.tender_id AND e.value=upper(coalesce(t.verified_reference,t.official_id)))
))"""


def upgrade():
    op.execute(PREVIOUS.replace("e.source_url=c.url", SAME_SOURCE))


def downgrade():
    op.execute(PREVIOUS)
