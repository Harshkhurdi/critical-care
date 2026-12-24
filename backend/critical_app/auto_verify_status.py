"""Verification job inputs and stage descriptions for the local API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class VerificationRequest(BaseModel):
    action: Literal["verify","verify_eligible","retry_incomplete","recheck_status","recheck_corrigenda",
                    "retry_failures","resume_incomplete","verify_closest","reprocess_saved","refresh_stale",
                    "reprocess_originals"]
    tender_id: UUID | None = None
    limit: int = Field(250, ge=1, le=250)

    @model_validator(mode="after")
    def require_record(self):
        if self.action == "verify" and not self.tender_id:
            raise ValueError("Select a tender to verify.")
        if self.action == "reprocess_originals" and self.tender_id is not None:
            raise ValueError("Reprocessing stale originals is a batch action.")
        return self


STAGE_CODE_DETAILS = {
    "REFRESH_INELIGIBLE": "The tender no longer qualifies for automatic status refresh.",
    "ACCESS_DENIED": "The official portal denied access.",
    "AMENDMENT_DATE_UNVERIFIED": "The amendment's publication date could not be verified.",
    "AMENDMENT_DEADLINE_UNVERIFIED": "The revised deadline or amendment chronology is unresolved.",
    "AMENDMENT_REVIEW": "Review the linked notice for legal or technical changes.",
    "RA_STAGE_UNVERIFIED": "The official auction schedule is saved. Verify current auction stage and supplier eligibility separately.",
    "MATERIAL_AMENDMENT_REVIEW": "Review the buyer's amended terms and the linked technical documents.",
    "LEGAL_ACCESS_DENIED": "The publisher returned a legal access restriction.",
    "AUTH_REQUIRED": "The official portal requires sign-in.",
    "CAPTCHA_REQUIRED": "The official portal requested human verification.",
    "DEADLINE_UNVERIFIED": "The deadline or its publication date could not be verified.",
    "DOCUMENT_ERROR": "The official document could not be read or parsed.",
    "DUPLICATE_REFERENCE": "Another tender already owns this exact issuer reference.",
    "LOW_DISK_SPACE": "The document check is on hold until local disk space is available.",
    "EFFECTIVE_TIME_UNCONFIRMED": "The ongoing listing did not corroborate the exact closing instant.",
    "EXCLUDED": "The tender or institution was excluded from automatic processing.",
    "EXTRACTION_FAILED": "The official document was retained and its fields require manual review.",
    "FIELD_CONFLICT": "Conflicting official fields require review.",
    "HTTP_ERROR": "The official portal returned an HTTP error.",
    "IDENTITY_MISMATCH": "The official document identifies a different tender.",
    "IDENTITY_UNCONFIRMED": "The official document did not establish a matching tender reference.",
    "INSTITUTION_EXCLUDED": "The official document identified an excluded institution.",
    "ITEM_UNCONFIRMED": "The document did not establish a qualifying purchase line.",
    "LISTING_STATUS_UNVERIFIED": "The official listing row was found. Original, amendment and current issuer status checks are separate.",
    "LISTING_UNCONFIRMED": "The official listing did not establish a unique matching tender.",
    "NETWORK_ERROR": "The official portal connection failed.",
    "PARSE_ERROR": "The official response could not be interpreted.",
    "PERSISTENCE_ERROR": "The stage result could not be saved locally.",
    "RATE_LIMITED": "The official portal requested a pause.",
    "REDIRECT_DISALLOWED": "The official portal redirected the reviewed request.",
    "RESPONSE_TOO_LARGE": "The official response exceeded the size limit.",
    "ROBOTS_DISALLOWED": "The official portal's robots rules disallow this request.",
    "ROBOTS_UNVERIFIED": "The official portal's robots rules require review.",
    "TERMINAL_STATUS_UNRESOLVED": "The terminal status requires matching, in-effect official evidence.",
    "TIMEOUT": "The official portal exceeded the request time limit.",
    "TLS_VERIFICATION_FAILED": "The official portal's TLS certificate could not be verified.",
    "UNEXPECTED_RESPONSE": "The official portal returned an unexpected response.",
    "UNSUPPORTED_PAGE": "The requested page is outside the reviewed listing scope.",
    "UNSUPPORTED_ROUTE": "No reviewed public route is available for this check.",
    "VERIFICATION_ERROR": "The verification stage failed unexpectedly.",
    "USER_DISABLED": "Direct verification through the separate AIIMS Jammu register is disabled.",
}
STAGE_COMPLETE_DETAILS = {
    "document": "Purchased-item and available tender fields recorded.",
    "related": "Dated, tender-specific amendment fields recorded.",
    "bilaspur_listing": "Matching institutional row and its linked notices were checked.",
    "rishikesh_listing": "Matching institutional row and its linked notices were checked.",
    "hll_listing": "Matching institutional row and its linked notices were checked.",
    "jammu_listing": "Matching AIIMS Jammu register entries and listed notices were checked.",
    "gem_status": "Current ongoing status and exact closing instant matched the official bid.",
    "chamba_submission": "The exact official submission window was saved.",
    "gte_status": "The matching GTE result and reported clocks were saved. Legal clearance remains separate.",
    "ra_status": "The matching reverse-auction stage and parent evidence were saved.",
    "gem_cancellation": "GeM confirmed the cancellation against the protected bid original.",
}
STAGE_STATE_DETAILS = {
    "queued": "Waiting for the verification worker.",
    "running": "The verification worker is checking this stage.",
    "partial": "The check left official evidence unresolved.",
    "blocked": "The check could not proceed.",
    "failed": "The check failed.",
    "excluded": "The stage was excluded from automatic processing.",
    "not_reached": "The job ended before this stage ran.",
}


def job_stage(row, job_state, active_lease, first_queued):
    kind, state, code = row["kind"], row["state"], row["code"]
    if state == "queued":
        if job_state == "running" and active_lease and first_queued:
            state = "running"
        elif job_state not in {"queued", "running"}:
            state = "not_reached"
    if state == "complete":
        detail = ("Reused previously verified original." if row["reused"] else STAGE_COMPLETE_DETAILS.get(kind, "Official evidence recorded."))
    else:
        detail = STAGE_CODE_DETAILS.get(code, STAGE_STATE_DETAILS.get(state, "Stage result recorded."))
    return {"kind": kind, "state": state, "code": code if code in STAGE_CODE_DETAILS else None, "detail": detail}
