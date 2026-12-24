"""Evaluate saved tender evidence at the register snapshot time."""

from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo

from critical_app.gte_deadlines import gte_deadline_conflicts
from critical_app.overview_models import Tender, TenderDimensions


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
    "USER_DISABLED",
    "LEGAL_ACCESS_DENIED",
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
                stamp = datetime.fromisoformat(value)
                listed = stamp.astimezone(IST).date() if stamp.tzinfo else stamp.date()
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
    ocr_required = data.pop("ocr_required", False)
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
                or (latest_job_state == "blocked" and not latest_job_code)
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

    # Describe the decision made above. Missing evidence can overlap and
    # none of these diagnostics is an alternate path to active status.
    gaps = []
    if not active and not excluded:
        checks = {
            "missing_equipment": not confirmed,
            "missing_target_delivery": not target_region_confirmed,
            "missing_exact_deadline": deadline != "exact",
            "stale_status": checked and checked < now - timedelta(days=7),
            "missing_open_status": not terminal_status and (procurement != "open" or not checked),
            "future_status": checked and checked > now,
            "expired_or_closed": elapsed or terminal_status,
            "portal_blocked": portal_blocked,
            "legal_or_amendment_hold": holds or (strict_human_review and latest_job_code != "EXTRACTION_FAILED"),
            "review_pending": confirmed and data["review_state"] != "confirmed",
            "ocr_required": ocr_required,
            "extraction_failed": not has_active_job and latest_job_code == "EXTRACTION_FAILED",
            "submission_not_open": upcoming,
            "check_before_opening": not upcoming and opens_at and checked and checked < opens_at,
            "reverse_auction": auction,
        }
        gaps = [key for key, missing in checks.items() if missing]
        if not gaps:
            gaps.append("eligibility_unconfirmed")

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
        if "extraction_failed" in gaps:
            reasons.append("Official document extraction failed. Reprocess the protected original.")
        if "ocr_required" in gaps:
            reasons.append("An attached PDF requires local OCR.")
        if "review_pending" in gaps:
            reasons.append("Equipment classification still awaits review confirmation.")
        if "future_status" in gaps:
            reasons.append("The recorded status check is in the future.")
        if "check_before_opening" in gaps:
            reasons.append("The last status check predates the opening of submissions.")
        if unresolved_legal_stage:
            reasons.append("An official verification stage still requires legal review.")
        if not has_active_job and latest_job_code in HUMAN_REVIEW_CODES - {"EXTRACTION_FAILED"}:
            reasons.append(f"Last official check requires review ({latest_job_code.lower().replace('_', ' ')}).")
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
        active_gaps=gaps,
        equipment_verification=dimensions.equipment,
        geography_verification=geography,
        deadline_verification=deadline,
    )
