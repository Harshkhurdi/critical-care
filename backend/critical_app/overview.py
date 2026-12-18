from collections import Counter
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import re
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, computed_field
from sqlalchemy import Connection, text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES
from critical_app.gte_deadlines import gte_deadline_conflicts
from critical_app.regional_quantities import regional_quantities_by_tender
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
    target_region_confirmed: int = 0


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
    review_state: str
    evaluated_at: datetime
    official_status: str
    official_status_observed_at: datetime | None
    effective_procurement_status: str
    status_freshness: str
    legal_holds: list[str]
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
    recorded_region: str | None
    verified_equipment_regions: dict[str, list[str]]
    regional_quantities: list[dict]
    closing_3: bool
    closing_24h: bool = False
    closing_7: bool
    closing_14: bool
    material_review: bool = False
    review_under: UUID | None = None

    @computed_field
    @property
    def snapshot_token(self) -> str:
        # Protect filtered exports from silently changing after the register was rendered.
        fields = self.model_dump(mode="json", exclude={"snapshot_token"})
        return sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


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
    evaluated_at: datetime
    counts: Counts
    categories: list[Bucket]
    regions: list[Bucket]
    sources: list[Source]
    tenders: list[Tender]
    coverage: Coverage
    buckets: dict[str, int]
    disposition_counts: dict[str, int]
    procurement_status_counts: dict[str, int]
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
    "submission_closed",
    "under_evaluation",
    "awarded",
    "retendered",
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


def describe_tender(row, evaluated_at):
    if evaluated_at.utcoffset() is None:
        raise ValueError("Tender evaluation requires a timezone-aware timestamp")
    now = evaluated_at
    data = dict(row)
    today = now.astimezone(IST).date()
    listed, ongoing_listing = reported_deadline(
        data.pop("listing_evidence"), now, data.pop("last_gem_sighting"),
    )
    excluded = data["review_state"] == "excluded"
    official_status = data.pop("procurement_status")
    checked = data["checked"]
    fresh = bool(checked and now - timedelta(days=7) <= checked <= now)
    # Only accept a terminal notice already adjudicated by the verification pipeline.
    # A later official recheck supersedes an older notice.
    terminal = data.pop("terminal_status", None)
    procurement = official_status
    if terminal and official_status not in {"cancelled", "withdrawn"}:
        procurement = terminal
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
    unresolved_legal_stage = bool(data.pop("unresolved_legal_stage", False))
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
    region_labels = data.pop("region_labels", {})
    data["recorded_region"] = data["region"]
    links = {
        key: sorted(set(regions).intersection(data["region_keys"]))
        for key, regions in data["verified_equipment_regions"].items()
        if confirmed and key in data["confirmed_category_keys"]
    }
    data["verified_equipment_regions"] = {key: regions for key, regions in links.items() if regions}
    linked_regions = {region for regions in links.values() for region in regions}
    data["region_keys"] = [key for key in data["region_keys"] if key in linked_regions]
    data["region"] = ", ".join(region_labels.get(key, key) for key in data["region_keys"]) or None
    target_region_confirmed = bool(linked_regions)
    geography = "verified" if target_region_confirmed else "outside_target" if outside else "unverified"
    data.setdefault("regional_quantities", [])
    unresolved_amendment = data.pop("unresolved_amendment")
    gte_conflict = gte_deadline_conflicts(data.get("gte_reported_closing"), data["deadline"], data["deadline_date"])
    window_close = data.get("submission_closes_at")
    window_conflict = bool(window_close and (
        (data["deadline"] and data["deadline"] != window_close)
        or (data["deadline_date"] and data["deadline_date"] != window_close.astimezone(IST).date())
    ))
    data["material_review"] = (unresolved_amendment or gte_conflict or window_conflict) and not excluded
    listing_change_pending = data.pop("listing_change_pending")
    non_qualifying_boq = (
        bool(data.pop("non_qualifying_boq", False))
        and not confirmed
        and not unresolved_amendment
        and not listing_change_pending
    )
    stored_conflict = data.pop("date_conflict")
    checked_exact = data.pop("deadline_verified")
    if gte_conflict or stored_conflict or window_conflict:
        data["original_closing_under_review"] = data["deadline"] or data["deadline_date"]
        data["deadline"] = data["deadline_date"] = listed = None
        deadline = "conflicting"
    elif checked_exact and data["deadline"]:
        deadline = "exact"
        data["deadline_date"] = data["deadline"].astimezone(IST).date()
    elif window_close:
        deadline = "published_window"
    elif data["deadline_date"]:
        deadline = "date_only"
    else:
        deadline = "unknown"
    if deadline != "exact":
        data["deadline"] = None
    elapsed = (
        (deadline == "exact" and data["deadline"] <= now)
        or (deadline == "date_only" and data["deadline_date"] < today)
        or (deadline == "published_window" and data["submission_closes_at"] <= now)
    )
    # Keep date-only notices available throughout the stated day in India.
    expired = procurement == "open" and elapsed and not (
        upcoming or listing_change_pending or unresolved_amendment or auction
    )
    past_deadline_unverified = (
        procurement == "unknown"
        and not expired
        and not upcoming
        and elapsed
        and not ongoing_listing
        and not listing_change_pending
    )
    buyer_clarification = (
        has_buyer_clarification_evidence
        or latest_job_code in {"BUYER_CLARIFICATION", "BUYER_CLARIFICATION_REQUIRED"}
        or (has_superseding_buyer_terms and unresolved_amendment and not elapsed)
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
    holds = []
    if buyer_clarification:
        holds.append("buyer_clarification")
    if deadline == "conflicting":
        holds.append("deadline_conflict")
    if unresolved_amendment:
        holds.append("material_amendment_review" if has_published_material_amendment else "amendment_review")
    if listing_change_pending:
        holds.append("listing_change_pending")
    if unresolved_legal_stage and not unresolved_amendment:
        holds.append("legal_evidence_review")
    strict_human_review = bool(holds) or (not has_active_job and latest_job_code in HUMAN_REVIEW_CODES)
    eligible = (
        procurement == "open" and fresh and target_region_confirmed and deadline == "exact"
        and not auction and not elapsed and not holds and data["review_state"] == "confirmed"
    )
    active = active and eligible and not upcoming and (not opens_at or checked >= opens_at)
    verified_upcoming = verified_upcoming and eligible and upcoming
    likely_active = (
        not auction
        and not elapsed
        and not (confirmed and data["recorded_region"] and not target_region_confirmed)
        and not outside
        and not non_qualifying_boq
        and not buyer_clarification
        and not strict_human_review
        and not portal_blocked
        and deadline != "conflicting"
        and (
            ongoing_listing
            or (procurement == "open" and fresh and data["deadline_date"] and data["deadline_date"] >= today)
        )
    )

    terminal_status = {
        "cancelled": "cancelled", "withdrawn": "withdrawn", "closed": "submission_closed",
        "under_evaluation": "under_evaluation", "awarded": "awarded", "retendered": "retendered",
    }.get(procurement)
    if terminal_status:
        effective = terminal_status
    elif auction:
        effective = "reverse_auction"
    elif expired:
        effective = "expired"
    elif active:
        effective = "verified_active"
    elif upcoming and not holds:
        effective = "verified_upcoming" if verified_upcoming else "published_upcoming"
    elif likely_active and not excluded:
        effective = "likely_active"
    elif past_deadline_unverified or (procurement == "unknown" and deadline == "unknown" and not holds):
        effective = "unknown"
    else:
        effective = "awaiting_verification"
    data["procurement_stage"] = effective.replace("_", " ").capitalize()
    if effective == "reverse_auction":
        data["procurement_stage"] = (
            f"Reverse auction · {auction_stage}" if auction_stage else
            "Reverse auction schedule published" if auction_schedule else "Reverse auction announced"
        )
    elif global_listing and effective == "awaiting_verification":
        data["procurement_stage"] = "GTE ongoing listing · independent legal review pending"

    # Keep the legacy verification filter separate from the procurement decision.
    if data["review_state"] in {"excluded", "review"}:
        data["status"] = data["review_state"]
    elif effective in {"submission_closed", "expired"}:
        data["status"] = "closed"
    elif effective in {"cancelled", "withdrawn"}:
        data["status"] = effective
    else:
        data["status"] = "active" if active else "unverified"
    for key, horizon in (("closing_24h", 1), ("closing_3", 3), ("closing_7", 7), ("closing_14", 14)):
        data[key] = active and data["deadline"] <= now + timedelta(days=horizon)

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
                "The reviewed official purchase schedule lists no qualifying critical-care equipment."
                if non_qualifying_boq
                else "Purchased equipment still needs document evidence."
            )
        if confirmed and data["recorded_region"] and not target_region_confirmed:
            reasons.append("The confirmed equipment still needs a matching target delivery destination.")
        elif geography == "unverified":
            reasons.append("Delivery destination still needs confirmation.")
        elif outside:
            reasons.append("The documented delivery destinations are outside the six target regions.")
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
        if upcoming and not terminal_status:
            reasons.append("The official submission window opens on a future date.")

        # A tender has one primary disposition. Supporting badges can overlap.
        if terminal_status or effective in {
            "expired", "verified_active", "verified_upcoming", "published_upcoming", "reverse_auction"
        }:
            primary_disposition = "cancelled" if effective == "withdrawn" else effective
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
        elif effective == "likely_active":
            primary_disposition = effective
            if data["status"] == "review" and confirmed and not any("review" in r.lower() for r in reasons):
                reasons.append("Equipment classification still awaits review confirmation.")
            if not reasons:
                reasons.append("Official verification requirements remain incomplete.")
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
        if active or verified_upcoming:
            workflow_dim = "verified"
        elif terminal_status or primary_disposition in {"expired", "reverse_auction", "outside_target", "non_qualifying"}:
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
        elif unresolved_legal_stage:
            legal_dim = "evidence_review"
        elif terminal_status:
            legal_dim = "cleared"
        elif procurement == "open" and deadline == "exact" and not (global_listing and not active):
            if expired or fresh:
                legal_dim = "cleared"
            else:
                legal_dim = "stale"
        else:
            legal_dim = "unverified"

        dimensions = TenderDimensions(
            equipment=equip_dim,
            geography=geo_dim,
            lifecycle=effective,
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
        evaluated_at=now,
        official_status=official_status,
        official_status_observed_at=checked,
        status_freshness=("unknown" if not checked else "future" if checked > now else "fresh" if fresh else "stale"),
        effective_procurement_status=effective,
        legal_holds=holds,
        primary_disposition=primary_disposition,
        dimensions=dimensions,
        secondary_badges=secondary_badges,
        buckets=buckets,
        reported_deadline_date=listed,
        confirmed_relevant=confirmed,
        confirmed_equipment=confirmed,
        target_region_confirmed=target_region_confirmed,
        verification_reasons=reasons,
        equipment_verification=dimensions.equipment,
        geography_verification=geography,
        deadline_verification=deadline,
    )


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
            (SELECT e.value FROM verification_evidence e WHERE e.tender_id=t.id AND e.field='gte_listed_end'
                ORDER BY e.observed_at DESC,e.id DESC LIMIT 1) AS gte_reported_closing,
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
            latest_job.error_code AS latest_job_code,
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
            SELECT j.state, j.error_code FROM verification_jobs j
            WHERE j.tender_id=t.id AND j.action<>'reprocess_saved' ORDER BY j.id DESC LIMIT 1
        ) latest_job ON true
        WHERE :all_rows OR t.id=ANY(CAST(:ids AS uuid[]))
        ORDER BY t.deadline ASC NULLS LAST, t.title, t.id
    """), {"auto_sources": list(AUTOMATIC_SOURCES), "evaluated_at": evaluated_at,
           "all_rows": ids is None, "ids": ids or []}).mappings().all()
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
    coverage = conn.execute(text("""
        WITH latest AS (
            SELECT DISTINCT ON (source_key) source_key, scan_id
            FROM scan_pages JOIN scans ON scans.id=scan_pages.scan_id
            ORDER BY source_key, started_at DESC, scan_id DESC
        )
        SELECT (SELECT count(DISTINCT source_key) FROM source_observations) AS observed_sources,
            (SELECT count(DISTINCT p.source_key) FROM scan_pages p JOIN latest l USING (source_key, scan_id)
             WHERE p.status='failed') AS source_failures,
            (SELECT count(*) FROM scan_assistance WHERE status IN ('open','deferred')) AS captcha_required,
            (SELECT max(finished_at) FROM scans WHERE status='completed') AS last_successful_scan,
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
