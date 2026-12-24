import { expect, test } from "@playwright/test";
import {
  coverageState, discoveryAccessNotes, hasCoverageGap, hasDiscoveryGap, listingStatus,
  pdfRetrieval, type CoverageSource, type PublicationRoute,
} from "../app/coverage-state";

const source: CoverageSource = { key: "reviewed-source", document_route: false };
const mirror: PublicationRoute = {
  publisher: "gem", method: "buyer", query: "Reviewed buyer", url: null, status: "configured_unvalidated",
};

test("listing discovery and PDF retrieval follow independent evidence", () => {
  const direct = { ...source, capabilities: { direct_enabled: true, listing_state: "observed" } };
  expect(coverageState(direct)).toBe("direct");
  expect(pdfRetrieval(direct)).toBe("Manual PDF Download");
  expect(hasDiscoveryGap(direct)).toBe(false);
  expect(hasCoverageGap(direct)).toBe(true);

  const held = {
    ...direct, document_route: true,
    capabilities: { direct_enabled: true, listing_state: "blocked", current_restriction: "CAPTCHA_REQUIRED" },
  };
  expect(coverageState(held)).toBe("interactive");
  expect(pdfRetrieval(held)).toBe("Auto-PDF");
  expect(discoveryAccessNotes(held)).toEqual(["Active listing hold · CAPTCHA required"]);
});

test("a configured mirror is distinct from a checked official route", () => {
  const configured = { ...source, capabilities: { direct_enabled: false, coverage_mode: "opt_in", routes: [mirror] } };
  expect(coverageState(configured)).toBe("mirror");
  expect(hasDiscoveryGap(configured)).toBe(true);
  expect(listingStatus(mirror.status)).toBe("Configured · no completed listing check");
  expect(discoveryAccessNotes(configured)).toEqual(["Direct opt-in is off"]);

  const checked = { ...configured, capabilities: { ...configured.capabilities, routes: [{ ...mirror, status: "parent_checked" }] } };
  expect(coverageState(checked)).toBe("mirror");
  expect(hasDiscoveryGap(checked)).toBe(false);
  expect(listingStatus("parent_checked")).toBe("Parent listing checked");
  expect(coverageState(source)).toBe("manual");
});

test("saved failures identify specific access limits without treating old CAPTCHA as a hold", () => {
  const blocked = {
    ...source, captcha_observed: true, last_error_code: "TLS_VERIFICATION_FAILED",
    capabilities: { direct_enabled: true, listing_state: "blocked", current_restriction: "TLS_VERIFICATION_FAILED" },
  };
  expect(coverageState(blocked)).toBe("direct");
  expect(discoveryAccessNotes(blocked)).toEqual([
    "Active listing hold · TLS certificate verification failed", "CAPTCHA previously observed",
  ]);
  expect(discoveryAccessNotes({ ...source, last_error_code: "ACCESS_DENIED", last_error: "robots.txt returned HTTP 403" }))
    .toEqual(["Latest listing failure · Publisher robots.txt returned HTTP 403"]);
  expect(discoveryAccessNotes({ ...source, last_error_code: "ACCESS_DENIED" }))
    .toEqual(["Latest listing failure · Publisher denied automated access"]);
  expect(discoveryAccessNotes({ ...source, last_error_code: "ROBOTS_DISALLOWED" }))
    .toEqual(["Latest listing failure · Publisher robots.txt disallows this route"]);
});

test("identifies a held mirror without changing discovery or permission policy", () => {
  const row = { ...source, classification: "permission_required", capabilities: {
    coverage_mode: "opt_in", direct_enabled: false,
    routes: [{ ...mirror, status: "blocked", hold_reasons: ["CAPTCHA_REQUIRED"] }],
  } };
  expect(coverageState(row)).toBe("mirror");
  expect(discoveryAccessNotes(row)).toEqual([
    "Mirror hold · gem · CAPTCHA required", "Direct opt-in is off", "Direct listing requires publisher permission",
  ]);
});
