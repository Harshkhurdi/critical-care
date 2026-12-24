export const coverageStates = {
  direct: "Direct Automated",
  mirror: "Covered via GeM/NIC",
  interactive: "Interactive Handoff",
  manual: "Manual Only",
} as const;

export type CoverageState = keyof typeof coverageStates;
export type PublicationRoute = {
  publisher: string; method: string; query: string; url: string | null; status: string; hold_reasons?: string[];
};
export type CoverageSource = {
  key: string; classification?: string; shared_with?: string | null; captcha_observed?: boolean;
  last_error?: string | null; last_error_code?: string | null; document_route?: boolean;
  capabilities?: {
    coverage_mode?: string; direct_enabled?: boolean; direct_opt_in?: boolean;
    archive_only?: boolean; listing_state?: string; current_restriction?: string | null;
    routes?: PublicationRoute[];
  };
};

const nicPublishers = new Set(["cppp", "cppp-epublish", "punjab-eproc", "chandigarh-etenders", "hp-etenders", "jk-etenders", "haryana-etenders", "uttarakhand-etenders"]);
const assistedPublishers = new Set(["defence-eproc", "ireps", "gmc-hamirpur"]);
const handoffCodes = new Set(["CAPTCHA_REQUIRED", "ACCESS_DENIED"]);
const checkedStates = new Set(["observed", "checked_empty", "parent_checked"]);

const listingStates: Record<string, string> = {
  observed: "Listing results observed",
  checked_empty: "Listing checked · no results",
  parent_checked: "Parent listing checked",
  configured_unvalidated: "Configured · no completed listing check",
  attempted_unverified: "Listing check unsuccessful",
  partial: "Listing partially checked",
  stale: "Last completed check over 7 days ago",
  blocked: "Listing access blocked",
  manual_lookup: "Manual lookup",
  user_disabled: "Listing disabled",
};

const accessReasons: Record<string, string> = {
  CAPTCHA_REQUIRED: "CAPTCHA required",
  ACCESS_DENIED: "Publisher denied automated access",
  HTTP_403: "HTTP 403 Forbidden",
  AUTH_REQUIRED: "Publisher authentication required",
  LEGAL_ACCESS_DENIED: "Publisher legal access restriction",
  ROBOTS_DISALLOWED: "Publisher robots.txt disallows this route",
  ROBOTS_UNVERIFIED: "Could not verify publisher robots.txt",
  TLS_VERIFICATION_FAILED: "TLS certificate verification failed",
  RATE_LIMITED: "Publisher requested a pause",
  HTTP_429: "HTTP 429 rate limit",
  HTTP_5XX: "Publisher server error (HTTP 5xx)",
};

export function listingStatus(status: string): string {
  return listingStates[status] ?? status.replaceAll("_", " ");
}

function accessReason(code: string, detail?: string | null): string {
  if (/\brobots(?:\.txt)?\b/i.test(detail ?? "") && /\b403\b/.test(detail ?? "")) {
    return "Publisher robots.txt returned HTTP 403";
  }
  if (code === "ACCESS_DENIED" && /\b403\b/.test(detail ?? "")) return accessReasons.HTTP_403;
  return accessReasons[code] ?? code.replaceAll("_", " ").toLowerCase();
}

export function discoveryAccessNotes(source: CoverageSource): string[] {
  const capabilities = source.capabilities;
  const restriction = capabilities?.current_restriction;
  const lastError = source.last_error_code;
  const notes: string[] = [];
  const heldMirrors = new Set(mirrorRoutes(source).flatMap((route) =>
    (route.hold_reasons ?? []).map((reason) => `${route.publisher} · ${accessReason(reason)}`)));
  for (const note of heldMirrors) notes.push(`Mirror hold · ${note}`);
  const holdReason = restriction ? accessReason(restriction) : null;
  const failureReason = lastError ? accessReason(lastError, source.last_error) : null;
  if (holdReason) notes.push(`Active listing hold · ${holdReason}`);
  if (failureReason && failureReason !== holdReason) notes.push(`Latest listing failure · ${failureReason}`);
  if (source.captcha_observed && restriction !== "CAPTCHA_REQUIRED" && lastError !== "CAPTCHA_REQUIRED") {
    notes.push("CAPTCHA previously observed");
  }
  if (capabilities?.archive_only) notes.push("Historical quotation archive · Excluded from automation");
  else if (capabilities?.coverage_mode === "opt_in" && !capabilities.direct_opt_in) notes.push("Direct opt-in is off");
  else if (source.classification === "user_disabled") notes.push("Direct listing disabled");
  if (source.classification === "permission_required") notes.push("Direct listing requires publisher permission");
  return notes;
}

export function pdfRetrieval(source: CoverageSource): "Auto-PDF" | "Manual PDF Download" {
  return source.document_route === true ? "Auto-PDF" : "Manual PDF Download";
}

export function mirrorRoutes(source: CoverageSource): PublicationRoute[] {
  return (source.capabilities?.routes ?? []).filter((route) =>
    (route.publisher === "gem" || nicPublishers.has(route.publisher)) && route.method !== "manual_lookup");
}

export function sharedRoutes(source: CoverageSource): PublicationRoute[] {
  return (source.capabilities?.routes ?? []).filter((route) => route.method === "shared_listing");
}

export function coverageState(source: CoverageSource): CoverageState {
  const capabilities = source.capabilities;
  const blocked = capabilities?.listing_state === "blocked";
  if (capabilities?.direct_enabled && !blocked) return "direct";
  if (mirrorRoutes(source).length) return "mirror";
  if (sharedRoutes(source).length) return "direct";
  if (handoffCodes.has(capabilities?.current_restriction ?? source.last_error_code ?? "")) return "interactive";
  if (capabilities?.direct_enabled || (!capabilities && source.classification?.startsWith("automated_"))) return "direct";
  if (source.captcha_observed || assistedPublishers.has(source.key)) return "interactive";
  return "manual";
}

export function hasDiscoveryGap(source: CoverageSource): boolean {
  const state = coverageState(source);
  if (source.capabilities?.current_restriction || source.last_error_code || source.last_error) return true;
  if (state === "manual" || state === "interactive") return true;
  if (state === "mirror") return mirrorRoutes(source).every((route) => !checkedStates.has(route.status));
  if (source.capabilities?.direct_enabled && source.capabilities.listing_state) {
    return !checkedStates.has(source.capabilities.listing_state);
  }
  const shared = sharedRoutes(source);
  return shared.length > 0 && shared.every((route) => !checkedStates.has(route.status));
}

export function hasCoverageGap(source: CoverageSource): boolean {
  return hasDiscoveryGap(source) || source.document_route === false;
}
