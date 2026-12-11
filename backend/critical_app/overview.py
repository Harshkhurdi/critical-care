from collections import Counter
from datetime import date, datetime, timedelta
import re
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Connection, text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES
from critical_app.gte_deadlines import gte_deadline_conflicts
from critical_app.verification_recovery import NON_QUALIFYING_BOQ_SQL


class Counts(BaseModel):
    active: int
    closing_24h: int
    closing_3: int
    closing_7: int
    closing_14: int
    review: int


class Bucket(BaseModel):
    key: str
    label: str
    active: int
    candidates: int = 0
    confirmed: int = 0


class Source(BaseModel):
    key: str
    name: str
    region: str | None
    url: str
    status: str
    detail: str


class TenderDimensions(BaseModel):
    equipment: str
    geography: str
    lifecycle: str
    workflow: str
    legal: str


class Tender(BaseModel):
    key: UUID
    id: str
    title: str
    source: str
    published: datetime | None
    deadline: datetime | None
    submission_opens_at: datetime | None = None
    submission_closes_at: datetime | None = None
    submission_window_checked_at: datetime | None = None
    submission_window_url: str | None = None
    procurement_stage: str | None = None
    gte_reported_closing: str | None = None
    original_closing_under_review: datetime | date | None = None
    url: str
    region: str | None
    category: str | None
    status: str
    primary_disposition: str
    dimensions: TenderDimensions
    secondary_badges: list[str]
    listing_reference_only: bool
    synthesized_title: bool
    deadline_date: date | None
    buyer: str | None
    institution: str | None
    checked: datetime | None
    buckets: list[str]
    equipment_verification: str
    geography_verification: str
    deadline_verification: str
    verification_reasons: list[str]
    reported_deadline_date: date | None
    quantity: int | None
    recently_discovered: bool
    recently_extended: bool
    confirmed_relevant: bool
    confirmed_equipment: bool
    target_region_confirmed: bool
    candidate_category_keys: list[str]
    confirmed_category_keys: list[str]
    region_keys: list[str]
    verified_equipment_regions: dict[str, list[str]]
    closing_3: bool
    closing_24h: bool = False
    closing_7: bool
    closing_14: bool
    material_review: bool = False
    review_under: UUID | None = None


class Coverage(BaseModel):
    observed_sources: int
    source_failures: int
    captcha_required: int
    newly_discovered: int
    recently_extended: int
    material_review: int = 0
    last_successful_scan: datetime | None = None
    last_official_verification: datetime | None = None
    scan_schedule: str = "off"


class Overview(BaseModel):
    counts: Counts
    categories: list[Bucket]
    regions: list[Bucket]
    sources: list[Source]
    tenders: list[Tender]
    coverage: Coverage
    buckets: dict[str, int]
    disposition_counts: dict[str, int]
    confirmed_relevant: int
    confirmed_equipment: int
    target_region_confirmed: int


IST = ZoneInfo("Asia/Kolkata")
PRIMARY_DISPOSITIONS = (
    "verified_active",
    "verified_upcoming",
    "published_upcoming",
    "likely_active",
    "cancelled",
    "expired",
    "reverse_auction",
    "outside_target",
    "non_qualifying",
    "human_review",
    "buyer_clarification",
    "external_blocked",
    "historical_unverified",
    "awaiting_verification",
)
REGISTER_BUCKETS = (
    "discovered",
    *PRIMARY_DISPOSITIONS,
    "excluded",
    "deadline_unknown",
    "recently_discovered",
)
HUMAN_REVIEW_CODES = frozenset({
    "MATERIAL_AMENDMENT_REVIEW",
    "AMENDMENT_REVIEW",
    "FIELD_CONFLICT",
    "IDENTITY_MISMATCH",
    "IDENTITY_UNCONFIRMED",
    "DUPLICATE_REFERENCE",
    "TERMINAL_STATUS_UNRESOLVED",
    "EXTRACTION_FAILED",
})
EXTERNAL_BLOCK_CODES = frozenset({
    "CAPTCHA_REQUIRED",
    "AUTH_REQUIRED",
    "ACCESS_DENIED",
    "ROBOTS_DISALLOWED",
    "ROBOTS_UNVERIFIED",
    "REDIRECT_DISALLOWED",
    "INSTITUTION_EXCLUDED",
    "EXCLUDED",
    "UNSUPPORTED_ROUTE",
})
DISABLED_OR_MANUAL_SOURCE_STATUSES = frozenset({
    "manual_only",
    "permission_required",
    "temporarily_unavailable",
    "user_disabled",
})
RA_URL_PATTERN = re.compile(
    r"^https://bidplus\.gem\.gov\.in/(?:showradocumentPdf|showdirectradocumentPdf)/"
)


def reported_deadline(observations, now, last_gem_sighting):
    recent_future = False
    gem_found = False
    first = None
    for entry in observations:
        for key in ("listed_extension_date", "listed_end_date", "listed_closing"):
            value = entry["payload"].get(key)
            if not isinstance(value, str):
                continue
            try:
                listed = date.fromisoformat(value[:10])
            except ValueError:
                continue
            if first is None:
                first = listed
            if entry["source"] == "gem" and entry["listing_url"] == "https://bidplus.gem.gov.in/all-bids" and not gem_found:
                gem_found = True
                observed = datetime.fromisoformat(entry["observed_at"])
                latest = max(observed, last_gem_sighting) if last_gem_sighting else observed
                recent_future = listed >= now.astimezone(IST).date() and latest >= now - timedelta(days=3)
            break
    return first, recent_future


def describe_tender(row, now):
    data = dict(row)
    today = now.astimezone(IST).date()
    listed, ongoing_listing = reported_deadline(
        data.pop("listing_evidence"), now, data.pop("last_gem_sighting"),
    )
    excluded = data.pop("review_state") == "excluded"
    procurement = data.pop("procurement_status")
    source_key = data.pop("source_key", None)
    source_status = data.pop("source_status", None)
    auction_stage = data.pop("auction_stage", None)
    auction_schedule = data.pop("auction_schedule", False)
    global_listing = data.pop("global_listing", False)
    has_superseding_buyer_terms = bool(data.pop("has_superseding_buyer_terms", False))
    has_buyer_clarification_evidence = bool(data.pop("has_buyer_clarification_evidence", False))
    has_published_material_amendment = bool(data.pop("has_published_material_amendment", False))
    has_official_document = bool(data.pop("has_official_document", False))
    has_active_job = bool(data.pop("has_active_job", False))
    latest_job_state = data.pop("latest_job_state", None)
    latest_job_code = data.pop("latest_job_code", None)
    host_blocked = bool(data.pop("host_blocked", False))
    has_automatic_source = bool(data.pop("has_automatic_source", True))
    auction = (
        (data["id"].upper().startswith("GEM/") and "/R/" in data["id"].upper())
        or bool(data.get("url") and RA_URL_PATTERN.match(data["url"]))
    )
    active = data.pop("is_active")
    verified_upcoming = data.pop("is_verified_upcoming", False)
    opens_at = data.get("submission_opens_at")
    upcoming = opens_at is not None and opens_at > now
    confirmed = bool(data["confirmed_category_keys"]) and not excluded
    outside = data.pop("outside_target")
    geography = "verified" if data["region_keys"] else "outside_target" if outside else "unverified"
    target_region_confirmed = confirmed and geography == "verified"
    unresolved_amendment = data.pop("unresolved_amendment")
    gte_conflict = gte_deadline_conflicts(data.get("gte_reported_closing"), data["deadline"], data["deadline_date"])
    data["material_review"] = (unresolved_amendment or gte_conflict) and not excluded
    listing_change_pending = data.pop("listing_change_pending")
    non_qualifying_boq = (
        bool(data.pop("non_qualifying_boq", False))
        and not confirmed
        and not unresolved_amendment
        and not listing_change_pending
    )
    stored_conflict = data.pop("date_conflict")
    checked_exact = data.pop("deadline_verified")
    if gte_conflict:
        data["original_closing_under_review"] = data["deadline"] or data["deadline_date"]
        data["deadline"] = data["deadline_date"] = listed = None
        if data["status"] == "closed" and procurement == "open":
            data["status"] = "unverified"
        deadline = "conflicting"
    elif stored_conflict:
        deadline = "conflicting"
    elif checked_exact:
        deadline = "exact"
    elif upcoming and data.get("submission_closes_at"):
        deadline = "published_window"
    elif data["deadline_date"]:
        deadline = "date_only"
    else:
        deadline = "unknown"
    expired = procurement == "closed" or (not upcoming and
        procurement == "open" and not listing_change_pending and (
            (deadline == "exact" and data["deadline"] <= now) or
            (deadline == "date_only" and data["deadline_date"] < today)
        )
    )
    if procurement in {"cancelled", "withdrawn"}:
        data["procurement_stage"] = procurement.capitalize()
    elif auction:
        data["procurement_stage"] = (
            f"Reverse auction · {auction_stage}" if auction_stage else
            "Reverse auction schedule published" if auction_schedule else "Reverse auction announced"
        )
    elif upcoming:
        data["procurement_stage"] = "Submission window published"
    elif global_listing and not active:
        data["procurement_stage"] = "GTE ongoing listing · independent legal review pending"
    elif expired:
        data["procurement_stage"] = "Submission closed"
    elif procurement == "open":
        data["procurement_stage"] = "Submission open"

    not_past_deadline = (
        (deadline == "exact" and data["deadline"] is not None and data["deadline"] > now)
        or (data["deadline_date"] is not None and data["deadline_date"] >= today)
        or data["deadline_date"] is None
    )
    past_deadline_unverified = (
        procurement == "unknown"
        and not expired
        and not upcoming
        and data["deadline_date"] is not None
        and data["deadline_date"] < today
        and not ongoing_listing
        and not listing_change_pending
    )
    buyer_clarification = (
        has_buyer_clarification_evidence
        or latest_job_code == "BUYER_CLARIFICATION"
        or (has_superseding_buyer_terms and unresolved_amendment and not_past_deadline)
    )
    source_disabled = not data.pop("automatic_record", source_key != "aiims-jammu")
    portal_blocked = (
        source_disabled
        or (
            not has_active_job
            and (
                host_blocked
                or latest_job_state == "blocked"
                or latest_job_code in EXTERNAL_BLOCK_CODES
                or (source_status in DISABLED_OR_MANUAL_SOURCE_STATUSES and not has_automatic_source)
            )
        )
    )
    strict_human_review = (
        deadline == "conflicting"
        or (
            unresolved_amendment
            and (
                procurement != "open"
                or has_published_material_amendment
                or latest_job_code in HUMAN_REVIEW_CODES
            )
        )
        or (not has_active_job and latest_job_code in HUMAN_REVIEW_CODES)
    )
    likely_active = (
        not auction
        and not outside
        and not non_qualifying_boq
        and not buyer_clarification
        and not strict_human_review
        and not portal_blocked
        and deadline != "conflicting"
        and (
            ongoing_listing
            or (procurement == "open" and data["deadline_date"] and data["deadline_date"] >= today)
        )
    )

    reasons = []
    secondary_badges = []
    if excluded:
        primary_disposition = "excluded"
        buckets = ["excluded"]
        dimensions = TenderDimensions(
            equipment="excluded",
            geography="excluded",
            lifecycle="excluded",
            workflow="excluded",
            legal="excluded",
        )
    else:
        if not confirmed:
            reasons.append(
                "Complete official BOQ and bid original established no qualifying critical-care equipment."
                if non_qualifying_boq
                else "Purchased equipment still needs document evidence."
            )
        if geography == "unverified":
            reasons.append("Delivery destination still needs confirmation.")
        elif outside:
            reasons.append("The documented delivery destinations are outside the six target regions.")
        elif confirmed and not data["verified_equipment_regions"]:
            reasons.append("The confirmed equipment still needs a matching target delivery destination.")
        if deadline == "unknown":
            reasons.append("Official submission deadline is unknown.")
        elif deadline == "date_only":
            reasons.append("The official deadline has a date without a published time.")
        elif deadline == "published_window":
            reasons.append("The official submission dates are published. The original and current amendments need verification.")
        elif deadline == "conflicting":
            reasons.append("Official deadline or procurement status evidence conflicts.")
        if listing_change_pending:
            reasons.append("Official listing details changed after the last status check.")
        if unresolved_amendment:
            reasons.append("A known linked amendment still needs verification.")
        if buyer_clarification:
            reasons.append("Published superseding terms or official notice conflicts await buyer clarification.")
        if source_disabled:
            reasons.append("This historical capture needs a matching official listing observation before automatic verification.")
        elif portal_blocked and not (procurement in {"cancelled", "withdrawn"} or expired or active or outside or non_qualifying_boq or auction):
            reasons.append("Official portal access is currently blocked or requires manual verification.")
        if procurement == "unknown" and not (auction and auction_stage):
            reasons.append("Current procurement status has not been verified.")
            if data["deadline_date"] and data["deadline_date"] < today:
                reasons.append("The recorded deadline has passed and official closure is unconfirmed.")
        elif procurement == "open" and not active and (
            not data["checked"] or data["checked"] < now - timedelta(days=7)
        ):
            reasons.append("The official status check needs refreshing.")
        if upcoming:
            reasons.append("The official submission window opens on a future date.")

        # A tender has one primary disposition. Supporting badges can overlap.
        if procurement in {"cancelled", "withdrawn"}:
            primary_disposition = "cancelled"
        elif expired:
            primary_disposition = "expired"
        elif active:
            primary_disposition = "verified_active"
        elif upcoming:
            primary_disposition = "verified_upcoming" if verified_upcoming else "published_upcoming"
        elif auction:
            primary_disposition = "reverse_auction"
        elif outside:
            primary_disposition = "outside_target"
        elif non_qualifying_boq:
            primary_disposition = "non_qualifying"
        elif buyer_clarification:
            primary_disposition = "buyer_clarification"
        elif strict_human_review:
            primary_disposition = "human_review"
        elif portal_blocked:
            primary_disposition = "external_blocked"
        elif likely_active:
            primary_disposition = "likely_active"
            if data["status"] == "review" and confirmed and not any("review" in r.lower() for r in reasons):
                reasons.append("Equipment classification still awaits review confirmation.")
            if not reasons:
                reasons.append("Official verification requirements remain incomplete.")
        elif unresolved_amendment:
            primary_disposition = "human_review"
        elif past_deadline_unverified:
            primary_disposition = "historical_unverified"
        else:
            primary_disposition = "awaiting_verification"

        buckets = ["discovered", primary_disposition]
        if deadline == "unknown":
            buckets.append("deadline_unknown")
        if data["recently_discovered"]:
            buckets.append("recently_discovered")

        # 5 independent verification dimensions.
        equip_dim = (
            "confirmed" if confirmed
            else "non_qualifying" if non_qualifying_boq
            else "ambiguous" if has_official_document
            else "unverified"
        )
        geo_dim = (
            "target_verified" if geography == "verified"
            else "outside_target" if geography == "outside_target"
            else "unverified"
        )
        if procurement in {"cancelled", "withdrawn"}:
            lifecycle_dim = "cancelled"
        elif expired:
            lifecycle_dim = "expired"
        elif auction:
            lifecycle_dim = "reverse_auction"
        elif upcoming:
            lifecycle_dim = "upcoming"
        elif procurement == "open":
            lifecycle_dim = "open"
        elif past_deadline_unverified:
            lifecycle_dim = "past_deadline_unverified"
        else:
            lifecycle_dim = "unknown"

        if active or verified_upcoming:
            workflow_dim = "verified"
        elif primary_disposition in {"cancelled", "expired", "reverse_auction", "outside_target", "non_qualifying"}:
            workflow_dim = "resolved_out_of_scope"
        elif has_active_job:
            workflow_dim = "in_progress"
        elif buyer_clarification:
            workflow_dim = "buyer_clarification"
        elif primary_disposition == "human_review":
            workflow_dim = "human_review"
        elif primary_disposition == "historical_unverified":
            workflow_dim = "historical_review"
        elif portal_blocked:
            workflow_dim = "external_blocked"
        else:
            workflow_dim = "pending_verification"

        if buyer_clarification:
            legal_dim = "buyer_clarification"
        elif deadline == "conflicting":
            legal_dim = "conflict"
        elif unresolved_amendment:
            legal_dim = "amendment_review"
        elif listing_change_pending:
            legal_dim = "listing_change_pending"
        elif procurement in {"cancelled", "withdrawn", "closed"}:
            legal_dim = "cleared"
        elif procurement == "open" and deadline == "exact" and not (global_listing and not active):
            if expired or (data["checked"] and data["checked"] >= now - timedelta(days=7)):
                legal_dim = "cleared"
            else:
                legal_dim = "stale"
        else:
            legal_dim = "unverified"

        dimensions = TenderDimensions(
            equipment=equip_dim,
            geography=geo_dim,
            lifecycle=lifecycle_dim,
            workflow=workflow_dim,
            legal=legal_dim,
        )

        # Orthogonal secondary badges (never duplicating primary_disposition).
        if deadline == "unknown":
            secondary_badges.append("deadline_unknown")
        if data["recently_discovered"]:
            secondary_badges.append("recently_discovered")
        if data["recently_extended"]:
            secondary_badges.append("recently_extended")
        if data["material_review"]:
            secondary_badges.append("material_review")
        if listing_change_pending:
            secondary_badges.append("listing_change_pending")
        if deadline == "conflicting":
            secondary_badges.append("deadline_conflict")
        if global_listing and not active:
            secondary_badges.append("gte_listing")
        if source_disabled:
            secondary_badges.append("source_disabled")
        elif portal_blocked:
            secondary_badges.append("portal_blocked")
        if past_deadline_unverified:
            secondary_badges.append("past_deadline_unverified")
        if has_active_job:
            secondary_badges.append("verification_in_progress")
        if data.get("closing_24h"):
            secondary_badges.append("closing_24h")
        elif data.get("closing_3"):
            secondary_badges.append("closing_3")

    return Tender(
        **data,
        primary_disposition=primary_disposition,
        dimensions=dimensions,
        secondary_badges=secondary_badges,
        buckets=buckets,
        reported_deadline_date=listed,
        confirmed_relevant=confirmed,
        confirmed_equipment=confirmed,
        target_region_confirmed=target_region_confirmed,
        verification_reasons=reasons,
        equipment_verification=("excluded" if excluded else "confirmed" if confirmed else "ambiguous"),
        geography_verification=geography,
        deadline_verification=deadline,
    )


def read_tender_register(conn: Connection) -> list[Tender]:
    now = conn.scalar(text("SELECT now()"))
    rows = conn.execute(text(f"""
        WITH deadline_history AS (
            SELECT tender_id,deadline_date,deadline_time,checked_at,
                lag(deadline_date) OVER history AS previous_date,
                lag(deadline_time) OVER history AS previous_time
            FROM tender_verifications WHERE deadline_date IS NOT NULL
            WINDOW history AS (PARTITION BY tender_id ORDER BY id)
        ), extensions AS (
            SELECT tender_id FROM deadline_history
            WHERE checked_at >= now() - interval '7 days'
              AND (deadline_date > previous_date OR (deadline_date=previous_date AND deadline_time>previous_time))
            UNION
            SELECT tender_id FROM verification_evidence
            WHERE field='deadline_extended' AND observed_at >= now() - interval '7 days'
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
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='ra_evaluation_stage'
                AND e.observed_at>=now()-interval '7 days' ORDER BY e.id DESC LIMIT 1) AS auction_stage,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='ra_scheduled_start') AS auction_schedule,
            EXISTS(SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='gte_listing_status'
                AND e.observed_at>=now()-interval '7 days') AS global_listing,
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='gte_listed_end'
                ORDER BY e.observed_at DESC,e.id DESC LIMIT 1) AS gte_reported_closing,
            t.auto_verification_conflict AS date_conflict, a.id IS NOT NULL AS is_active,
            EXISTS (SELECT FROM pending_tender_legal_review c WHERE c.tender_id=t.id AND c.kind='listing_change')
                AS listing_change_pending,
            coalesce(a.deadline <= now() + interval '3 days',false) AS closing_3,
            coalesce(a.deadline <= now() + interval '24 hours',false) AS closing_24h,
            coalesce(a.deadline <= now() + interval '7 days',false) AS closing_7,
            coalesce(a.deadline <= now() + interval '14 days',false) AS closing_14,
            t.first_seen >= now() - interval '7 days' AS recently_discovered,
            (SELECT max(p.completed_at) FROM scan_pages p
             WHERE p.source_key='gem' AND p.status='completed'
                AND p.url='https://bidplus.gem.gov.in/all-bids'
                AND p.completed_at>=now()-interval '3 days' AND p.tender_ids @> ARRAY[t.id::text])
                AS last_gem_sighting,
            x.tender_id IS NOT NULL AS recently_extended,
            EXISTS(SELECT FROM pending_tender_legal_review a WHERE a.tender_id=t.id AND a.kind='amendment')
                AS unresolved_amendment,
            (NOT EXISTS(SELECT FROM current_tender_regions r WHERE r.tender_id=t.id) AND EXISTS (
                SELECT FROM current_delivery_evidence e WHERE e.tender_id=t.id AND e.outside AND NOT e.unresolved))
                AS outside_target,
            {NON_QUALIFYING_BOQ_SQL} AS non_qualifying_boq,
            ARRAY(SELECT tr.region_key FROM current_tender_regions tr WHERE tr.tender_id=t.id) AS region_keys,
            coalesce((SELECT jsonb_object_agg(category_key,region_keys) FROM (
                SELECT category_key,array_agg(region_key ORDER BY region_key) AS region_keys
                FROM verified_equipment_destinations d WHERE d.tender_id=t.id GROUP BY category_key
            ) matched), '{{}}'::jsonb) AS verified_equipment_regions,
            ARRAY(SELECT DISTINCT category_key FROM tender_items i WHERE i.tender_id=t.id
                  AND i.classification='confirmed' AND category_key IS NOT NULL) AS confirmed_category_keys,
            ARRAY(SELECT DISTINCT category_key FROM tender_items i WHERE i.tender_id=t.id
                  AND i.classification='review' AND t.review_state='review'
                  AND category_key IS NOT NULL) AS candidate_category_keys,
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
            CASE
                WHEN t.review_state = 'excluded' THEN 'excluded'
                WHEN t.review_state = 'review' THEN 'review'
                WHEN t.procurement_status IN ('closed','cancelled','withdrawn') THEN t.procurement_status
                WHEN t.procurement_status='open' AND t.deadline_verified AND t.deadline <= now() THEN 'closed'
                WHEN a.id IS NOT NULL THEN 'active'
                ELSE 'unverified'
            END AS status,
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
            latest_job.error_code AS latest_job_code,
            EXISTS(SELECT FROM scan_hosts h WHERE h.block_code IS NOT NULL
                   AND h.host = split_part(t.url, '/', 3)) AS host_blocked,
            (t.source_key = ANY(:auto_sources) OR EXISTS(
                SELECT FROM source_observations o WHERE o.tender_id=t.id AND o.source_key = ANY(:auto_sources)
            )) AS has_automatic_source
        FROM tenders t JOIN sources s ON s.key = t.source_key
        LEFT JOIN active_tenders a ON a.id = t.id
        LEFT JOIN current_submission_windows w ON w.tender_id=t.id
        LEFT JOIN upcoming_tenders u ON u.id=t.id
        LEFT JOIN extensions x ON x.tender_id=t.id
        LEFT JOIN LATERAL (
            SELECT j.state, j.error_code FROM verification_jobs j
            WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
        ) latest_job ON true
        ORDER BY t.deadline ASC NULLS LAST, t.title, t.id
    """), {"auto_sources": list(AUTOMATIC_SOURCES)}).mappings().all()
    return [describe_tender(row, now) for row in rows]


def read_overview(conn: Connection) -> Overview:
    counts = conn.execute(text("""
        SELECT count(*) AS active,
            count(*) FILTER (WHERE deadline <= now() + interval '24 hours') AS closing_24h,
            count(*) FILTER (WHERE deadline <= now() + interval '3 days') AS closing_3,
            count(*) FILTER (WHERE deadline <= now() + interval '7 days') AS closing_7,
            count(*) FILTER (WHERE deadline <= now() + interval '14 days') AS closing_14,
            (SELECT count(*) FROM tenders t WHERE review_state = 'review') AS review
        FROM active_tenders
    """)).mappings().one()
    categories = conn.execute(text("""
        SELECT c.key, c.label, count(DISTINCT a.id) AS active,
            count(DISTINCT t.id) FILTER (WHERE i.classification='confirmed') AS confirmed,
            count(DISTINCT t.id) FILTER (WHERE i.classification='review' AND t.review_state='review') AS candidates
        FROM categories c
        LEFT JOIN tender_items i ON i.category_key = c.key
        LEFT JOIN tenders t ON t.id=i.tender_id AND t.review_state<>'excluded'
        LEFT JOIN active_tenders a ON a.id = t.id AND EXISTS (
            SELECT FROM verified_equipment_destinations d WHERE d.tender_id=a.id AND d.category_key=c.key)
        GROUP BY c.key ORDER BY c.sort_order
    """)).mappings().all()
    regions = conn.execute(text("""
        SELECT r.key, r.label, count(DISTINCT a.id) AS active
        FROM regions r
        LEFT JOIN verified_equipment_destinations tr ON tr.region_key = r.key
        LEFT JOIN active_tenders a ON a.id = tr.tender_id
        GROUP BY r.key ORDER BY r.sort_order
    """)).mappings().all()
    sources = conn.execute(text("""
        SELECT s.key, s.name, r.label AS region, s.url, s.status, s.detail
        FROM sources s LEFT JOIN regions r ON r.key = s.region ORDER BY s.name
    """)).mappings().all()
    tenders = read_tender_register(conn)
    bucket_counts = Counter(key for item in tenders for key in item.buckets)
    disposition_counter = Counter(
        item.primary_disposition for item in tenders if item.primary_disposition != "excluded"
    )
    disposition_counts = {key: disposition_counter[key] for key in PRIMARY_DISPOSITIONS}
    coverage = conn.execute(text("""
        WITH latest AS (
            SELECT DISTINCT ON (source_key) source_key, scan_id
            FROM scan_pages JOIN scans ON scans.id=scan_pages.scan_id
            ORDER BY source_key, started_at DESC, scan_id DESC
        ), deadline_history AS (
            SELECT tender_id,deadline_date,deadline_time,checked_at,
                lag(deadline_date) OVER history AS previous_date,
                lag(deadline_time) OVER history AS previous_time
            FROM tender_verifications WHERE deadline_date IS NOT NULL
            WINDOW history AS (PARTITION BY tender_id ORDER BY id)
        ), extensions AS (
            SELECT h.tender_id FROM deadline_history h
            WHERE h.checked_at >= now() - interval '7 days'
              AND (h.deadline_date>previous_date OR (h.deadline_date=previous_date AND deadline_time>previous_time))
            UNION
            SELECT tender_id FROM verification_evidence
            WHERE field='deadline_extended' AND observed_at >= now() - interval '7 days'
        )
        SELECT (SELECT count(DISTINCT source_key) FROM source_observations) AS observed_sources,
            (SELECT count(DISTINCT p.source_key) FROM scan_pages p JOIN latest l USING (source_key, scan_id)
             WHERE p.status='failed') AS source_failures,
            (SELECT count(*) FROM scan_assistance WHERE status IN ('open','deferred')) AS captcha_required,
            (SELECT count(*) FROM tenders t WHERE review_state <> 'excluded'
                AND first_seen >= now() - interval '7 days') AS newly_discovered,
            (SELECT count(*) FROM extensions x JOIN tenders t ON t.id=x.tender_id
                WHERE t.review_state<>'excluded')
                AS recently_extended,
            (SELECT max(finished_at) FROM scans WHERE status='completed') AS last_successful_scan,
            (SELECT max(verification_at) FROM active_tenders) AS last_official_verification,
            coalesce((SELECT frequency FROM local_scan_schedule WHERE id),'off') AS scan_schedule
    """)).mappings().one()
    review_count = sum((row.status == "review" or row.material_review) and not row.review_under for row in tenders)
    confirmed_equipment = sum(row.confirmed_equipment for row in tenders)
    target_region_confirmed = sum(row.target_region_confirmed for row in tenders)
    return Overview.model_validate(dict(
        counts={**counts, "review": review_count},
        categories=categories,
        regions=regions,
        sources=sources,
        tenders=tenders,
        coverage={**coverage, "material_review": sum(row.material_review for row in tenders)},
        buckets={key: bucket_counts[key] for key in REGISTER_BUCKETS},
        disposition_counts=disposition_counts,
        confirmed_relevant=confirmed_equipment,
        confirmed_equipment=confirmed_equipment,
        target_region_confirmed=target_region_confirmed,
    ))
