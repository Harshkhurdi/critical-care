"""Canonical tender evidence gaps and bounded recovery of unfinished checks."""

from collections import Counter
from urllib.parse import urlsplit

from sqlalchemy import text

from critical_app.adapters import gem
from critical_app.adapters.aiims_jammu import (
    DIRECT_JAMMU_AUTOMATION_ENABLED, HOST as JAMMU_HOST, JAMMU_RECORD_ENABLED,
)
from critical_app.adapters.gem_global import LISTING as GTE_LISTING
from critical_app.adapters.nic_chamba import SOURCE_URL as CHAMBA_LISTING
from critical_app.adapters.types import FetchError
from critical_app.auto_verify_sources import (
    AUTOMATIC_SOURCES, BILASPUR_LISTINGS, INSTITUTION_LISTINGS, JAMMU_LISTINGS,
    REGIONAL_INSTITUTION_LISTINGS, RISHIKESH_LISTINGS, document_route, hll_lookup_unit, hll_position,
    institution_listing_page,
)
from critical_app.gte_deadlines import gte_deadline_conflicts
from critical_app.portal_route_policy import HLL_REGISTER_KEY_PREFIX, blocked_resource_sql, operation_hold_keys
from critical_app.source_capabilities import DIRECT_OPT_IN_SOURCES

TRANSIENT = (
    "NETWORK_ERROR", "NETWORK_TIMEOUT", "TIMEOUT", "RATE_LIMITED", "TLS_VERIFICATION_FAILED",
    "CONNECTION_ERROR", "DNS_FAILURE", "SOURCE_UNAVAILABLE", "PERSISTENCE_ERROR",
)
HUMAN = ("CAPTCHA_REQUIRED", "AUTH_REQUIRED", "ACCESS_DENIED", "LEGAL_ACCESS_DENIED", "ROBOTS_DISALLOWED", "ROBOTS_UNVERIFIED")
MAX_RETRY_ATTEMPTS = 3
RECORD_HOLDS = (
    "PAUSED", "OPERATOR_HOLD", "CANCELLED", "EXCLUDED", "INSTITUTION_EXCLUDED",
    "IDENTITY_MISMATCH", "DUPLICATE_REFERENCE", "LOW_DISK_SPACE",
)
LEGAL_HOLDS = (
    "BUYER_CLARIFICATION", "BUYER_CLARIFICATION_REQUIRED", "MATERIAL_AMENDMENT_REVIEW",
    "AMENDMENT_REVIEW", "AMENDMENT_DATE_UNVERIFIED", "AMENDMENT_DEADLINE_UNVERIFIED",
    "TERMINAL_STATUS_UNRESOLVED", "RA_STAGE_UNVERIFIED", "FIELD_CONFLICT",
)
HOLD_CODES = HUMAN + RECORD_HOLDS + LEGAL_HOLDS

OUTSIDE_TARGET_SQL = """(
    NOT EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id)
    AND EXISTS(SELECT FROM current_delivery_evidence e WHERE e.tender_id=t.id AND e.outside AND NOT e.unresolved)
)"""

NON_QUALIFYING_BOQ_SQL = """(
    NOT EXISTS(SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')
    AND NOT EXISTS(SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id)
    AND (EXISTS (
        SELECT FROM verification_evidence e JOIN tender_documents d ON d.tender_id=e.tender_id
            AND d.digest=e.document_hash AND d.source_url=e.source_url
        WHERE e.tender_id=t.id AND e.field='purchase_scope_non_qualifying'
          AND d.provenance='official_retrieval' AND e.source_url=t.url
    ) OR (EXISTS(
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
    )))
)"""

EFFECTIVE_STATUS_JOIN = """
    LEFT JOIN LATERAL (
        SELECT e.value AS status FROM verification_evidence e
        WHERE e.tender_id=t.id
          AND e.field IN ('effective_terminal_status','effective_procurement_status')
          AND e.value IN ('closed','cancelled','withdrawn','under_evaluation','awarded','retendered')
          AND e.observed_at<=now() AND (t.verification_at IS NULL OR e.observed_at>=t.verification_at)
        ORDER BY e.observed_at DESC,e.id DESC LIMIT 1
    ) official_terminal ON true
"""
TERMINAL_STATUSES = ("closed", "cancelled", "withdrawn", "under_evaluation", "awarded", "retendered")
RECOVERY_WINDOW_SQL = """
    official_terminal.status IS NULL AND t.procurement_status NOT IN ('closed','cancelled','withdrawn')
    AND (t.deadline_date IS NULL OR t.deadline_date >= (now() AT TIME ZONE 'Asia/Kolkata')::date)
"""

REVERSE_AUCTION_SQL = """(
    upper(coalesce(t.verified_reference,t.official_id)) LIKE 'GEM/%/R/%'
    OR t.url ~ '^https://bidplus[.]gem[.]gov[.]in/(showradocumentPdf|showdirectradocumentPdf)/'
)"""


PORTALS_AVAILABLE_SQL = """
    EXISTS (
        SELECT FROM (
            SELECT t.url,t.source_key WHERE t.source_key=ANY(:sources)
            UNION ALL
            SELECT o.payload->>'url',o.source_key FROM source_observations o
            WHERE o.tender_id=t.id AND o.source_key=ANY(:sources)
        ) routes
        LEFT JOIN scan_hosts h ON h.host=split_part(routes.url,'/',3)
        WHERE starts_with(routes.url,'https://') AND h.block_code IS NULL
          AND NOT EXISTS (
              SELECT FROM portal_listing_holds r WHERE r.host=h.host AND r.source_key=routes.source_key
                AND r.url=routes.url AND r.method='GET' AND r.page_key='verification:document'
                AND r.cleared_at IS NULL AND r.cooldown_until>clock_timestamp()
          )
    )
"""

# The full verification path checks every publisher. Recovery can instead run
# exact, independent stages. A restriction on one host stays on that host.
# A review decision applies to every recovery stage, including original URLs
# synthesized from observations after a status-only job ends.
LATEST_MANUAL_REVIEW_SQL = """
    (SELECT m.decision FROM manual_review_decisions m
     WHERE m.tender_id=t.id ORDER BY m.id DESC LIMIT 1)
"""

LATEST_JOB_SQL = """
    LEFT JOIN LATERAL (
        SELECT j.id,j.state,j.error_code,j.created_at FROM verification_jobs j
        WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
    ) latest ON true
"""

RECOVERY_CONTEXT = f"""
    WITH attempts AS (
        SELECT j.tender_id,s.kind,s.url,s.state,s.code,s.continuation,j.action,j.state AS job_state,j.id AS job_id,s.id AS step_id,
            count(*) FILTER (WHERE s.code=ANY(:transient)) OVER (
                PARTITION BY j.tender_id,s.kind,s.url) AS transient_attempts
        FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
        WHERE j.action<>'reprocess_saved' AND (CAST(:tender AS uuid) IS NULL OR j.tender_id=:tender)
    ), stages AS (
        SELECT DISTINCT ON (tender_id,kind,url) * FROM attempts ORDER BY tender_id,kind,url,job_id DESC
    ), stage_history AS (
        SELECT tender_id,jsonb_agg(to_jsonb(s)-'tender_id' ORDER BY kind,url) AS history
        FROM stages s GROUP BY tender_id
    ), published AS (
        SELECT DISTINCT ON (o.tender_id,o.source_key,o.listing_url)
            o.tender_id,o.source_key,o.listing_url,o.payload->>'url' AS url
        FROM source_observations o WHERE o.tender_id IS NOT NULL AND o.source_key=ANY(:sources)
            AND (CAST(:tender AS uuid) IS NULL OR o.tender_id=:tender)
            AND coalesce(o.payload->>'legal_notice','false')<>'true'
            AND coalesce(o.payload->>'kind','')<>'supplemental'
        ORDER BY o.tender_id,o.source_key,o.listing_url,coalesce(o.reappeared_at,o.observed_at) DESC,o.id DESC
    ), routes AS (
        SELECT tender_id,jsonb_agg(to_jsonb(p)-'tender_id' ORDER BY source_key,listing_url) AS originals
        FROM published p GROUP BY tender_id
    ), pending AS (
        SELECT tender_id,bool_or(kind='amendment') AS amendment,array_agg(url) AS urls
        FROM pending_tender_legal_review GROUP BY tender_id
    )
    SELECT t.id,t.url,t.source_key,coalesce(t.verified_reference,t.official_id) AS reference,
        latest.id AS job_id,latest.state AS job_state,latest.error_code,
        {LATEST_MANUAL_REVIEW_SQL} AS manual_decision,
        t.review_state='excluded' OR NOT {JAMMU_RECORD_ENABLED} AS excluded,
        (official_terminal.status IS NOT NULL OR t.procurement_status IN ('cancelled','withdrawn')) AS terminal,
        ({RECOVERY_WINDOW_SQL}) AND NOT coalesce(t.deadline_verified AND t.deadline<=now(),false) AS current_window,
        t.auto_verification_conflict AS conflict, pending.amendment,pending.urls AS pending_urls,
        EXISTS(SELECT FROM verification_jobs j WHERE j.tender_id=t.id AND j.state IN ('queued','running')) AS in_progress,
        EXISTS(SELECT FROM active_tenders a WHERE a.id=t.id) AS active,
        EXISTS(SELECT FROM upcoming_tenders u WHERE u.id=t.id) AS upcoming,
        {REVERSE_AUCTION_SQL} AS auction,{NON_QUALIFYING_BOQ_SQL} AS non_qualifying,
        {OUTSIDE_TARGET_SQL} AS outside,
        EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) AS has_region,
        t.source_key=ANY(:sources) OR routes.tender_id IS NOT NULL AS automatic,
        change.at IS NOT NULL AS changed,
        history.history,routes.originals,
        ARRAY(SELECT source_url FROM tender_documents d WHERE d.tender_id=t.id
            AND d.provenance='official_retrieval') AS saved_urls
    FROM tenders t
    {EFFECTIVE_STATUS_JOIN}
    {LATEST_JOB_SQL}
    LEFT JOIN stage_history history ON history.tender_id=t.id
    LEFT JOIN routes ON routes.tender_id=t.id
    LEFT JOIN pending ON pending.tender_id=t.id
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
        AND (:diagnostics OR change.at IS NOT NULL OR ({RECOVERY_WINDOW_SQL}))
    ORDER BY CASE WHEN :prioritize_closing THEN
        2*(EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id))::int
        +(EXISTS(SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed'))::int
        +(coalesce(t.deadline_verified AND t.deadline>now(),false))::int
        +(t.procurement_status='open' AND official_terminal.status IS NULL)::int
    END DESC NULLS LAST,changed DESC,has_region DESC,t.deadline NULLS LAST,t.id
"""


def enabled_sources():
    return [key for key in AUTOMATIC_SOURCES if key != "aiims-jammu" or DIRECT_JAMMU_AUTOMATION_ENABLED]


def route_host(url):
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.netloc == parts.hostname:
            return parts.hostname
    except (UnicodeError, ValueError):
        pass
    return None


def stage_publisher(kind, url, observation_sources, canonical_source, canonical_url):
    host = route_host(url)
    if host == "bidplus.gem.gov.in":
        return "gem"
    if host == "bidplus-global.gem.gov.in":
        return "gem-global"
    if kind in INSTITUTION_LISTINGS:
        return INSTITUTION_LISTINGS[kind]
    if kind == "chamba_submission":
        return "hp-etenders"
    if url in observation_sources:
        return observation_sources[url]
    if host == "www.lifecarehll.com":
        return "hll"
    if host and host == route_host(canonical_url):
        return canonical_source
    return None


def restricted_publishers(conn):
    return set(conn.execute(text("""
        SELECT key FROM sources WHERE status IN ('user_disabled','permission_required','manual_only')
          OR (key=ANY(:opt_in) AND NOT direct_opt_in)
    """), {"opt_in": list(DIRECT_OPT_IN_SOURCES)}).scalars())


def stale_refresh_eligible(tender, *, recovered_clock=False):
    """Use the same effective decisions, conflicts and candidate lines as the register."""
    return (
        tender.primary_disposition in {"verified_active", "likely_active", "awaiting_verification"}
        and (tender.official_status == "open" or tender.effective_procurement_status == "likely_active"
             or (recovered_clock and tender.official_status == "unknown"))
        and tender.deadline_verification == "exact" and tender.deadline is not None and tender.deadline > tender.evaluated_at
        and not {"extraction_failed", "legal_or_amendment_hold", "portal_blocked"}.intersection(tender.active_gaps)
        and not tender.legal_holds
        and bool(tender.confirmed_category_keys or tender.candidate_category_keys)
        and bool(gem.BID_NUMBER.fullmatch(tender.id)) and "/B/" in tender.id
    )


def stale_refresh_candidates(conn, *, tender_id, publishers):
    """Only the exact GeM ongoing check can renew an open status automatically."""
    from critical_app.overview import read_tender_register
    from critical_app.overview_adjudication import (
        DISABLED_OR_MANUAL_SOURCE_STATUSES, EXTERNAL_BLOCK_CODES, HUMAN_REVIEW_CODES,
    )

    key, url, method = verification_operation("gem_status", gem.LISTING, None)
    hold = blocked_resource_sql(host=":host", url=":url", method=":method",
                                page_key=":page_key", source_key="'gem'")
    # A replay can supply an exact time for a date-only bid. That invalidates
    # the old open decision. Request a new check once, never copy its timestamp.
    candidates = dict(conn.execute(text(f"""
        SELECT t.id, (t.verification_at IS NULL AND EXISTS (
            SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
            JOIN verification_evidence clock ON clock.job_id=j.id AND clock.tender_id=t.id
                AND clock.document_hash=s.digest AND clock.source_url=s.url
            JOIN tender_documents d ON d.tender_id=t.id AND d.digest=s.digest AND d.source_url=s.url
            WHERE j.tender_id=t.id AND j.action='reprocess_saved' AND j.id>coalesce(latest.id,0)
              AND j.state IN ('complete','partial') AND j.error_code IS NULL
              AND d.provenance='official_retrieval' AND s.kind='document' AND s.state='complete'
              AND clock.field='original_deadline'
              AND clock.value=to_char(t.deadline AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI:SS') || '+05:30'
              AND EXISTS (SELECT FROM verification_evidence ref WHERE ref.job_id=j.id
                  AND ref.field='bid_reference' AND ref.document_hash=s.digest AND ref.source_url=s.url
                  AND upper(ref.value)=upper(coalesce(t.verified_reference,t.official_id)))
        )) AS recovered_clock
        FROM tenders t JOIN sources src ON src.key=t.source_key
        JOIN sources publisher ON publisher.key='gem'
        {LATEST_JOB_SQL}
        WHERE (CAST(:tender AS uuid) IS NULL OR t.id=:tender)
          AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
          AND t.procurement_status IN ('open','unknown') AND NOT t.auto_verification_conflict
          AND t.deadline_verified AND t.deadline>now()
          AND (t.verification_at IS NULL OR t.verification_at<now()-interval '6 days')
          AND (t.source_key=ANY(:publishers) OR EXISTS (
              SELECT FROM source_observations o WHERE o.tender_id=t.id AND o.source_key='gem'))
          AND src.status<>ALL(:disabled) AND publisher.status<>ALL(:disabled)
          AND (src.key<>ALL(:opt_in) OR src.direct_opt_in)
          AND (publisher.key<>ALL(:opt_in) OR publisher.direct_opt_in)
          AND NOT EXISTS (SELECT FROM scan_hosts h WHERE h.host=:host AND
              (h.block_code IS NOT NULL OR h.next_allowed>now() OR h.lease_until>now()))
          AND {hold} IS NULL
          AND NOT EXISTS (SELECT FROM manual_review_decisions m WHERE m.tender_id=t.id)
          AND NOT EXISTS (SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
          AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id AND (
              j.state IN ('queued','running') OR (j.action<>'reprocess_saved'
                  AND coalesce(j.finished_at,j.created_at)>=now()-interval '12 hours')))
          AND latest.state IS DISTINCT FROM 'blocked' AND coalesce(latest.error_code,'')<>ALL(:holds)
          AND NOT EXISTS (SELECT FROM verification_steps s WHERE s.job_id=latest.id AND s.code=ANY(:holds))
          AND NOT EXISTS (
              SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
              WHERE j.tender_id=t.id AND s.kind='gem_status' AND (
                  s.code=ANY(:transient) OR (j.action IN ('recheck_status','refresh_stale') AND s.state IN ('partial','failed','blocked')
                    AND (t.verification_at IS NULL OR j.created_at>=t.verification_at)))
              GROUP BY j.tender_id HAVING count(*)>=:attempts)
    """), {
        "tender": tender_id, "publishers": list(publishers), "opt_in": list(DIRECT_OPT_IN_SOURCES),
        "disabled": list(DISABLED_OR_MANUAL_SOURCE_STATUSES), "page_key": key, "host": route_host(url),
        "url": url, "method": method, "transient": list(TRANSIENT), "attempts": MAX_RETRY_ATTEMPTS,
        "holds": list((set(HOLD_CODES) | HUMAN_REVIEW_CODES | EXTERNAL_BLOCK_CODES | {"USER_DISABLED"})
                      - {"EXTRACTION_FAILED"}),
    }).all())
    if not candidates:
        return []
    # The register orders the earliest exact closing first and rejects unresolved
    # legal checks, terminal evidence, GTE conflicts and out-of-scope records.
    return [t.key for t in read_tender_register(conn, ids=list(candidates))
            if stale_refresh_eligible(t, recovered_clock=candidates[t.key])]


def observed_route_publishers(conn, tender_id, urls):
    if not urls:
        return {}
    return dict(conn.execute(text("""
        SELECT DISTINCT ON (route.url) route.url,o.source_key
        FROM source_observations o JOIN sources s ON s.key=o.source_key
        CROSS JOIN LATERAL (
            SELECT o.payload->>'url' AS url
            UNION ALL
            SELECT link->>'url' FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(o.payload->'linked_notices')='array'
                     THEN o.payload->'linked_notices' ELSE '[]'::jsonb END
            ) link
        ) route
        WHERE o.tender_id=:id AND route.url=ANY(:urls)
        ORDER BY route.url,(s.status IN ('user_disabled','permission_required','manual_only')),
                 o.observed_at DESC,o.id DESC
    """), {"id": tender_id, "urls": list(urls)}).all())


def reviewed_stage(kind, url):
    """Old stage rows and newly linked files must pass the current adapter rules."""
    if not DIRECT_JAMMU_AUTOMATION_ENABLED and (kind == "jammu_listing" or route_host(url) == JAMMU_HOST):
        return False
    if kind in {"document", "related"}:
        return bool(document_route(url))
    if kind == "hll_listing":
        return bool(hll_position(url))
    if kind in REGIONAL_INSTITUTION_LISTINGS:
        return institution_listing_page(kind, url) is not None
    return url in {
        "gem_status": (gem.LISTING,), "gte_status": (GTE_LISTING,), "gem_cancellation": (gem.LISTING,),
        "ra_status": (gem.LISTING,), "chamba_submission": (CHAMBA_LISTING,),
        "bilaspur_listing": BILASPUR_LISTINGS, "rishikesh_listing": RISHIKESH_LISTINGS,
        "jammu_listing": JAMMU_LISTINGS,
    }.get(kind, ())


def verification_operation(kind, url, reference, continuation=None, *, allow_expired=False):
    """Resolve the hold identity used for the next request under the host lease."""
    key = f"verification:{kind}"
    if kind == "hll_listing":
        unit_key, url = hll_lookup_unit(url, reference, continuation, allow_expired=allow_expired)
        if unit_key.startswith(HLL_REGISTER_KEY_PREFIX):
            key = unit_key
    elif kind in REGIONAL_INSTITUTION_LISTINGS:
        page = institution_listing_page(kind, url)
        if page is None:
            raise FetchError("UNSUPPORTED_ROUTE", "The regional listing is outside the reviewed scope.")
        # Listing scans and verification GETs must share the same exact hold.
        key = page.key
    method = "POST" if kind in {"gem_status", "gte_status", "ra_status", "gem_cancellation"} else "GET"
    return key, url, method


def operation_gates(scoped, source, operation):
    key, url, method = operation
    return [gate for match_key in operation_hold_keys(source, key, method)
            if (gate := scoped.get((route_host(url), source, match_key, url, method)))]


def record_barrier(row, *, targeted):
    if row["excluded"]:
        return "EXCLUDED", "Review the exclusion or disabled publisher. Keep the captured evidence."
    if row["in_progress"]:
        return "IN_PROGRESS", "Wait for the current verification job to finish."
    if row["terminal"] or not row["current_window"] and not row["changed"]:
        return "CLOSED_OR_EXPIRED", "Retain the historical evidence. Check for an official reopening."
    if row["manual_decision"] in {"review", "exclude"}:
        return "OPERATOR_HOLD", "Resolve the operator's review decision before resuming recovery."
    if row["error_code"] in RECORD_HOLDS:
        return row["error_code"], "Resolve the record-level hold before resuming automatic recovery."
    if targeted:
        return None
    if row["active"] or row["upcoming"]:
        return "ALREADY_VERIFIED", "Use a scheduled or explicit status check when freshness is due."
    if row["outside"] or row["non_qualifying"]:
        return "OUTSIDE_SCOPE", "A new qualifying purchase line or contractual allocation is required."
    if row["auction"]:
        return "REVERSE_AUCTION", "Verify the auction stage, parent bid and participation conditions separately."
    if not row["automatic"]:
        return "MANUAL_SOURCE", "Obtain the matching official original through an authorized publication route."
    history = row["history"] or []
    codes = [row["error_code"], *(step["code"] for step in history)]
    if code := next((code for code in codes if code in RECORD_HOLDS), None):
        return code, "Resolve the record-level hold before resuming automatic recovery."
    if row["error_code"] in HUMAN and not any(
        step["job_id"] == row["job_id"] and step["code"] in HUMAN and route_host(step["url"])
        for step in history
    ):
        return row["error_code"], "The blocked publisher is unidentified. Review the original job before retrying."
    return None


def stage_outcome(row, step, *, barrier, block_code, cooldown, legal, targeted, include_unreached,
                  route_hold_elapsed):
    kind, url, state, code = step["kind"], step["url"], step["state"], step["code"]
    host = route_host(url)
    if barrier:
        return False, *barrier
    if not DIRECT_JAMMU_AUTOMATION_ENABLED and (kind == "jammu_listing" or host == JAMMU_HOST):
        return False, "USER_DISABLED", "Use an independently published GeM or CPPP source."
    if not host or not reviewed_stage(kind, url):
        return False, "UNSUPPORTED_ROUTE", "Review the publisher's original manually and import the exact file."
    if block_code:
        return False, block_code, "Wait for this access hold or use a permitted publication or manual import."
    if host in cooldown:
        return False, "COOLDOWN", "Wait for the publisher's request interval to elapse."
    if step.get("action") == "refresh_stale":
        return False, "REFRESH_PENDING", "The scheduled refresh will recheck eligibility and the retry interval."
    if not targeted and kind in {"gem_cancellation", "ra_status"}:
        return False, "SPECIAL_LEGAL_STAGE", "Use the dedicated exact-reference legal review."
    if not targeted and legal and (kind != "document" or url in (row["pending_urls"] or [])):
        return False, "LEGAL_REVIEW", "Review the dated amendment or conflicting source before changing legal status."
    if step["transient_attempts"] >= MAX_RETRY_ATTEMPTS:
        return False, "RETRY_LIMIT", "Check the publisher or a new official file before another attempt."
    if state == "unattempted":
        if url in row["saved_urls"]:
            return False, "ORIGINAL_SAVED", "Use protected local replay when a new extraction method is available."
        return True, "NEW_ORIGINAL", "Verify this separately published original against the exact tender identity."
    if state == "queued" and include_unreached:
        return True, "NOT_REACHED", "Resume only the stage the earlier job did not reach."
    if code in TRANSIENT and state in {"failed", "partial", "blocked"}:
        return True, "TRANSIENT_FAILURE", "Retry this stage within its remaining attempt budget."
    if route_hold_elapsed and code in {"CAPTCHA_REQUIRED", "ACCESS_DENIED"} and state in {"failed", "partial", "blocked"}:
        return True, "ROUTE_COOLDOWN_ELAPSED", "Retry the exact reviewed route after its cooldown."
    if code in HUMAN:
        return False, code, "Obtain permission for this route or import a permitted official original."
    if code in LEGAL_HOLDS or kind == "related":
        return False, code or "LEGAL_REVIEW", "Check the matching dated amendment and its effective terms."
    return False, code or "NO_NEW_EVIDENCE", "Provide new matching evidence or review the retained original."


def recovery_plan(conn, tender_id=None, *, fresh_only=False, include_unreached=False, diagnostics=None, targeted=False,
                  prioritize_closing=False):
    """Single eligibility decision for worker, controls and operator diagnostics."""
    gates = conn.execute(text("""
        SELECT host,block_code,next_allowed,next_allowed>now() AS cooling
        FROM scan_hosts WHERE block_code IS NOT NULL OR next_allowed>now()
    """)).mappings().all()
    blocked = {gate["host"]: gate["block_code"] for gate in gates if gate["block_code"]}
    cooldown = {gate["host"]: gate["next_allowed"] for gate in gates if gate["cooling"]}
    route_gates = conn.execute(text(f"""
        SELECT host,source_key,page_key,url,method,block_code,last_seen_at,cooldown_until,
            cleared_at IS NULL AND cooldown_until>clock_timestamp() AS held
        FROM portal_listing_holds WHERE starts_with(page_key,'verification:')
            OR (source_key='hll' AND method='GET' AND starts_with(page_key,'{HLL_REGISTER_KEY_PREFIX}'))
            OR (source_key=ANY(:regional_sources) AND method='GET')
    """), {"regional_sources": list(REGIONAL_INSTITUTION_LISTINGS.values())}).mappings()
    scoped = {(r["host"], r["source_key"], r["page_key"], r["url"], r["method"]): r for r in route_gates}
    restricted = restricted_publishers(conn)
    rows = conn.execute(text(RECOVERY_CONTEXT), {
        "tender": tender_id, "fresh_only": fresh_only, "transient": list(TRANSIENT),
        "diagnostics": diagnostics is not None, "sources": enabled_sources(), "prioritize_closing": prioritize_closing,
    }).mappings()
    candidates = []
    for row in rows:
        history = row["history"] or []
        originals = row["originals"] or []
        barrier = record_barrier(row, targeted=targeted)
        if barrier and diagnostics is None:
            continue
        legal = (row["conflict"] or row["pending_urls"] or row["error_code"] in LEGAL_HOLDS
                 or any(s["code"] in LEGAL_HOLDS for s in history))
        sources = {r["url"]: r["source_key"] for r in originals if r["url"]}
        options = {(s["kind"], s["url"]): s for s in history}
        sources.update(observed_route_publishers(conn, row["id"], {url for kind, url in options if kind == "related"}))
        for original in originals:
            route = document_route(original["url"])
            if not route:
                continue
            url = route[0]
            sources[url] = original["source_key"]
            options.setdefault(("document", url), {
                "kind": "document", "url": url, "state": "unattempted", "code": None, "transient_attempts": 0,
            })
        selected, decisions = [], []
        available = set()
        for (kind, url), step in options.items():
            host = route_host(url)
            publisher = stage_publisher(kind, url, sources, row["source_key"], row["url"])
            source = publisher or row["source_key"]
            invalid_operation = False
            history_gates, active_gates = [], []
            try:
                first = verification_operation(kind, url, row["reference"])
                history_unit = (verification_operation(kind, url, row["reference"], step["continuation"],
                                                       allow_expired=True)
                                if step.get("continuation") else first)
                history_gates = operation_gates(scoped, source, history_unit)
                active_gates = [gate for gate in history_gates if gate["held"]]
                if first != history_unit:
                    # A recovery job starts a new snapshot. Check that first
                    # request as well as the operation that ended the prior job.
                    active_gates.extend(gate for gate in operation_gates(scoped, source, first) if gate["held"])
            except FetchError:
                invalid_operation = True
            latest_gate = max(active_gates, key=lambda gate: gate["last_seen_at"], default=None)
            route_block = latest_gate["block_code"] if latest_gate else None
            block_code = blocked.get(host) or route_block
            route_cooldown = max((gate["cooldown_until"] for gate in active_gates), default=None)
            if (host and not block_code and not invalid_operation and host not in cooldown
                    and publisher not in restricted and reviewed_stage(kind, url)):
                available.add(host)
            if step["state"] == "complete":
                continue
            if publisher in restricted:
                eligible, reason, action = False, "USER_DISABLED", "Use a permitted independent publication or manual import."
            elif invalid_operation and not barrier and not block_code:
                eligible, reason, action = False, "UNSUPPORTED_ROUTE", "Review the retained HLL checkpoint before retrying."
            else:
                eligible, reason, action = stage_outcome(
                    row, step, barrier=barrier, block_code=block_code, cooldown=cooldown, legal=legal,
                    targeted=targeted, include_unreached=include_unreached,
                    route_hold_elapsed=bool(history_gates) and not active_gates,
                )
            if eligible:
                selected.append({"kind": kind, "url": url})
            if diagnostics is not None:
                decisions.append({
                    "step_id": step.get("step_id"), "job_id": step.get("job_id"), "state": step["state"],
                    "host": host if reviewed_stage(kind, url) or host == JAMMU_HOST else None,
                    "source_key": source, "kind": kind,
                    "code": step["code"], "reason": reason, "required_action": action,
                    "retry_eligible": eligible, "transient_attempts": step["transient_attempts"],
                    "next_allowed": max(filter(None, (route_cooldown, cooldown.get(host))), default=None),
                })
        if diagnostics is not None:
            for decision in decisions:
                decision["alternative_hosts"] = sorted(available - {decision["host"]})
            diagnostics[row["id"]] = decisions
        if barrier:
            continue
        # Only a fresh change or a first discovery may request a full legal recheck.
        # Otherwise submit exact unfinished stages, even when another publisher failed.
        hosts = {route_host(r["url"]) for r in originals
                 if stage_publisher("document", r["url"], sources, row["source_key"], row["url"]) not in restricted}
        if row["source_key"] in enabled_sources() and row["source_key"] not in restricted:
            hosts.add(route_host(row["url"]))
        full = (row["changed"] or row["job_id"] is None) and not (
            row["amendment"] or row["error_code"] in HOLD_CODES or
            any(s["code"] in HOLD_CODES for s in history) or
            row["job_state"] == "blocked" and row["error_code"] not in TRANSIENT or
            not row["changed"] and legal or not (hosts - {None, *blocked})
        )
        if full:
            kind = "reopened" if row["changed"] else "stranded"
        elif selected:
            kind = "retryable"
        else:
            continue
        candidates.append({"id": row["id"], "reconcile_kind": kind, "stages": selected})
    return candidates


def eligible_stages(conn, tender_id=None, *, include_unreached=False, limit=250, diagnostics=None):
    candidates = recovery_plan(conn, tender_id, targeted=tender_id is not None,
                               include_unreached=include_unreached, diagnostics=diagnostics)
    return [{"tender_id": candidate["id"], **step} for candidate in candidates
            for step in candidate["stages"] if candidate["reconcile_kind"] == "retryable"][:limit]


def add_evidence_inventory(conn, candidates):
    """Attach the local evidence trail without treating an attachment as a bid original."""
    from critical_app.attachments import attachment_review_action

    records = {row["key"]: row for row in candidates}
    for row in candidates:
        row.update(local_originals=[], attachments=[], evidence_history=[], equipment_lines=[])
    for item in conn.execute(text("""
        SELECT d.tender_id,d.id,d.filename,d.imported_at,d.provenance,f.kind,
            f.findings->>'parser_version' AS parser_version,d.manual_amendment_at IS NOT NULL AS manual_amendment
        FROM tender_documents d JOIN document_files f USING(digest)
        WHERE NOT EXISTS (SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest)
        ORDER BY d.tender_id,d.imported_at,d.id
    """)).mappings():
        data = dict(item)
        records[data.pop("tender_id")]["local_originals"].append(data)
    for item in conn.execute(text("""
        SELECT d.tender_id,d.id AS parent_document_id,p.page_number,a.id,a.role,a.kind,a.state,
            a.outcome,a.retrieval_state,a.extraction_state,a.verification_state,a.host,a.last_error,
            a.retry_at,a.digest IS NOT NULL AS digest,a.detail
        FROM tender_documents d JOIN attachment_parents p ON p.parent_document_id=d.id
        JOIN attachment_inspections a ON a.id=p.attachment_id
        ORDER BY d.tender_id,d.id,p.page_number,a.id
    """)).mappings():
        data = dict(item)
        data["review_reason"], data["required_action"] = attachment_review_action(item)
        data["stored"] = data.pop("digest")
        data.pop("detail")
        records[data.pop("tender_id")]["attachments"].append(data)
    for item in conn.execute(text("""
        SELECT tender_id,category_key,classification,description,quantity,quantity_unit,evidence
        FROM tender_items ORDER BY tender_id,item_key
    """)).mappings():
        data = dict(item)
        records[data.pop("tender_id")]["equipment_lines"].append(data)
    for item in conn.execute(text("""
        SELECT DISTINCT ON (e.tender_id,e.field,e.value,e.location,e.source_url,e.document_hash)
            e.tender_id,e.id,e.field,e.value,e.location,e.source_url,e.observed_at,e.parser_version
        FROM verification_evidence e WHERE e.field IN (
            'submission_start','submission_deadline','original_deadline','revised_deadline','amended_deadline',
            'effective_amendment_date','official_amendment_submission_deadline','published_deadline_revision',
            'gte_listed_end','delivery_address','delivery_region','delivery_outside','delivery_unresolved',
            'unreviewed_amendment_terms','purchase_scope_review','extraction_note','conflict')
        ORDER BY e.tender_id,e.field,e.value,e.location,e.source_url,e.document_hash,e.observed_at DESC,e.id DESC
    """)).mappings():
        data = dict(item)
        data["host"] = route_host(data.pop("source_url"))
        records[data.pop("tender_id")]["evidence_history"].append(data)
    for row in candidates:
        row["evidence_history"].sort(key=lambda event: (event["observed_at"], event["id"]))


def gap_report(conn, *, previous_institution_policy=False):
    rows = conn.execute(text(f"""
        WITH evidence AS (
            SELECT tender_id,
                bool_or(field IN ('buyer','buyer_name','organization')) AS buyer_confirmed,
                bool_or(field='delivery_address') AS consignee_confirmed,
                bool_or(field='buyer_clarification') AS buyer_clarification,
                max(id) FILTER (WHERE field IN ('gem_corrigendum_result','effective_amendment_date')) AS amendment_ok,
                max(id) FILTER (WHERE field='gem_corrigendum_pending') AS amendment_pending
            FROM verification_evidence GROUP BY tender_id
        ), history AS (
            SELECT tender_id,count(*) AS attempts,
                bool_or(state IN ('queued','running')) AS in_progress,
                bool_or(error_code='INSTITUTION_EXCLUDED') AS legacy_exclusion
            FROM verification_jobs GROUP BY tender_id
        )
        SELECT t.id AS key,t.official_id,t.source_key,t.title,t.deadline,t.deadline_date,
            t.procurement_status AS raw_procurement_status,
            coalesce(official_terminal.status,t.procurement_status) AS procurement_status,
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
            (SELECT g.value FROM effective_gte_closings g WHERE g.tender_id=t.id) AS gte_listed_end,
            coalesce(t.verification_at BETWEEN now()-interval '7 days' AND now(),false) AS status_fresh,
            CASE WHEN EXISTS (SELECT FROM pending_tender_legal_review p WHERE p.tender_id=t.id AND p.kind='amendment')
                    THEN 'unresolved' WHEN e.amendment_ok IS NOT NULL THEN 'checked' ELSE 'unknown' END AS amendments,
            ARRAY(SELECT p.url FROM pending_tender_legal_review p WHERE p.tender_id=t.id AND p.url LIKE 'https://%'
                ORDER BY p.observed_at DESC,p.url) AS pending_official_links,
            (t.auto_verification_conflict OR EXISTS (
                SELECT FROM applicable_submission_windows w WHERE w.tender_id=t.id AND w.closes_at<>t.deadline
             )) AS contradictory_evidence,
            (coalesce(e.buyer_clarification,false) OR EXISTS (
                SELECT FROM unresolved_verification_legal_stages l WHERE l.tender_id=t.id
            )) AS unresolved_legal_stage,
            a.id IS NOT NULL AS verified_active,
            latest.state AS latest_job_state,latest.error_code AS latest_error
        FROM tenders t LEFT JOIN evidence e ON e.tender_id=t.id LEFT JOIN history h ON h.tender_id=t.id
        {EFFECTIVE_STATUS_JOIN}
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
        gte_conflict = gte_deadline_conflicts(reported_end, row["deadline"], row["deadline_date"])
        if gte_conflict or row["contradictory_evidence"]:
            row["original_closing_under_review"] = row["deadline"] or row["deadline_date"]
            if gte_conflict:
                row["gte_reported_closing"] = reported_end
            row["deadline"] = row["deadline_date"] = None
            row.update(deadline_future=None, exact_future_deadline=False, deadline_precision="conflicting",
                       contradictory_evidence=True)
            if gte_conflict:
                row["amendments"] = "unresolved"
        eligible = row["review_state"] != "excluded" and not (previous_institution_policy and row["legacy_exclusion"])
        row["discovered"] = eligible
        row["missing_active_requirements"] = [name for name, met in (
            ("equipment", row["equipment"]), ("target_delivery", row["geography"] == "target"),
            ("future_exact_deadline", row["exact_future_deadline"]),
            ("official_open_status", row["procurement_status"] == "open"), ("fresh_status", row["status_fresh"]),
            ("consistent_evidence", not row["contradictory_evidence"]),
        ) if not met]
        if row["equipment"] and row["review_state"] != "confirmed":
            row["missing_active_requirements"].append("equipment_review")
        if row["equipment"] and row["geography"] == "target" and not row["equipment_destination_match"]:
            row["missing_active_requirements"].append("equipment_destination_match")
        if row["pending_official_links"] or row["amendments"] == "unresolved" or row["unresolved_legal_stage"]:
            row["missing_active_requirements"].append("pending_legal_review")
        row["needs_human_assistance"] = (row["latest_error"] in HUMAN or row["amendments"] == "unresolved"
                                         or row["unresolved_legal_stage"])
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
        elif row["procurement_status"] in TERMINAL_STATUSES or row["deadline_future"] is False:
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
