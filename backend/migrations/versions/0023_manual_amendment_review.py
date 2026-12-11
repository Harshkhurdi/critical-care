"""Hold a matched manual amendment until its exact original is reviewed."""

from importlib import import_module

from alembic import op

revision = "0023_manual_amendment_review"
down_revision = "0022_equipment_scope_review"
branch_labels = None
depends_on = None

phase5 = import_module("migrations.versions.0021_phase5_legal")
PREVIOUS = phase5.PREVIOUS.replace("        )\n        SELECT tender_id,kind,url,max(observed_at)",
                                  phase5.MATERIAL + "        )\n        SELECT tender_id,kind,url,max(observed_at)")


def upgrade():
    op.execute("""
        CREATE FUNCTION recognized_tender_amendment_reference(findings jsonb) RETURNS text
        LANGUAGE SQL IMMUTABLE STRICT AS $$
            WITH extracted_references AS (
                SELECT nullif(upper(findings #>> '{fields,bid_reference,value}'),'') AS bid,
                    nullif(upper(findings #>> '{amendment,reference}'),'') AS notice
            )
            SELECT coalesce(bid,notice) FROM extracted_references
            WHERE (bid IS NULL OR notice IS NULL OR bid=notice)
              AND findings #>> '{amendment,conflicting_reference}' IS DISTINCT FROM 'true'
              AND NOT coalesce(findings->'notes' @> '["Conflicting values for bid_reference in the same document."]', false)
              AND (findings #>> '{amendment,identifier}' IS NOT NULL
                   OR findings #>> '{amendment,appendix_date}' IS NOT NULL
                   OR findings #>> '{fields,amendment_date,value}' IS NOT NULL
                   OR findings #>> '{fields,revised_deadline,value}' IS NOT NULL
                   OR findings #>> '{fields,revised_opening,value}' IS NOT NULL
                   OR findings->'notes' @> '["The published revised submission deadline could not be read as a date."]')
        $$;
        ALTER TABLE tender_documents ADD COLUMN manual_amendment_at timestamptz;
        ALTER TABLE tender_documents ADD CONSTRAINT tender_document_identity UNIQUE(tender_id,id);
        ALTER TABLE tender_verifications ADD COLUMN reviewed_document_id uuid,
            ADD CONSTRAINT reviewed_tender_document FOREIGN KEY (tender_id,reviewed_document_id)
            REFERENCES tender_documents(tender_id,id);
        CREATE INDEX tender_manual_amendments ON tender_documents(tender_id,manual_amendment_at)
            WHERE manual_amendment_at IS NOT NULL;
        CREATE INDEX tender_amendment_verifications ON tender_verifications(tender_id,reviewed_document_id,checked_at)
            WHERE reviewed_document_id IS NOT NULL;
        UPDATE tender_documents d SET manual_amendment_at=d.imported_at
        FROM document_files f, tenders t
        WHERE f.digest=d.digest AND t.id=d.tender_id AND d.provenance='manual_upload'
          AND recognized_tender_amendment_reference(f.findings)=upper(coalesce(t.verified_reference,t.official_id));
        CREATE VIEW pending_manual_amendment_reviews AS
        SELECT d.tender_id,d.id AS document_id,d.filename,d.source_url,d.manual_amendment_at AS observed_at
        FROM tender_documents d WHERE d.manual_amendment_at IS NOT NULL
        AND NOT EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=d.tender_id
            AND v.reviewed_document_id=d.id AND v.checked_at>d.manual_amendment_at);
    """)
    op.execute(PREVIOUS + """
        UNION ALL
        SELECT tender_id,'amendment','manual-document:' || document_id,observed_at
        FROM pending_manual_amendment_reviews
    """)


def downgrade():
    op.execute(PREVIOUS)
    op.execute("""
        DROP VIEW pending_manual_amendment_reviews;
        ALTER TABLE tender_verifications DROP COLUMN reviewed_document_id;
        ALTER TABLE tender_documents DROP CONSTRAINT tender_document_identity, DROP COLUMN manual_amendment_at;
        DROP FUNCTION recognized_tender_amendment_reference(jsonb);
    """)
