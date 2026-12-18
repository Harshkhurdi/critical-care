import { expect, test, type Page } from "@playwright/test";

const candidate = {
  key: "bb755708-e70a-4cf6-9c08-6532802d75ba", id: "PROC-001", title: "Ventilator supply notice", source: "Official notices",
  category: "Ventilators", url: "https://example.gov.in/notice/PROC-001", published: null, deadline: null,
  reported_deadline_date: "2026-11-25", region: null, status: "review", buyer: null, institution: null, quantity: null,
  buckets: ["discovered", "awaiting_verification", "deadline_unknown"], verification_reasons: ["Consignee location is missing.", "Deadline time is unverified."],
  equipment_verification: "candidate", geography_verification: "unknown", deadline_verification: "unverified",
  candidate_category_keys: ["ventilators"], confirmed_category_keys: [], region_keys: [], recently_discovered: true,
};
const excluded = { ...candidate, key: "3ebc9bd0-4ddd-4c95-b64a-6557fd409ca4", id: "PROC-002", title: "Excluded procurement notice", status: "excluded", buckets: ["excluded"] };
const overview = {
  tenders: [candidate, excluded],
  buckets: { discovered: 1, verified_active: 0, verified_upcoming: 0, published_upcoming: 0, likely_active: 0,
    awaiting_verification: 1, deadline_unknown: 1, expired: 0, cancelled: 0, excluded: 1 },
  confirmed_relevant: 0, counts: { active: 0, closing_3: 0, closing_7: 0, closing_14: 0, review: 1 },
  categories: [{ key: "ventilators", label: "Ventilators", active: 0, candidates: 1, confirmed: 0 }], regions: [], sources: [],
  coverage: { observed_sources: 1, source_failures: 0, captcha_required: 0, newly_discovered: 1, recently_extended: 0 },
};

async function mockStatus(page: Page) {
  await page.route("**/backend/health", (route) => route.fulfill({ json: { status: "ready", checks: [] } }));
  await page.route("**/backend/scans/latest", (route) => route.fulfill({ json: { scan: null } }));
}

test("matches status tabs with the live overview response", async ({ page }) => {
  const response = page.waitForResponse((entry) => entry.url().endsWith("/backend/overview"));
  await page.goto("/#tenders");
  const result = await response;
  expect(result.ok()).toBe(true);
  const live = await result.json() as { buckets: Record<string, number>; tenders: { buckets: string[] }[] };
  const labels = {
    discovered: "All Discovered", verified_active: "Verified Active", likely_active: "Likely Active",
    verified_upcoming: "Verified Upcoming", published_upcoming: "Published Upcoming",
    awaiting_verification: "Awaiting Verification", deadline_unknown: "Deadline Unknown", expired: "Expired",
    outside_target: "Outside Target Regions", non_qualifying: "Non-qualifying Equipment",
    reverse_auction: "Reverse Auction", human_review: "Human Review", buyer_clarification: "Buyer Clarification",
    external_blocked: "External Block", historical_unverified: "Historical Status Unconfirmed",
    submission_closed: "Submission Closed", under_evaluation: "Under Evaluation", awarded: "Awarded",
    retendered: "Retendered", cancelled: "Cancelled / Withdrawn", excluded: "Excluded",
  };
  const number = new Intl.NumberFormat("en-IN");
  for (const [bucket, label] of Object.entries(labels)) {
    const expected = live.tenders.filter((tender) => tender.buckets.includes(bucket)).length;
    expect(live.buckets[bucket]).toBe(expected);
    await expect(page.getByRole("tab", { name: `${label} ${number.format(expected)}`, exact: true })).toBeVisible();
  }
  await expect(page.getByRole("tab", { name: /^All Discovered/ })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("tbody tr")).toHaveCount(Math.min(12, live.buckets.discovered));
});

test("shows canonical candidates by default and keeps verified active separate", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/backend/tenders/*/evidence", (route) => route.fulfill({ json: { items: [], regions: [], observations: [] } }));
  await page.route("**/backend/verification/jobs?*", (route) => route.fulfill({ json: { jobs: [], counts: {} } }));
  await page.goto("/");
  await expect(page.getByRole("link", { name: /Ventilators, 1 candidate/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Ventilators, 0 confirmed" })).toBeVisible();
  await page.getByRole("link", { name: /Discovered candidates 1/ }).click();
  const tabs = page.getByRole("tablist", { name: "Tender status" });
  const all = tabs.getByRole("tab", { name: "All Discovered 1" });
  const active = tabs.getByRole("tab", { name: "Verified Active 0" });
  await expect(all).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("button", { name: excluded.title })).toHaveCount(0);
  const row = page.getByRole("row").filter({ hasText: candidate.title });
  await expect(row.getByText("Quantity unknown")).toBeVisible();
  await expect(row.getByText("Listed date pending verification")).toBeVisible();
  await expect(row.locator("summary").filter({ hasText: candidate.verification_reasons[0] })).toBeVisible();
  await expect(row.getByRole("link", { name: /Open official notice/ })).toHaveAttribute("href", candidate.url);
  await row.getByRole("button", { name: candidate.title }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Verification requirements" })).toBeVisible();
  await expect(dialog.getByText(candidate.verification_reasons[1])).toBeVisible();
  await page.keyboard.press("Escape");
  await all.focus();
  await page.keyboard.press("ArrowRight");
  await expect(active).toHaveAttribute("aria-selected", "true");
  await expect(active).toBeFocused();
  await expect(page.getByText("Candidates await verification", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: candidate.title })).toHaveCount(0);
  await tabs.getByRole("tab", { name: "Excluded 1" }).click();
  await expect(page.getByRole("button", { name: excluded.title })).toBeVisible();
});

test("retains saved views without applying a restrictive default filter", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/backend/tenders/search?*", (route) => route.fulfill({ json: { ids: [] } }));
  await page.goto("/#tenders");
  const search = page.getByRole("textbox", { name: "Search tenders or IDs" });
  await expect(page.getByRole("button", { name: candidate.title })).toBeVisible();
  await search.fill("Excluded from this search");
  await expect(page.getByText("No matching tenders", { exact: true })).toBeVisible();
  await page.getByText("Saved views", { exact: true }).click();
  await page.getByLabel("New view name").fill("My saved search");
  await page.getByRole("button", { name: "Save current view" }).click();
  await page.reload();
  await expect(search).toHaveValue("");
  await expect(page.getByRole("button", { name: candidate.title })).toBeVisible();
  await page.getByText("Saved views", { exact: true }).click();
  await page.getByLabel("Saved view", { exact: true }).selectOption("My saved search");
  await expect(search).toHaveValue("Excluded from this search");
  await page.getByRole("button", { name: "Clear tender filters" }).click();
  await expect(page.getByRole("button", { name: candidate.title })).toBeVisible();
});

test("presents a local API failure without publishing zero counts", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ status: 503, json: { detail: "database unavailable" } }));
  await page.goto("/#tenders");
  await expect(page.getByText("Tender data unavailable", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry loading tenders" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "All Discovered 0" })).toHaveCount(0);
  await expect(page.getByText("No scan has been run", { exact: true })).toHaveCount(0);
});

test("queues tender and batch checks and renders worker progress", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/backend/tenders/*/evidence", (route) => route.fulfill({ json: { items: [], regions: [], observations: [], automatic_evidence: [] } }));
  let submitted: { action: string; tender_id?: string } | undefined;
  await page.route("**/backend/verification/jobs", (route) => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { queued: 1, eligible: 1 } });
  });
  await page.route("**/backend/verification/jobs?*", (route) => route.fulfill({ json: submitted ? {
    counts: { partial: 1 }, jobs: [{ id: "attempt-1", tender_id: candidate.key, action: submitted.action, state: "partial", reason: "Consignee remains unknown", created_at: "2026-11-24T09:30:00Z" }],
  } : { counts: {}, jobs: [], summary: { eligible: 1, pending: 0, running: 0 } } }));
  await page.goto("/#review-queue");
  const queue = page.getByLabel("Current verification queue");
  await expect(queue.getByText("Eligible to queue")).toBeVisible();
  await expect(queue.locator("dd").first()).toHaveText("1");
  await page.getByRole("button", { name: "Verify All Eligible Candidates" }).click();
  await expect(page.getByText("1 verification job queued.")).toBeVisible();
  expect(submitted).toEqual({ action: "verify_eligible" });
  await expect(page.getByText("Consignee remains unknown", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: candidate.title }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Recheck Corrigenda" }).click();
  await expect(dialog.getByText("1 verification job queued.")).toBeVisible();
  expect(submitted).toEqual({ action: "recheck_corrigenda", tender_id: candidate.key });
  await expect(dialog.getByRole("button", { name: "Verify Tender" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Recheck Official Status" })).toBeVisible();
});

test("imports downloaded evidence without an official URL", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ json: overview }));
  await page.route("**/backend/verification/jobs?*", (route) => route.fulfill({ json: { counts: {}, jobs: [] } }));
  const document = "Equipment,Quantity\nVentilator,2\n";
  await page.route("**/backend/tenders/import", (route) => {
    const request = route.request();
    expect(request.method()).toBe("POST");
    expect(request.headers()["x-document-name"]).toBe("notice.csv");
    expect(request.headers()["x-official-source"]).toBeUndefined();
    expect(request.postData()).toBe(document);
    return route.fulfill({ json: { created: true, tender_id: candidate.key, document: {} } });
  });
  await page.goto("/#review-queue");
  await page.getByText("Import a tender document", { exact: true }).click();
  await page.getByLabel("Document", { exact: true }).setInputFiles({ name: "notice.csv", mimeType: "text/csv", buffer: Buffer.from(document) });
  await page.getByRole("button", { name: "Import Document" }).click();
  await expect(page.getByText("Document imported and a review candidate was created.")).toBeVisible();
});

test("keeps equipment and region linked in filters, saved views, details and both exports", async ({ page }) => {
  await mockStatus(page);
  const mixed = {
    ...candidate, title: "Mixed procurement", category: "Ventilators, Defibrillators", region: "Punjab, Haryana",
    candidate_category_keys: [], confirmed_category_keys: ["ventilators", "defibrillators"], region_keys: ["punjab", "haryana"],
    verified_equipment_regions: { ventilators: ["haryana"], defibrillators: ["punjab"] },
    regional_quantities: [{ category_key: "defibrillators", item: "Defibrillator", unit: "units", by_region: { punjab: 3 } }],
    target_region_confirmed: true, equipment_verification: "confirmed", geography_verification: "verified",
    deadline: "2026-12-12T10:00:00Z", deadline_date: "2026-12-12", deadline_verification: "exact",
    official_status: "open", official_status_observed_at: "2026-12-11T10:00:00Z",
    evaluated_at: "2026-12-12T11:00:00Z", effective_procurement_status: "expired", status: "closed",
    buckets: ["discovered", "expired"], snapshot_token: "a".repeat(64), verification_reasons: [],
  };
  await page.route("**/backend/overview", (route) => route.fulfill({ json: {
    ...overview, tenders: [mixed], buckets: { ...overview.buckets, expired: 1 },
    categories: [{ key: "ventilators", label: "Ventilators" }, { key: "defibrillators", label: "Defibrillators" }],
    regions: [{ key: "punjab", label: "Punjab" }, { key: "haryana", label: "Haryana" }],
  } }));
  await page.route("**/backend/tenders/*/evidence", (route) => route.fulfill({ json: { items: [], regions: [], observations: [] } }));
  await page.route("**/backend/verification/jobs?*", (route) => route.fulfill({ json: { jobs: [], counts: {} } }));
  await page.route("**/backend/tenders/export", (route) => route.fulfill({
    status: 409, json: { detail: "A status changed. Refresh and export again." },
  }));
  await page.goto("/#tenders");
  const title = page.getByRole("button", { name: mixed.title });
  await expect(title).toBeVisible();
  await page.getByText("Filters", { exact: true }).click();
  await page.getByRole("combobox", { name: "Region", exact: true }).selectOption("Punjab");
  const ventilators = page.getByRole("checkbox", { name: "Ventilators" });
  await ventilators.check();
  await expect(title).toHaveCount(0);
  await ventilators.uncheck();
  await page.getByRole("checkbox", { name: "Defibrillators" }).check();
  const status = page.getByRole("combobox", { name: "Procurement status" });
  await status.selectOption("expired");
  await expect(title).toBeVisible();
  await expect(page.getByText(/Defibrillators → Punjab \(3 units\)/)).toBeVisible();
  await page.getByText("Saved views", { exact: true }).click();
  await page.getByLabel("New view name").fill("Expired Punjab defibrillators");
  await page.getByRole("button", { name: "Save current view" }).click();
  await page.getByRole("button", { name: "Clear filters", exact: true }).click();
  await page.getByLabel("Saved view", { exact: true }).selectOption("Expired Punjab defibrillators");
  await expect(status).toHaveValue("expired");
  await expect(page.getByRole("combobox", { name: "Region", exact: true })).toHaveValue("Punjab");
  await title.click();
  const details = page.getByRole("dialog");
  await expect(details.locator("dd").filter({ hasText: /^Expired$/ })).toBeVisible();
  await expect(details.locator("dd").filter({ hasText: /^Open$/ })).toBeVisible();
  await page.keyboard.press("Escape");
  for (const [label, format] of [["Export CSV", "csv"], ["Export Excel", "xlsx"]]) {
    const download = page.waitForRequest("**/backend/tenders/export");
    await page.getByRole("button", { name: label }).click();
    expect((await download).postDataJSON()).toEqual({
      format, ids: [mixed.key], evaluated_at: mixed.evaluated_at, snapshot_tokens: { [mixed.key]: mixed.snapshot_token },
    });
    await expect(page.getByRole("alert").filter({ hasText: "Refresh and export again." })).toBeVisible();
  }
});

test("distinguishes stored data, limited access, missing workers and API disconnection", async ({ page }) => {
  await mockStatus(page);
  await page.route("**/backend/overview", (route) => route.fulfill({ json: overview }));
  let stage = "no_worker";
  await page.route("**/backend/health", (route) => stage === "offline" ? route.abort() : route.fulfill({ json: {
    status: stage === "no_worker" ? "degraded" : "ready", checks: [], data_available: true,
    worker_readiness: stage === "no_worker" ? "unavailable" : "ready",
    scanning_readiness: stage === "no_worker" ? "unavailable" : "partial",
    source_access: { registered: 8, implemented: 4, held_hosts: 2, early_availability_known: true },
  } }));
  await page.goto("/#tenders");
  await expect(page.getByText("Stored tenders are available. Scanning is unavailable.")).toBeVisible();
  await expect(page.getByRole("button", { name: candidate.title })).toBeVisible();
  stage = "limited";
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(page.getByText("Scanning is limited for some sources")).toBeVisible();
  stage = "offline";
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(page.getByText("Local backend is unreachable")).toBeVisible();
});
