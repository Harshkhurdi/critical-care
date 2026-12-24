import type { Tender } from "./dashboard-types";

const labels: Record<string, string> = {
  missing_equipment: "Equipment purchase unconfirmed",
  missing_target_delivery: "Missing target consignee link",
  missing_exact_deadline: "Missing exact deadline",
  stale_status: "Stale status check (>7d)",
  missing_open_status: "Official open status unconfirmed",
  future_status: "Status check dated in the future",
  expired_or_closed: "Deadline passed or bidding closed",
  portal_blocked: "Official portal access held",
  legal_or_amendment_hold: "Legal or amendment review pending",
  review_pending: "Equipment review pending",
  ocr_required: "OCR needed on attached PDF",
  extraction_failed: "Original extraction failed",
  submission_not_open: "Submissions have not opened",
  check_before_opening: "Status check predates opening",
  eligibility_unconfirmed: "Eligibility check outstanding",
};

const holds: Record<string, string> = {
  listing_change_pending: "Changed listing needs a full recheck",
  buyer_clarification: "Buyer clarification required",
  material_amendment_review: "Material amendment under review",
  amendment_review: "Amendment unverified",
  deadline_conflict: "Conflicting official deadlines",
  legal_evidence_review: "Legal evidence under review",
};

export function verificationGaps(tender: Pick<Tender, "primary_disposition" | "active_gaps" | "deadline_verification" | "legal_holds">) {
  if (!["likely_active", "awaiting_verification", "human_review", "external_blocked", "buyer_clarification"].includes(tender.primary_disposition ?? "")) return [];
  return [...new Set((tender.active_gaps ?? []).flatMap((key) => {
    if (key === "missing_exact_deadline") {
      if (tender.deadline_verification === "date_only") return ["Date-only deadline"];
      if (tender.deadline_verification === "conflicting") return [holds.deadline_conflict];
      if (tender.deadline_verification === "published_window") return ["Published closing time needs verification"];
    }
    if (key === "legal_or_amendment_hold" && tender.legal_holds?.length) {
      return tender.legal_holds.map((hold) => holds[hold] ?? labels[key]);
    }
    return [labels[key] ?? key.replaceAll("_", " ")];
  }))];
}
