"""Canonical tender evidence gaps and bounded recovery of unfinished checks."""

from collections import Counter

from sqlalchemy import text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES
from critical_app.gte_deadlines import gte_deadline_conflicts

TRANSIENT = (
    "NETWORK_ERROR", "NETWORK_TIMEOUT", "TIMEOUT", "RATE_LIMITED", "TLS_VERIFICATION_FAILED",
    "CONNECTION_ERROR", "DNS_FAILURE", "SOURCE_UNAVAILABLE", "PERSISTENCE_ERROR",
)
HUMAN = ("CAPTCHA_REQUIRED", "AUTH_REQUIRED", "ACCESS_DENIED", "ROBOTS_DISALLOWED", "ROBOTS_UNVERIFIED")
MAX_RETRY_ATTEMPTS = 3
HOLD_CODES = HUMAN + (
    "PAUSED", "OPERATOR_HOLD", "CANCELLED", "EXCLUDED", "INSTITUTION_EXCLUDED",
    "BUYER_CLARIFICATION", "BUYER_CLARIFICATION_REQUIRED", "MATERIAL_AMENDMENT_REVIEW",
    "AMENDMENT_REVIEW", "AMENDMENT_DATE_UNVERIFIED", "AMENDMENT_DEADLINE_UNVERIFIED",
    "TERMINAL_STATUS_UNRESOLVED", "RA_STAGE_UNVERIFIED", "FIELD_CONFLICT",
    "IDENTITY_MISMATCH", "DUPLICATE_REFERENCE", "LOW_DISK_SPACE",
)

OUTSIDE_TARGET_SQL = """(
    NOT EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id)
    AND EXISTS(SELECT FROM current_delivery_evidence e WHERE e.tender_id=t.id AND e.outside AND NOT e.unresolved)
)"""

NON_QUALIFYING_BOQ_SQL = """(
    NOT EXISTS(SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
    AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
    AND EXISTS(
        SELECT FROM tender_documents d JOIN document_files f USING(digest)
        WHERE d.tender_id=t.id AND d.provenance='official_retrieval'
          AND NOT EXISTS(SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest)
    )
    AND NOT EXISTS(
        SELECT FROM tender_documents d JOIN document_files f USING(digest)
        WHERE d.tender_id=t.id AND d.provenance='official_retrieval'
          AND NOT EXISTS(SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest)
          AND (
              jsonb_array_length(coalesce(f.findings->'items','[]'::jsonb)) > 0
              OR coalesce((f.findings->'sheet_coverage'->>'complete')::boolean, true) = false
              OR EXISTS(
                  SELECT FROM jsonb_array_elements_text(coalesce(f.findings->'notes','[]'::jsonb)) n(v)
                  WHERE n.v ILIKE '%failed%' OR n.v ILIKE '%was capped%' OR n.v ILIKE '%may be unread%'
                     OR n.v ILIKE '%very little extractable text%' OR n.v ILIKE '%OCR%'
                     OR n.v ILIKE '%No readable%' OR n.v ILIKE '%Table geometry could not%'
              )
          )
    )
    AND EXISTS(
        SELECT FROM tender_documents d
        JOIN attachment_parents p ON p.parent_document_id=d.id
        JOIN attachment_inspections a ON a.id=p.attachment_id
        JOIN document_files f ON f.digest=a.digest
        WHERE d.tender_id=t.id AND d.provenance='official_retrieval'
          AND a.role='boq_line_items' AND a.retrieval_state='downloaded'
          AND a.extraction_state='extracted' AND NOT a.relevant
    )
    AND NOT EXISTS(
        SELECT FROM tender_documents d
        JOIN attachment_parents p ON p.parent_document_id=d.id
        JOIN attachment_inspections a ON a.id=p.attachment_id
        LEFT JOIN document_files f ON f.digest=a.digest
        WHERE d.tender_id=t.id AND d.provenance='official_retrieval'
          AND (
              a.relevant
              OR a.state IN ('pending','queued','running','failed','blocked')
              OR a.extraction_state <> 'extracted'
              OR (a.role IN ('boq_line_items','boq_document') AND (
                  a.retrieval_state <> 'downloaded'
                  OR f.digest IS NULL
                  OR jsonb_array_length(coalesce(f.findings->'items','[]'::jsonb)) > 0
                  OR coalesce((f.findings->'sheet_coverage'->>'complete')::boolean, true) = false
                  OR EXISTS(
                      SELECT FROM jsonb_array_elements_text(coalesce(f.findings->'notes','[]'::jsonb)) n(v)
                      WHERE n.v ILIKE '%failed%' OR n.v ILIKE '%was capped%' OR n.v ILIKE '%may be unread%'
                         OR n.v ILIKE '%very little extractable text%' OR n.v ILIKE '%OCR%'
                         OR n.v ILIKE '%No readable%' OR n.v ILIKE '%Table geometry could not%'
                  )
              ))
          )
    )
)"""

RECOVERY_WINDOW_SQL = """
    t.procurement_status NOT IN ('closed','cancelled','withdrawn')
    AND (t.deadline_date IS NULL OR t.deadline_date >= (now() AT TIME ZONE 'Asia/Kolkata')::date)
"""

REVERSE_AUCTION_SQL = """(
    upper(coalesce(t.verified_reference,t.official_id)) LIKE 'GEM/%/R/%'
    OR t.url ~ '^https://bidplus[.]gem[.]gov[.]in/(showradocumentPdf|showdirectradocumentPdf)/'
)"""
BULK_RETRY_STAGE_SQL = "s.kind NOT IN ('gem_cancellation','ra_status')"

PORTALS_AVAILABLE_SQL = """
    NOT EXISTS (
        SELECT FROM scan_hosts h
        WHERE h.host=split_part(t.url,'/',3) AND h.block_code IS NOT NULL
    )
    AND NOT EXISTS (
        SELECT FROM source_observations o JOIN scan_hosts h ON
            (h.host=split_part(o.listing_url,'/',3) OR h.host=split_part(o.payload->>'url','/',3))
        WHERE o.tender_id=t.id AND o.source_key=ANY(:sources) AND h.block_code IS NOT NULL
    )
"""

BULK_RECOVERY_GUARDS_SQL = f"""
    NOT EXISTS(SELECT FROM active_tenders a WHERE a.id=t.id)
    AND NOT EXISTS(SELECT FROM upcoming_tenders u WHERE u.id=t.id)
    AND NOT {NON_QUALIFYING_BOQ_SQL}
    AND NOT {OUTSIDE_TARGET_SQL}
    AND NOT {REVERSE_AUCTION_SQL}
    AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id AND p.kind='amendment')
"""

STAGES = """
    WITH attempts AS (
        SELECT j.tender_id,s.kind,s.url,s.state,s.code,j.state AS job_state,j.id AS job_id,
               count(*) FILTER (WHERE s.code=ANY(:transient)) OVER (PARTITION BY j.tender_id,s.kind,s.url)
                    AS transient_attempts
        FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
        WHERE j.action<>'reprocess_saved' AND (CAST(:tender AS uuid) IS NULL OR j.tender_id=:tender)
    ), stages AS (
        SELECT DISTINCT ON (tender_id,kind,url) * FROM attempts ORDER BY tender_id,kind,url,job_id DESC
    )
"""


LATEST_JOB_SQL = """
    LEFT JOIN LATERAL (
        SELECT j.id,j.state,j.error_code,j.created_at FROM verification_jobs j
        WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
    ) latest ON true
"""

RETRY_STAGE_SQL = f"""
    s.url LIKE 'https://%' AND h.block_code IS NULL
    AND (h.next_allowed IS NULL OR h.next_allowed<=now())
    AND s.transient_attempts<:retry_limit
    AND (s.code=ANY(:transient) AND s.state IN ('failed','partial','blocked')
        OR :include_unreached AND s.state='queued')
    AND s.job_state NOT IN ('queued','running')
"""

NO_CURRENT_JOB_SQL = """
    NOT EXISTS(SELECT FROM verification_jobs j WHERE j.tender_id=t.id AND j.state IN ('queued','running'))
"""

NO_RECOVERY_HOLD_SQL = """
    coalesce(latest.error_code,'')<>ALL(:hold)
    AND (latest.state IS DISTINCT FROM 'blocked' OR coalesce(latest.error_code=ANY(:transient),false))
    AND NOT EXISTS (SELECT FROM stages held WHERE held.tender_id=t.id AND held.code=ANY(:hold))
"""

RECONCILIATION_CANDIDATES_SQL = STAGES + f"""
    , retryable_stages AS (
        SELECT s.tender_id,s.kind,s.url FROM stages s
        LEFT JOIN scan_hosts h ON h.host=split_part(s.url,'/',3)
        WHERE {RETRY_STAGE_SQL} AND {BULK_RETRY_STAGE_SQL}
    ), candidates AS (
        SELECT t.id,t.deadline,
            EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) AS has_region,
            CASE WHEN change.at IS NOT NULL THEN 'reopened'
                 WHEN latest.id IS NULL THEN 'stranded' ELSE 'retryable' END AS reconcile_kind
        FROM tenders t
        {LATEST_JOB_SQL}
        LEFT JOIN LATERAL (
            SELECT max(changed_at) AS at FROM (
                SELECT c.changed_at FROM verification_listing_changes c WHERE c.tender_id=t.id
                UNION ALL
                SELECT o.legal_change_at FROM source_observations o
                WHERE o.tender_id=t.id AND o.legal_change_at IS NOT NULL
            ) evidence
            WHERE latest.id IS NULL OR changed_at>=latest.created_at
        ) change ON true
        WHERE (CAST(:tender AS uuid) IS NULL OR t.id=:tender)
            AND (NOT :fresh_only OR change.at IS NOT NULL)
            AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
            AND (t.source_key=ANY(:sources) OR EXISTS(
                SELECT FROM source_observations o WHERE o.tender_id=t.id AND o.source_key=ANY(:sources)))
            AND {NO_CURRENT_JOB_SQL}
            AND {NO_RECOVERY_HOLD_SQL}
            AND {BULK_RECOVERY_GUARDS_SQL}
            AND {PORTALS_AVAILABLE_SQL}
            AND (
                (change.at IS NOT NULL AND t.procurement_status NOT IN ('cancelled','withdrawn'))
                OR (
                    {RECOVERY_WINDOW_SQL}
                    AND NOT (t.deadline_verified AND t.deadline<=now())
                    AND NOT t.auto_verification_conflict
                    AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
                    AND (latest.id IS NULL OR (
                        latest.state IN ('failed','partial','blocked') AND latest.error_code=ANY(:transient)
                        AND EXISTS (SELECT FROM retryable_stages s WHERE s.tender_id=t.id)
                    ))
                )
            )
    )
"""


def recovery_parameters(tender_id=None, *, include_unreached=False, fresh_only=False):
    return {"tender": tender_id, "sources": list(AUTOMATIC_SOURCES), "hold": list(HOLD_CODES),
            "transient": list(TRANSIENT), "retry_limit": MAX_RETRY_ATTEMPTS,
            "include_unreached": include_unreached, "fresh_only": fresh_only}


def eligible_stages(conn, tender_id=None, *, include_unreached=False, limit=250):
    return conn.execute(text(STAGES + f"""
        SELECT s.tender_id,s.kind,s.url FROM stages s JOIN tenders t ON t.id=s.tender_id
        LEFT JOIN scan_hosts h ON h.host=split_part(s.url,'/',3)
        {LATEST_JOB_SQL}
        WHERE {JAMMU_RECORD_ENABLED} AND t.review_state<>'excluded'
            AND {RECOVERY_WINDOW_SQL}
            AND {RETRY_STAGE_SQL}
            AND {NO_CURRENT_JOB_SQL}
            AND (CAST(:tender AS uuid) IS NOT NULL OR (
                {BULK_RECOVERY_GUARDS_SQL} AND {BULK_RETRY_STAGE_SQL} AND {NO_RECOVERY_HOLD_SQL}
                AND NOT (t.deadline_verified AND t.deadline<=now())
                AND NOT t.auto_verification_conflict
                AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
            ))
        ORDER BY EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) DESC,
                 t.deadline NULLS LAST,s.tender_id,s.kind,s.url LIMIT :limit
    """), {**recovery_parameters(tender_id, include_unreached=include_unreached), "limit": limit}).mappings().all()


def gap_report(conn, *, previous_institution_policy=False):
    rows = conn.execute(text(f"""
        WITH evidence AS (
            SELECT tender_id,
                bool_or(field IN ('buyer','buyer_name','organization')) AS buyer_confirmed,
                bool_or(field='delivery_address') AS consignee_confirmed,
                max(id) FILTER (WHERE field IN ('gem_corrigendum_result','effective_amendment_date')) AS amendment_ok,
                max(id) FILTER (WHERE field='gem_corrigendum_pending') AS amendment_pending
            FROM verification_evidence GROUP BY tender_id
        ), history AS (
            SELECT tender_id,count(*) AS attempts,
                bool_or(state IN ('queued','running')) AS in_progress,
                bool_or(error_code='INSTITUTION_EXCLUDED') AS legacy_exclusion
            FROM verification_jobs GROUP BY tender_id
        )
        SELECT t.id AS key,t.official_id,t.source_key,t.title,t.deadline,t.deadline_date,t.procurement_status,
            t.review_state, t.verification_at, {JAMMU_RECORD_ENABLED} AS automatic_record, COALESCE(h.attempts,0) AS attempts,
            coalesce(h.in_progress,false) AS in_progress,coalesce(h.legacy_exclusion,false) AS legacy_exclusion,
            EXISTS(SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed') AS equipment,
            EXISTS(SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id) AS equipment_destination_match,
            coalesce(e.buyer_confirmed,false) AS buyer_verified,
            coalesce(e.consignee_confirmed,false) AS consignee_verified,
            EXISTS(SELECT FROM tender_documents d WHERE d.tender_id=t.id AND d.provenance='official_retrieval') AS saved_original,
            EXISTS(SELECT FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
                   WHERE j.tender_id=t.id AND s.code=ANY(:human)) AS previously_blocked_by_portal,
            CASE WHEN EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) THEN 'target'
                 WHEN g.outside AND NOT g.unresolved THEN 'outside' ELSE 'unknown' END AS geography,
            ARRAY(SELECT region_key FROM current_tender_regions r WHERE r.tender_id=t.id ORDER BY region_key) AS regions,
            CASE WHEN t.deadline_verified AND t.deadline IS NOT NULL THEN 'exact'
                 WHEN t.deadline_date IS NOT NULL THEN 'date_only' ELSE 'unknown' END AS deadline_precision,
            (t.deadline_verified AND coalesce(t.deadline>now(),false)) AS exact_future_deadline,
            CASE WHEN t.deadline_verified THEN t.deadline>now()
                 WHEN t.deadline_date<(now() AT TIME ZONE 'Asia/Kolkata')::date THEN false END AS deadline_future,
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='gte_listed_end'
                ORDER BY e.observed_at DESC,e.id DESC LIMIT 1) AS gte_listed_end,
            coalesce(t.verification_at>=now()-interval '7 days',false) AS status_fresh,
            CASE WHEN EXISTS (SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id AND p.kind='amendment')
                    THEN 'unresolved' WHEN e.amendment_ok IS NOT NULL THEN 'checked' ELSE 'unknown' END AS amendments,
            ARRAY(SELECT p.url FROM pending_tender_legal_review p WHERE p.tender_id=t.id AND p.url LIKE 'https://%'
                ORDER BY p.observed_at DESC,p.url) AS pending_official_links,
            t.auto_verification_conflict AS contradictory_evidence, a.id IS NOT NULL AS verified_active,
            latest.state AS latest_job_state,latest.error_code AS latest_error
        FROM tenders t LEFT JOIN evidence e ON e.tender_id=t.id LEFT JOIN history h ON h.tender_id=t.id
        LEFT JOIN current_delivery_evidence g ON g.tender_id=t.id
        LEFT JOIN active_tenders a ON a.id=t.id
        LEFT JOIN LATERAL (SELECT state,error_code FROM verification_jobs j WHERE j.tender_id=t.id
                          ORDER BY id DESC LIMIT 1) latest ON true
        ORDER BY t.official_id,t.id
    """), {"human": list(HUMAN)}).mappings().all()
    summary = Counter()
    candidates = []
    for raw in rows:
        row = dict(raw)
        reported_end = row.pop("gte_listed_end")
        if gte_deadline_conflicts(reported_end, row["deadline"], row["deadline_date"]):
            row["original_closing_under_review"] = row["deadline"] or row["deadline_date"]
            row["gte_reported_closing"] = reported_end
            row["deadline"] = row["deadline_date"] = None
            row.update(deadline_future=None, exact_future_deadline=False, deadline_precision="conflicting",
                       amendments="unresolved", contradictory_evidence=True)
        eligible = row["review_state"] != "excluded" and not (previous_institution_policy and row["legacy_exclusion"])
        row["discovered"] = eligible
        row["missing_active_requirements"] = [name for name, met in (
            ("equipment", row["equipment"]), ("target_delivery", row["geography"] == "target"),
            ("future_exact_deadline", row["exact_future_deadline"]),
            ("official_open_status", row["procurement_status"] == "open"), ("fresh_status", row["status_fresh"]),
            ("consistent_evidence", not row["contradictory_evidence"]),
        ) if not met]
        if row["equipment"] and row["geography"] == "target" and not row["equipment_destination_match"]:
            row["missing_active_requirements"].append("equipment_destination_match")
        if row["pending_official_links"] or row["amendments"] == "unresolved":
            row["missing_active_requirements"].append("pending_legal_review")
        row["needs_human_assistance"] = row["latest_error"] in HUMAN or row["amendments"] == "unresolved"
        row["requires_additional_evidence"] = bool(row["missing_active_requirements"])
        row["may_reuse_saved_original"] = row["saved_original"] and (
            not row["buyer_verified"] or not row["consignee_verified"] or row["geography"] == "unknown" or not row["equipment"]
        )
        if eligible:
            summary["discovered"] += 1
            summary[row["geography"]] += 1
            summary["confirmed_equipment"] += row["equipment"]
            summary["open_status"] += row["procurement_status"] == "open"
            summary["future_exact_deadline"] += row["exact_future_deadline"]
            summary["verified_active"] += row["verified_active"]
            summary["unresolved_tenders"] += not row["verified_active"] and row["latest_job_state"] in ("partial","failed","blocked")
            summary["open_with_target_delivery"] += row["procurement_status"] == "open" and row["geography"] == "target"
        candidates.append(row)
    return {"summary": dict(summary), "candidates": candidates}


def classify_recovery(report, retryable):
    counts = Counter()
    for row in report["candidates"]:
        if not row["discovered"] or not row["automatic_record"]:
            state = "excluded"
        elif row["verified_active"]:
            state = "verified_active"
        elif row["procurement_status"] in {"closed", "cancelled", "withdrawn"} or row["deadline_future"] is False:
            state = "closed_or_expired"
        elif row["geography"] == "outside":
            state = "outside_regions"
        elif row["in_progress"]:
            state = "in_progress"
        elif row["key"] in retryable:
            state = "retryable_stage"
        elif row["contradictory_evidence"] or row["needs_human_assistance"]:
            state = "requires_review"
        elif row["may_reuse_saved_original"]:
            state = "saved_original_needs_evidence"
        elif not row["saved_original"]:
            state = "needs_original"
        else:
            state = "needs_official_status_or_amendment"
        row["recovery_state"] = state
        counts[state] += 1
    report["recovery_counts"] = dict(counts)
