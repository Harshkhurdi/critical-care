from collections import Counter
from datetime import datetime
from uuid import UUID

from sqlalchemy import Connection, text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES
from critical_app.document_extract import PARSER_VERSION
from critical_app.overview_adjudication import (
    DISABLED_OR_MANUAL_SOURCE_STATUSES, EXTERNAL_BLOCK_CODES, HUMAN_REVIEW_CODES, IST,
    PRIMARY_DISPOSITIONS, RA_URL_PATTERN, REGISTER_BUCKETS, describe_tender, reported_deadline,
)
from critical_app.overview_models import Bucket, Counts, Coverage, Overview, Source, Tender, TenderDimensions
from critical_app.regional_quantities import regional_quantities_by_tender
from critical_app.verification_recovery import NON_QUALIFYING_BOQ_SQL
from critical_app.scans import automated_scan_sql


def read_tender_register(conn: Connection, evaluated_at: datetime | None = None, *, ids: list[UUID] | None = None) -> list[Tender]:
    # PostgreSQL's eligibility views use the transaction timestamp. Pin every other
    # clock in this snapshot to that same instant, including all Python decisions.
    if evaluated_at is None:
        evaluated_at = conn.scalar(text("SELECT transaction_timestamp()"))
    rows = conn.execute(text(f"""
        WITH deadline_history AS (
            SELECT tender_id,deadline_date,deadline_time,checked_at,
                lag(deadline_date) OVER history AS previous_date,
                lag(deadline_time) OVER history AS previous_time
            FROM tender_verifications WHERE deadline_date IS NOT NULL
            WINDOW history AS (PARTITION BY tender_id ORDER BY id)
        ), extensions AS (
            SELECT tender_id FROM deadline_history
            WHERE checked_at >= :evaluated_at - interval '7 days'
              AND (deadline_date > previous_date OR (deadline_date=previous_date AND deadline_time>previous_time))
            UNION
            SELECT tender_id FROM verification_evidence
            WHERE field='deadline_extended' AND observed_at >= :evaluated_at - interval '7 days'
        )
        SELECT t.id AS key, {JAMMU_RECORD_ENABLED} AS automatic_record,
            coalesce(t.verified_reference,t.official_id) AS id, t.title, s.name AS source,
            t.published, t.deadline, t.deadline_date, t.url, t.buyer,
            w.opens_at AS submission_opens_at,w.closes_at AS submission_closes_at,
            w.observed_at AS submission_window_checked_at,w.source_url AS submission_window_url,
            u.id IS NOT NULL AS is_verified_upcoming,
            t.consignee AS institution, t.verification_at AS checked,
            (SELECT authority.id FROM verification_evidence mirror
                JOIN tender_documents original ON original.tender_id=mirror.tender_id
                    AND original.digest=mirror.document_hash AND original.provenance='official_retrieval'
                JOIN tenders authority ON authority.verified_reference=mirror.value AND authority.id<>t.id
                WHERE mirror.tender_id=t.id AND mirror.field='duplicate_reference'
                    AND mirror.value=upper(t.official_id) AND t.verified_reference IS NULL
                    AND authority.review_state<>'excluded'
                ORDER BY mirror.id DESC LIMIT 1) AS review_under,
            t.review_state,
            t.procurement_status, t.deadline_verified,
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id
                AND e.field IN ('effective_terminal_status','effective_procurement_status')
                AND e.value IN ('cancelled','withdrawn','closed','under_evaluation','awarded','retendered')
                AND e.observed_at<=:evaluated_at AND (t.verification_at IS NULL OR e.observed_at>=t.verification_at)
                ORDER BY e.observed_at DESC,e.id DESC LIMIT 1) AS terminal_status,
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='ra_evaluation_stage'
                AND e.observed_at>=:evaluated_at-interval '7 days' ORDER BY e.id DESC LIMIT 1) AS auction_stage,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='ra_scheduled_start') AS auction_schedule,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='gte_listing_status'
                AND e.observed_at>=:evaluated_at-interval '7 days') AS global_listing,
            (SELECT g.value FROM effective_gte_closings g WHERE g.tender_id=t.id) AS gte_reported_closing,
            t.auto_verification_conflict AS date_conflict, a.id IS NOT NULL AS is_active,
            EXISTS (SELECT FROM pending_tender_legal_review c WHERE c.tender_id=t.id AND c.kind='listing_change')
                AS listing_change_pending,
            EXISTS(SELECT FROM unresolved_verification_legal_stages l WHERE l.tender_id=t.id) AS unresolved_legal_stage,
            t.first_seen >= :evaluated_at - interval '7 days' AS recently_discovered,
            (SELECT max(p.completed_at) FROM scan_pages p
             WHERE p.source_key='gem' AND p.status='completed'
                AND p.url='https://bidplus.gem.gov.in/all-bids'
                AND p.completed_at>=:evaluated_at-interval '3 days' AND p.tender_ids @> ARRAY[t.id::text])
                AS last_gem_sighting,
            x.tender_id IS NOT NULL AS recently_extended,
            EXISTS(SELECT FROM pending_tender_legal_review a WHERE a.tender_id=t.id AND a.kind='amendment')
                AS unresolved_amendment,
            (NOT EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) AND EXISTS (
                SELECT FROM current_delivery_evidence e WHERE e.tender_id=t.id AND e.outside AND NOT e.unresolved))
                AS outside_target,
            {NON_QUALIFYING_BOQ_SQL} AS non_qualifying_boq,
            ARRAY(SELECT tr.region_key FROM current_tender_regions tr JOIN regions r ON r.key=tr.region_key
                WHERE tr.tender_id=t.id ORDER BY r.sort_order) AS region_keys,
            (SELECT jsonb_object_agg(key,label) FROM regions) AS region_labels,
            coalesce((SELECT jsonb_object_agg(category_key,region_keys) FROM (
                SELECT category_key,array_agg(region_key ORDER BY region_key) AS region_keys
                FROM verified_equipment_destinations d WHERE d.tender_id=t.id GROUP BY category_key
            ) matched), '{{}}'::jsonb) AS verified_equipment_regions,
            ARRAY(SELECT DISTINCT category_key FROM tender_items i WHERE i.tender_id=t.id
                  AND i.classification='confirmed' AND category_key IS NOT NULL ORDER BY category_key) AS confirmed_category_keys,
            ARRAY(SELECT DISTINCT category_key FROM tender_items i WHERE i.tender_id=t.id
                  AND i.classification='review' AND t.review_state='review'
                  AND category_key IS NOT NULL ORDER BY category_key) AS candidate_category_keys,
            (SELECT CASE WHEN count(*)=count(quantity) AND (count(*)=1 OR (
                 count(*)=count(nullif(btrim(quantity_unit),'')) AND count(DISTINCT lower(btrim(quantity_unit)))=1
             )) THEN sum(quantity) END
             FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed') AS quantity,
            COALESCE((SELECT jsonb_agg(jsonb_build_object('payload',s2.payload,'source',s2.source_key,'listing_url',s2.listing_url,
                      'observed_at',s2.observed_at) ORDER BY s2.observed_at DESC,s2.id DESC)
              FROM (SELECT id,payload,source_key,listing_url,coalesce(reappeared_at,observed_at) AS observed_at FROM source_observations
                    WHERE tender_id=t.id AND (payload ? 'listed_closing' OR payload ? 'listed_end_date'
                          OR payload ? 'listed_extension_date') ORDER BY observed_at DESC,id DESC LIMIT 6) s2),
                '[]'::jsonb) AS listing_evidence,
            (SELECT string_agg(r.label, ', ' ORDER BY r.sort_order)
             FROM current_tender_regions tr JOIN regions r ON r.key = tr.region_key
             WHERE tr.tender_id = t.id) AS region,
            (SELECT string_agg(c.label, ', ' ORDER BY c.sort_order) FROM categories c
             WHERE EXISTS (SELECT FROM tender_items i WHERE i.tender_id = t.id
                 AND i.category_key = c.key AND (
                    i.classification = 'confirmed' OR (t.review_state = 'review' AND i.classification = 'review')
                 ))) AS category,
            (t.verified_reference IS NULL AND (
                t.official_id ~ '^[0-9a-f]{{16}}$' OR lower(t.official_id) LIKE '%.pdf'
                OR t.official_id LIKE 'listing:%'
             )) AS listing_reference_only,
            (t.identity_namespace LIKE t.source_key || ':%'
             OR t.identity_namespace LIKE 'gem:issuer-id:%') AS synthesized_title,
            t.source_key, s.status AS source_status,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id
                   AND e.field='superseding_buyer_terms') AS has_superseding_buyer_terms,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id
                   AND e.field='buyer_clarification') AS has_buyer_clarification_evidence,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id
                   AND e.field='published_material_amendment') AS has_published_material_amendment,
            EXISTS(SELECT FROM tender_documents d WHERE d.tender_id=t.id
                   AND d.provenance='official_retrieval') AS has_official_document,
            EXISTS(SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                   AND j.state IN ('queued','running')) AS has_active_job,
            latest_job.state AS latest_job_state,
            -- A local replay can resolve extraction only for the same protected
            -- bytes and stage. Never replace a legal decision or a status clock.
            CASE WHEN latest_job.error_code='EXTRACTION_FAILED'
                AND EXISTS (SELECT FROM verification_steps old WHERE old.job_id=latest_job.id
                            AND old.code='EXTRACTION_FAILED')
                AND NOT EXISTS (
                    SELECT FROM verification_steps old WHERE old.job_id=latest_job.id
                    AND old.state<>'complete' AND (old.code IS DISTINCT FROM 'EXTRACTION_FAILED'
                        OR NOT EXISTS (
                            SELECT FROM verification_jobs replay
                            JOIN verification_steps fixed ON fixed.job_id=replay.id
                            JOIN tender_documents doc ON doc.tender_id=replay.tender_id
                                AND doc.source_url=fixed.url AND doc.digest=fixed.digest
                                AND doc.provenance='official_retrieval'
                            JOIN document_files f ON f.digest=doc.digest
                            WHERE replay.tender_id=t.id AND replay.action='reprocess_saved'
                                AND replay.id>latest_job.id AND replay.state IN ('complete','partial')
                                AND replay.error_code IS NULL AND NOT EXISTS (
                                    SELECT FROM verification_steps sib WHERE sib.job_id=replay.id
                                    AND (sib.state<>'complete' OR sib.code IS NOT NULL))
                                AND fixed.kind=old.kind AND fixed.url=old.url AND fixed.digest=old.digest
                                AND fixed.state='complete' AND fixed.code IS NULL AND fixed.finished_at>old.finished_at
                                AND f.findings->>'parser_version'=:parser_version
                                AND EXISTS (SELECT FROM verification_evidence ev WHERE ev.job_id=replay.id
                                    AND ev.tender_id=t.id AND ev.document_hash=doc.digest
                                    AND ev.parser_version=:parser_version AND ev.source_url=doc.source_url)
                        ))
                ) THEN NULL ELSE latest_job.error_code END AS latest_job_code,
            EXISTS (SELECT FROM tender_documents d JOIN attachment_parents p ON p.parent_document_id=d.id
                    JOIN attachment_inspections ai ON ai.id=p.attachment_id
                    WHERE d.tender_id=t.id AND d.provenance='official_retrieval'
                      AND ai.extraction_state='ocr_required' AND ai.kind='pdf' AND ai.state='manual'
                      AND ai.duplicate_of IS NULL AND ai.outcome IS DISTINCT FROM 'confirmed_unrelated'
            ) AS ocr_required,
            EXISTS(SELECT FROM scan_hosts h WHERE h.block_code IS NOT NULL
                   AND h.host = split_part(t.url, '/', 3)) AS host_blocked,
            (t.source_key = ANY(:auto_sources) OR EXISTS(
                SELECT FROM source_observations o WHERE o.tender_id=t.id AND o.source_key = ANY(:auto_sources)
            )) AS has_automatic_source
        FROM tenders t JOIN sources s ON s.key = t.source_key
        LEFT JOIN active_tenders a ON a.id = t.id
        LEFT JOIN applicable_submission_windows w ON w.tender_id=t.id
        LEFT JOIN upcoming_tenders u ON u.id=t.id
        LEFT JOIN extensions x ON x.tender_id=t.id
        LEFT JOIN LATERAL (
            SELECT j.id, j.state, j.error_code FROM verification_jobs j
            WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
        ) latest_job ON true
        WHERE :all_rows OR t.id=ANY(CAST(:ids AS uuid[]))
        ORDER BY t.deadline ASC NULLS LAST, t.title, t.id
    """), {"auto_sources": list(AUTOMATIC_SOURCES), "evaluated_at": evaluated_at,
           "parser_version": PARSER_VERSION, "all_rows": ids is None, "ids": ids or []}).mappings().all()
    tenders = [describe_tender(row, evaluated_at) for row in rows]
    quantities = regional_quantities_by_tender(conn, [t.key for t in tenders if t.target_region_confirmed])
    for tender in tenders:
        tender.regional_quantities = [
            {key: item[key] for key in ("category_key", "item", "unit", "by_region")}
            for item in quantities.get(tender.key, ()) if item["by_region"]
        ]
    return tenders


def read_overview(conn: Connection) -> Overview:
    evaluated_at = conn.scalar(text("SELECT transaction_timestamp()"))
    tenders = read_tender_register(conn, evaluated_at)
    active = [tender for tender in tenders if tender.effective_procurement_status == "verified_active"]
    counts = {"active": len(active), **{
        field: sum(getattr(tender, field) for tender in active)
        for field in ("closing_24h", "closing_3", "closing_7", "closing_14")
    }}
    included = [tender for tender in tenders if tender.primary_disposition != "excluded"]
    categories = []
    for key, label in conn.execute(text("SELECT key,label FROM categories ORDER BY sort_order")):
        categories.append(Bucket(
            key=key, label=label,
            active=sum(key in item.verified_equipment_regions for item in active),
            confirmed=sum(key in item.confirmed_category_keys for item in included),
            candidates=sum(key in item.candidate_category_keys for item in included),
            target_region_confirmed=sum(key in item.verified_equipment_regions for item in included),
        ))
    regions = []
    for key, label in conn.execute(text("SELECT key,label FROM regions ORDER BY sort_order")):
        regions.append(Bucket(
            key=key, label=label, active=sum(key in item.region_keys for item in active),
            target_region_confirmed=sum(key in item.region_keys for item in included),
        ))
    sources = conn.execute(text("""
        SELECT s.key, s.name, r.label AS region, s.url, s.status, s.detail
        FROM sources s LEFT JOIN regions r ON r.key = s.region ORDER BY s.name
    """)).mappings().all()
    bucket_counts = Counter(key for item in tenders for key in item.buckets)
    disposition_counter = Counter(
        item.primary_disposition for item in tenders if item.primary_disposition != "excluded"
    )
    disposition_counts = {key: disposition_counter[key] for key in PRIMARY_DISPOSITIONS}
    coverage = conn.execute(text(f"""
        WITH latest AS (
            SELECT DISTINCT ON (source_key) source_key, scan_id
            FROM scan_pages JOIN scans ON scans.id=scan_pages.scan_id
            WHERE {automated_scan_sql('scans.id', full_coverage=True)}
            ORDER BY source_key, started_at DESC, scan_id DESC
        )
        SELECT (SELECT count(DISTINCT source_key) FROM source_observations) AS observed_sources,
            (SELECT count(DISTINCT p.source_key) FROM scan_pages p JOIN latest l USING (source_key, scan_id)
             WHERE p.status='failed') AS source_failures,
            (SELECT count(*) FROM scan_assistance WHERE status IN ('open','deferred')) AS captcha_required,
            (SELECT max(finished_at) FROM scans WHERE status='completed' AND {automated_scan_sql('scans.id', full_coverage=True)}) AS last_successful_scan,
            coalesce((SELECT frequency FROM local_scan_schedule WHERE id),'off') AS scan_schedule
    """)).mappings().one()
    review_count = sum((row.status == "review" or row.material_review) and not row.review_under for row in tenders)
    confirmed_equipment = sum(row.confirmed_equipment for row in tenders)
    target_region_confirmed = sum(row.target_region_confirmed for row in tenders)
    return Overview.model_validate(dict(
        evaluated_at=evaluated_at,
        counts={**counts, "review": review_count},
        categories=categories,
        regions=regions,
        sources=sources,
        tenders=tenders,
        coverage={
            **coverage, "material_review": sum(row.material_review for row in tenders),
            "newly_discovered": sum(row.recently_discovered for row in included),
            "recently_extended": sum(row.recently_extended for row in included),
            "last_official_verification": max((row.checked for row in active if row.checked), default=None),
        },
        procurement_status_counts=Counter(row.effective_procurement_status for row in included),
        buckets={key: bucket_counts[key] for key in REGISTER_BUCKETS},
        disposition_counts=disposition_counts,
        confirmed_relevant=confirmed_equipment,
        confirmed_equipment=confirmed_equipment,
        target_region_confirmed=target_region_confirmed,
    ))
