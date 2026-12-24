import { expect, test } from "@playwright/test";
import { verificationGaps } from "../app/verification-gaps";

test("shows overlapping requirements without conflating deadline precision and conflicts", () => {
  const tender = {
    primary_disposition: "likely_active", deadline_verification: "date_only",
    active_gaps: ["missing_target_delivery", "missing_exact_deadline", "ocr_required", "stale_status"],
  };
  expect(verificationGaps(tender)).toEqual([
    "Missing target consignee link", "Date-only deadline", "OCR needed on attached PDF", "Stale status check (>7d)",
  ]);
  expect(verificationGaps({ ...tender, primary_disposition: "verified_active" })).toEqual([]);
  expect(verificationGaps({ ...tender, primary_disposition: "awaiting_verification", active_gaps: undefined })).toEqual([]);
  expect(verificationGaps({
    primary_disposition: "human_review", deadline_verification: "conflicting",
    active_gaps: ["missing_exact_deadline", "legal_or_amendment_hold"],
    legal_holds: ["deadline_conflict", "listing_change_pending"],
  })).toEqual(["Conflicting official deadlines", "Changed listing needs a full recheck"]);
});
