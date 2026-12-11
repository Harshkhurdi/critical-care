"""Track source-specific legal changes and the evidence actually checked after each change."""

from alembic import op

revision = "0019_legal_review"
down_revision = "0018_equipment_destinations"
branch_labels = None
depends_on = None

ACTIVE = """
    CREATE OR REPLACE VIEW active_tenders AS
    SELECT t.* FROM tenders t
    WHERE t.review_state='confirmed' AND t.procurement_status='open'
      AND NOT t.auto_verification_conflict AND t.deadline_verified AND t.deadline>CURRENT_TIMESTAMP
      AND t.verification_at>=CURRENT_TIMESTAMP-interval '7 days' AND t.source_key<>'aiims-jammu'
      AND EXISTS(SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id)
"""


PENDING_REVIEW = """
        CREATE VIEW pending_tender_legal_review AS
        WITH source_changes AS (
            SELECT tender_id,listing_url AS url,max(legal_change_at) AS observed_at
            FROM source_observations WHERE legal_change_at IS NOT NULL GROUP BY tender_id,listing_url
        ), changes AS (
            SELECT * FROM source_changes
            UNION ALL
            SELECT c.tender_id,c.listing_url,max(c.checked_at)
            FROM listing_verification_checks c
            WHERE c.status='changed' AND c.observed IS NOT NULL AND EXISTS (
                SELECT FROM unnest(ARRAY['url','listed_extension_date','listed_end_date','listed_closing',
                    'source_end_timestamp','linked_notices','unreviewed_related_count']) AS f(key)
                WHERE c.observed->f.key IS DISTINCT FROM c.previous->f.key)
            GROUP BY c.tender_id,c.listing_url
            UNION ALL
            SELECT c.tender_id,coalesce(o.listing_url,t.url),c.changed_at
            FROM verification_listing_changes c JOIN tenders t ON t.id=c.tender_id
            LEFT JOIN LATERAL (SELECT DISTINCT listing_url FROM source_observations WHERE tender_id=c.tender_id) o ON true
            WHERE NOT EXISTS(SELECT FROM source_changes s WHERE s.tender_id=c.tender_id AND s.observed_at>=c.changed_at)
        ), related AS (
            SELECT DISTINCT ON (j.tender_id,s.url) j.tender_id,s.url,s.state,s.digest,
                coalesce(s.evidence_checked_at,s.finished_at,j.created_at) AS observed_at
            FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE s.kind='related'
            ORDER BY j.tender_id,s.url,observed_at DESC,s.id DESC
        ), gem_notices AS (
            SELECT DISTINCT ON (tender_id,url) tender_id,
                replace(source_url,'/public-bid-other-details/','/bidding/bid/viewCorrigendum/') AS url,
                field,observed_at
            FROM verification_evidence
            WHERE field='gem_corrigendum_pending' OR (field='gem_corrigendum_result' AND value IN ('none','extension'))
            ORDER BY tender_id,url,observed_at DESC,id DESC
        ), holds AS (
            SELECT c.tender_id,'listing_change'::text AS kind,c.url,c.observed_at FROM changes c
            WHERE NOT EXISTS (
                SELECT FROM verification_evidence e JOIN verification_jobs j ON j.id=e.job_id
                JOIN verification_steps listing ON listing.job_id=j.id AND listing.url=e.source_url
                WHERE e.tender_id=c.tender_id AND e.source_url=c.url AND e.observed_at>c.observed_at
                    AND j.created_at>c.observed_at AND j.action IN ('verify','verify_eligible','verify_closest')
                    AND listing.state='complete' AND (
                        (listing.kind IN ('rishikesh_listing','bilaspur_listing') AND e.field='corrigenda_listing')
                        OR (listing.kind='gem_status' AND e.field='ongoing_listing' AND EXISTS (
                            SELECT FROM verification_evidence g WHERE g.job_id=j.id AND g.field='gem_corrigendum_result'
                                AND g.observed_at>c.observed_at AND g.value IN ('none','extension')))
                    )
                    AND EXISTS(SELECT FROM verification_steps d WHERE d.job_id=j.id AND d.kind='document')
                    AND NOT EXISTS(SELECT FROM verification_steps d WHERE d.job_id=j.id
                        AND d.kind IN ('document','related') AND (d.state<>'complete' OR d.digest IS NULL
                            OR coalesce(d.evidence_checked_at,d.finished_at)<=c.observed_at))
            )
            UNION ALL
            SELECT tender_id,'amendment',url,observed_at FROM related WHERE state<>'complete' OR digest IS NULL
            UNION ALL
            SELECT tender_id,'amendment',url,observed_at FROM gem_notices WHERE field='gem_corrigendum_pending'
            UNION ALL
            SELECT j.tender_id,'amendment',s.url,coalesce(s.evidence_checked_at,s.finished_at,j.created_at)
            FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            WHERE s.kind='document' AND s.code='TERMINAL_STATUS_UNRESOLVED'
                AND NOT EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=j.tender_id
                    AND e.source_url=s.url AND e.field='effective_terminal_status'
                    AND e.observed_at>coalesce(s.evidence_checked_at,s.finished_at,j.created_at))
        )
        SELECT tender_id,kind,url,max(observed_at) AS observed_at FROM holds h
        WHERE NOT EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=h.tender_id AND v.checked_at>h.observed_at
            AND (v.source_url=h.url OR h.url='unsupported:' || encode(sha256(convert_to(v.source_url,'UTF8')),'hex')))
        GROUP BY tender_id,kind,url
    """


def upgrade():
    op.execute("""
        ALTER TABLE source_observations ADD COLUMN legal_change_at timestamptz;
        CREATE INDEX source_observations_legal_change ON source_observations(tender_id,listing_url,legal_change_at)
            WHERE legal_change_at IS NOT NULL;
        ALTER TABLE verification_steps ADD COLUMN evidence_checked_at timestamptz;
        -- Older tender-level markers did not identify which mirror changed. Retain all possible sources.
        UPDATE source_observations o SET legal_change_at=c.changed_at FROM verification_listing_changes c
        WHERE o.id IN (SELECT DISTINCT ON (s.listing_url) s.id FROM source_observations s
            WHERE s.tender_id=c.tender_id ORDER BY s.listing_url,s.id DESC);
    """)
    op.execute(PENDING_REVIEW)
    op.execute(ACTIVE + "AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)")


def downgrade():
    op.execute(ACTIVE + """
        AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
            OR NOT EXISTS(SELECT FROM verification_listing_changes c WHERE c.tender_id=t.id AND c.changed_at>t.verification_at))
        AND (EXISTS(SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
            OR NOT EXISTS(SELECT FROM unresolved_related_amendments a WHERE a.tender_id=t.id))
    """)
    op.execute("""
        DROP VIEW pending_tender_legal_review;
        ALTER TABLE verification_steps DROP COLUMN evidence_checked_at;
        ALTER TABLE source_observations DROP COLUMN legal_change_at;
    """)
