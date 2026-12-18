import { expect, test } from "@playwright/test";

const scanId = "61f847fd-ccd1-42f6-b2e1-39977fc16bb0";
const sessionId = "3ebc9bd0-4ddd-4c95-b64a-6557fd409ca4";
const host = "etenders.example.invalid";
const failureDate = "2026-12-12T09:00:00Z";
const target = { scan_id: scanId, source_key: "portal-one", page_key: "latest-home" };
const otherTarget = { ...target, source_key: "portal-two" };
const probePath = `**/backend/portal-holds/${host}/test-and-clear`;
const assistedPath = `**/backend/portal-holds/${host}/assisted-session`;

function routeHold(checkpoint: typeof target, probeAfter: string | null = null) {
  const route = {
    ...checkpoint, url: `https://${host}/${checkpoint.source_key}`, method: "GET", probe_after: probeAfter,
    error_code: "CAPTCHA_REQUIRED", detail: "Human verification required.", supports_revalidation: true,
    supports_assisted_session: true, allowed: false,
  };
  return {
    ...route, host, block_code: route.error_code, restriction_scope: "route", first_recorded_failure: failureDate,
    last_success: null, last_revalidated: null, next_allowed: "2099-01-01T00:00:00Z",
    required_action: "Check this saved listing once.", routes: [route],
  };
}

test.beforeEach(async ({ page }) => {
  await page.route("**/backend/**", (route) => route.fulfill({ status: 503, json: { detail: "Unmocked backend route." } }));
  await page.route("**/backend/assistance", (route) => route.fulfill({ json: { tasks: [] } }));
  await page.route("**/backend/scans/latest", (route) => route.fulfill({ json: { scan: null } }));
});

test("tests one saved listing and preserves a sibling route on the same host", async ({ page }) => {
  let failed = false;
  let cleared = false;
  const detail = "The public listing matched its adapter. Only this listing hold was cleared.";
  await page.route("**/backend/portal-holds", (route) => route.fulfill({ json: { holds: [
    routeHold(target, failed ? "2099-01-01T00:00:00Z" : null),
    ...(!cleared ? [routeHold(otherTarget)] : []),
    { host: "restricted.example.invalid", block_code: "ROBOTS_DISALLOWED", restriction_scope: "host",
      first_recorded_failure: failureDate, last_success: null, last_revalidated: null, next_allowed: null,
      required_action: "Use the official manual workflow.", routes: [] },
  ] } }));
  await page.route(probePath, (route) => {
    expect(route.request().method()).toBe("POST");
    if (!failed) {
      expect(route.request().postDataJSON()).toEqual(target);
      failed = true;
      return route.fulfill({ json: { validated: false, error_code: "CAPTCHA_REQUIRED", detail: "The listing is still held." } });
    }
    expect(route.request().postDataJSON()).toEqual(otherTarget);
    cleared = true;
    return route.fulfill({ json: { validated: true, error_code: null, detail } });
  });
  await page.goto("/#assistance");
  const holds = page.locator("section").filter({ has: page.getByRole("heading", { name: "Portal access holds" }) });
  const rows = holds.locator(".scan-assistance-list > li");
  const first = rows.filter({ hasText: target.source_key });
  const other = rows.filter({ hasText: otherTarget.source_key });
  const restricted = rows.filter({ hasText: "restricted.example.invalid" });
  await expect(first.getByText("Listing route", { exact: true })).toBeVisible();
  await expect(first.getByText("GET", { exact: true })).toBeVisible();
  await expect(restricted.getByText("Host-wide", { exact: true })).toBeVisible();
  await expect(restricted.getByRole("button", { name: "Test & Clear" })).toHaveCount(0);
  await expect(restricted.getByRole("button", { name: "Launch Assisted Browser Session" })).toHaveCount(0);
  await first.getByRole("button", { name: "Test & Clear" }).click();
  await expect(holds.getByRole("alert")).toHaveText("CAPTCHA_REQUIRED · The listing is still held.");
  await expect(first.getByRole("button", { name: "Test & Clear" })).toBeDisabled();
  await other.getByRole("button", { name: "Test & Clear" }).click();
  await expect(holds.getByRole("status")).toHaveText(detail);
  await expect(other).toHaveCount(0);
  await expect(first).toBeVisible();
  await expect(restricted).toBeVisible();
});

test("waits for human confirmation before completing an assisted listing", async ({ page }) => {
  const detail = "Saved 1 observations from one human-confirmed listing. The automated access cooldown remains.";
  let completionRequested = false;
  await page.route("**/backend/portal-holds", (route) => route.fulfill({ json: { holds: [routeHold(target)] } }));
  await page.route(assistedPath, (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual(target);
    return route.fulfill({ json: { session_id: sessionId, state: "starting", detail: "Opening the temporary browser." } });
  });
  await page.route(`${assistedPath}/${sessionId}`, (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postData()).toBeNull();
      completionRequested = true;
      return route.fulfill({ json: { session_id: sessionId, state: "waiting", detail: "Checking the displayed listing." } });
    }
    expect(route.request().method()).toBe("GET");
    return route.fulfill({ json: completionRequested ? { session_id: sessionId, state: "validated", detail }
      : { session_id: sessionId, state: "waiting", detail: "The temporary browser is waiting." } });
  });
  await page.goto("/#assistance");
  await page.getByRole("button", { name: "Launch Assisted Browser Session" }).click();
  const confirm = page.getByRole("button", { name: "Confirm Assisted Session" });
  await expect(confirm).toBeDisabled();
  await expect(confirm).toBeEnabled();
  expect(completionRequested).toBe(false);
  await confirm.click();
  await expect(page.getByRole("button", { name: "Checking assisted listing…" })).toBeDisabled();
  await expect(page.getByText(detail, { exact: true })).toBeVisible();
  await expect(page.getByText("Listing route", { exact: true })).toBeVisible();
});

test("starts HITES reconciliation from a saved parent and shows the linked follow-up", async ({ page }) => {
  const base = { key: "current", number: 1, url: "https://hites.example.invalid/tenders" };
  const source = {
    key: "hites", name: "HITES", status: "failed", pages_total: 1, pages_completed: 0, pages_remaining: 0,
    can_reconcile: true, reconciliation_pages: [base], pages: [{
      ...base, key: "stale-checkpoint", number: 2, status: "failed", error_code: "RESULT_SET_CHANGED",
    }],
  };
  const parent = {
    id: scanId, mode: "deep", status: "partial", started_at: failureDate, finished_at: failureDate,
    pages_total: 1, pages_completed: 0, pages_remaining: 0, events: [], sources: [source],
  };
  const followup = { ...parent, id: sessionId, mode: "reconcile", status: "queued", reconciles_scan_id: scanId, sources: [] };
  const latest = { ...parent, id: "bb755708-e70a-4cf6-9c08-6532802d75ba", status: "completed", sources: [{
    ...source, status: "completed", pages_completed: 1, pages: [{ ...base, status: "completed" }],
  }] };
  let submitted = false;
  await page.route("**/backend/scans/latest", (route) => route.fulfill({ json: { scan: submitted ? followup : latest } }));
  await page.route("**/backend/scans/history?limit=25", (route) => route.fulfill({ json: { scans: [parent] } }));
  await page.route(`**/backend/scans/${scanId}/report`, (route) => route.fulfill({ json: { scan: parent, metrics: {} } }));
  await page.route(`**/backend/scans/${scanId}/actions`, (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ action: "reconcile_source", source_key: "hites" });
    submitted = true;
    return route.fulfill({ json: { scan: followup } });
  });
  await page.goto("/#scan-monitor");
  await page.getByText("HITES", { exact: true }).click();
  await page.getByRole("button", { name: "Reconcile Changed Results", exact: true }).click();
  await expect(page.getByText("Start a bounded check of the listing pages below.")).toBeVisible();
  await page.getByRole("button", { name: "Close preview" }).click();
  await page.getByRole("button", { name: "View Scan History" }).click();
  await page.getByRole("button", { name: /^View report from/ }).click();
  const report = page.getByRole("dialog", { name: "Scan report" });
  await report.getByText("Source results (1)", { exact: true }).click();
  await report.getByRole("button", { name: "Reconcile Changed Results for HITES", exact: true }).click();
  await expect(report.getByText("Check the current official HITES listing and discover its follow-up pages.")).toBeVisible();
  await expect(report.getByRole("link", { name: "Current", exact: true })).toHaveAttribute("href", base.url);
  await expect(report.getByText(/Parent scan/)).toContainText(scanId);
  await report.getByRole("button", { name: "Start targeted reconciliation" }).click();
  await expect(report).toHaveCount(0);
  await expect(page.getByText(/Reconciles scan/)).toContainText(scanId);
});
