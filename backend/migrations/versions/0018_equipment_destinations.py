"""Require equipment and delivery evidence to describe the same purchase."""

from alembic import op

revision = "0018_equipment_destinations"
down_revision = "0017_current_delivery"
branch_labels = None
depends_on = None


EQUIPMENT_DESTINATIONS = """
        CREATE VIEW verified_equipment_destinations AS
        WITH confirmed_lines AS (
            SELECT i.*,count(*) OVER (PARTITION BY tender_id) AS confirmed_line_count
            FROM tender_items i WHERE classification='confirmed'
        )
        SELECT DISTINCT i.tender_id,r.region_key,i.category_key
        FROM confirmed_lines i JOIN current_tender_regions r USING(tender_id)
        LEFT JOIN document_files f ON i.item_key LIKE 'doc:%' AND f.digest=split_part(i.item_key,':',2)
        WHERE (EXISTS (SELECT FROM tender_documents d WHERE d.tender_id=i.tender_id AND d.digest=f.digest)
          AND (SELECT count(*) FROM jsonb_array_elements(f.findings->'items') target
               WHERE lower(regexp_replace(btrim(target->>'description'),'[[:space:]]+',' ','g'))=
                     lower(regexp_replace(btrim(i.description),'[[:space:]]+',' ','g')))=1
          AND EXISTS (
            SELECT FROM jsonb_array_elements(f.findings->'destinations') d
            WHERE d #>> '{geography,status}' = 'verified' AND d #>> '{geography,region_key}'=r.region_key
              AND coalesce(d->>'quantity_kind','')<>'service_equipment'
              AND lower(regexp_replace(btrim(d->>'item_description'),'[[:space:]]+',' ','g'))=
                  lower(regexp_replace(btrim(i.description),'[[:space:]]+',' ','g'))
        )) OR (NOT r.automatically_verified AND (i.confirmed_line_count=1 OR (
            i.evidence_url=r.evidence_url AND NOT EXISTS (
                SELECT FROM confirmed_lines other WHERE other.tender_id=i.tender_id
                    AND (other.category_key<>i.category_key OR other.evidence_url IS DISTINCT FROM r.evidence_url)
            )
        )));
    """


def upgrade():
    op.execute(EQUIPMENT_DESTINATIONS)
    op.execute("""
        CREATE OR REPLACE VIEW active_tenders AS
        SELECT t.* FROM tenders t
        WHERE t.review_state='confirmed' AND t.procurement_status='open'
          AND NOT t.auto_verification_conflict AND t.deadline_verified AND t.deadline>CURRENT_TIMESTAMP
          AND t.verification_at>=CURRENT_TIMESTAMP-interval '7 days' AND t.source_key<>'aiims-jammu'
          AND EXISTS(SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id)
          AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
               OR NOT EXISTS(SELECT FROM verification_listing_changes c WHERE c.tender_id=t.id AND c.changed_at>t.verification_at))
          AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
               OR NOT EXISTS(SELECT FROM unresolved_related_amendments a WHERE a.tender_id=t.id));
    """)


def downgrade():
    op.execute("""
        CREATE OR REPLACE VIEW active_tenders AS
        SELECT t.* FROM tenders t
        WHERE t.review_state='confirmed' AND t.procurement_status='open'
          AND NOT t.auto_verification_conflict AND t.deadline_verified AND t.deadline>CURRENT_TIMESTAMP
          AND t.verification_at>=CURRENT_TIMESTAMP-interval '7 days' AND t.source_key<>'aiims-jammu'
          AND EXISTS(SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
          AND EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id)
          AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
               OR NOT EXISTS(SELECT FROM verification_listing_changes c WHERE c.tender_id=t.id AND c.changed_at>t.verification_at))
          AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
               OR NOT EXISTS(SELECT FROM unresolved_related_amendments a WHERE a.tender_id=t.id));
        DROP VIEW verified_equipment_destinations;
    """)
