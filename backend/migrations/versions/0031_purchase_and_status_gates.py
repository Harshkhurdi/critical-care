"""Require current tender-scoped supporting links and distinguish auction from submission."""

from importlib import import_module

from alembic import op

revision = "0031_purchase_and_status_gates"
down_revision = "0030_attachment_reviews"
branch_labels = None
depends_on = None

UPCOMING = import_module("migrations.versions.0026_submission_windows")
SCOPED = import_module("migrations.versions.0022_equipment_scope_review")

PREVIOUS_ACTIVE = UPCOMING.PREVIOUS_ACTIVE + """
    AND NOT EXISTS (SELECT FROM current_submission_windows w WHERE w.tender_id=t.id
        AND (w.opens_at>CURRENT_TIMESTAMP OR t.verification_at<w.opens_at))
"""
PREVIOUS_DELIVERY = SCOPED.PREVIOUS.replace("OR (NOT r.automatically_verified AND (",
    f"OR (NOT r.automatically_verified AND {SCOPED.DOCUMENTED_SCHEDULE} AND (")
PACKAGE_LINKS = """
    AND (NOT (f.findings ? 'matched_purchase_specifications') OR (
        (SELECT count(*) FROM jsonb_each_text(f.findings->'matched_purchase_specifications'))=2
        AND NOT EXISTS (
            SELECT FROM jsonb_each_text(f.findings->'matched_purchase_specifications') spec
            WHERE NOT EXISTS (
                SELECT FROM tender_documents linked
                JOIN attachment_inspections a ON a.url=linked.source_url AND a.digest=linked.digest
                JOIN attachment_parents ap ON ap.attachment_id=a.id
                JOIN tender_documents original ON original.id=ap.parent_document_id
                WHERE linked.tender_id=i.tender_id AND linked.provenance='official_retrieval'
                  AND linked.source_url=spec.key AND linked.digest=spec.value
                  AND original.tender_id=i.tender_id AND original.digest=f.digest
                  AND original.provenance='official_retrieval'
            )
        )
    ))
"""


NON_AUCTION = PREVIOUS_ACTIVE + """
        AND upper(coalesce(t.verified_reference,t.official_id)) !~ '^GEM/[0-9]{4}/R/'
        AND t.url !~ '^https://bidplus[.]gem[.]gov[.]in/(showradocumentPdf|showdirectradocumentPdf)/'
"""
ACTIVE = NON_AUCTION + """
        AND (t.source_key<>'gem-global' OR EXISTS (
            SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='ongoing_listing'
              AND e.source_url='https://bidplus.gem.gov.in/all-bids'
              AND e.value=upper(coalesce(t.verified_reference,t.official_id)) AND e.observed_at>=t.verification_at
        ))
"""


def upgrade():
    op.execute(PREVIOUS_DELIVERY.replace("AND (SELECT count(*) FROM jsonb_array_elements(f.findings->'items') target",
        PACKAGE_LINKS + "AND (SELECT count(*) FROM jsonb_array_elements(f.findings->'items') target"))
    op.execute(ACTIVE)


def downgrade():
    op.execute(PREVIOUS_ACTIVE)
    op.execute(PREVIOUS_DELIVERY)
