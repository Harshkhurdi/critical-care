import { expect, test } from "@playwright/test";

test("shows the persisted scan state after a browser reload", async ({ page, request }) => {
  const response = await request.get("/backend/scans/latest");
  expect(response.ok()).toBe(true);

  await page.goto("/#scan-monitor");
  await expect(page.getByRole("heading", { name: "Scan Monitor", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /quick scan/i })).toBeVisible();
  const restored = page.waitForResponse((result) => result.url().endsWith("/backend/scans/latest"));
  await page.reload();
  expect((await restored).ok()).toBe(true);
  await expect(page.getByRole("heading", { name: "Scan Monitor", exact: true })).toBeVisible();
});

test("reviews regional buyers and held checkpoints before starting the selected plan", async ({ page }) => {
  const planKey = "a".repeat(64);
  const checkpoint = "deep:regional-bbmb:w0:2026-12-12:2027-01-10:1";
  const latest = { scan: null, modes: [{ key: "comprehensive", available: true, detail: "Reviewed public searches." }] };
  await page.route("**/backend/scans/latest", (route) => route.fulfill({ json: latest }));
  await page.route("**/backend/scans/plan?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("mode")).toBe("comprehensive");
    return route.fulfill({ json: {
      mode: "comprehensive", regions: params.getAll("regions"), plan_key: planKey, starting_pages: 1,
      estimate_note: "The count covers starting checkpoints.", active_scan: null,
      excluded: [{ key: "cppp", name: "CPPP", reason: "The route has no reviewed scope for the selected regions." }],
      sources: [{
        key: "gem", name: "GeM", region: null, scope: "GeM public searches.", starting_pages: 1,
        page_scopes: [], revalidated_checkpoints: [],
        queries: [{
          key: "bbmb", form: "ministry", applicable_regions: ["punjab"],
          institution: "Bhakra Beas Management Board, including BBMB Hospital Nangal", parent_organization: "Ministry of Power",
          buyer_scope: "BHAKRA BEAS MANAGEMENT BOARD", buyer_state: null, consignee_scope: null,
          equipment_scope: "All tracked equipment families screened from results",
          exact_value: "BHAKRA BEAS MANAGEMENT BOARD", publication_route: "https://bidplus.gem.gov.in/advance-search",
          search_limitations: "The buyer does not establish delivery.",
          windows: [{ from: "2026-12-12", through: "2027-01-10", checkpoint }],
        }],
        holds: [{ host: "bidplus.gem.gov.in", block_code: "ROBOTS_DENIED", next_allowed: null, checkpoints: [checkpoint] }],
        completed_checkpoints: [{
          page_key: checkpoint, page_number: 1044, completed_at: "2026-12-12T09:00:00Z",
          scan_id: "61f847fd-ccd1-42f6-b2e1-39977fc16bb0",
        }],
      }],
    } });
  });
  await page.route("**/backend/scans", (route) => route.fulfill({ json: latest }));
  await page.goto("/#scan-monitor");
  const review = page.getByRole("button", { name: "Review Comprehensive Deep Scan" });
  const start = page.getByRole("button", { name: "Start Comprehensive Deep Scan" });
  const punjab = page.getByRole("checkbox", { name: "Punjab", exact: true });
  const chandigarh = page.getByRole("checkbox", { name: "Chandigarh", exact: true });
  await punjab.check();
  await expect(start).toHaveCount(0);
  await review.click();
  await expect(start).toBeVisible();
  await chandigarh.check();
  await expect(start).toHaveCount(0);
  await review.click();
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Scan plan preview" }) });
  await expect(panel.getByText("Punjab, Chandigarh", { exact: true })).toBeVisible();
  await panel.getByText(/GeM · 1 starting checkpoints · 1 held · 1 previously completed/).click();
  await panel.getByText("BHAKRA BEAS MANAGEMENT BOARD", { exact: true }).click();
  await expect(panel.getByText("Ministry of Power", { exact: true })).toBeVisible();
  await expect(panel.getByText("The buyer does not establish delivery.")).toBeVisible();
  await panel.getByText("Excluded routes (1)", { exact: true }).click();
  await expect(panel.getByText("CPPP", { exact: true })).toBeVisible();
  const queued = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/backend/scans"));
  await start.click();
  expect((await queued).postDataJSON()).toEqual({
    mode: "comprehensive", regions: ["punjab", "chandigarh"], plan_key: planKey,
  });
});

test("a user-started Deep Scan commits real listing checkpoints", async ({ page, request }) => {
  test.skip(process.env.CRITICALCARE_LIVE_SCAN !== "1", "Requires a public portal request. Run explicitly.");
  test.setTimeout(125_000);

  await page.goto("/#scan-monitor");
  const created = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/backend/scans")
  );
  await page.getByRole("button", { name: "Start Standard Deep Scan" }).click();
  const response = await created;
  expect(response.ok(), await response.text()).toBe(true);
  const { scan: submitted } = await response.json();
  expect(submitted.id).toBeTruthy();
  expect(submitted.pages_total).toBeGreaterThan(0);

  await expect.poll(async () => {
    const result = await request.get("/backend/scans/latest");
    if (!result.ok()) return false;
    const { scan } = await result.json();
    return scan?.id === submitted.id && ["completed", "partial", "failed"].includes(scan.status);
  }, { timeout: 110_000 }).toBe(true);
  const { scan } = await (await request.get("/backend/scans/latest")).json();
  expect(scan.pages_completed).toBeGreaterThan(0);
  expect(scan.sources.find((source: { key: string }) => source.key === "aiims-jammu")?.pages_total ?? 0).toBe(0);
  await expect(page.getByRole("button", { name: "Export Scan Report" })).toBeVisible();
});

test("rejects a foreign host at the local web proxy", async ({ request }) => {
  const result = await request.get("/backend/overview", { headers: { Host: "external.invalid" } });
  expect(result.status()).toBe(400);
});

test("shows attachment outcomes and sends recovery actions to the local API", async ({ page }) => {
  const file = {
    id: "61f847fd-ccd1-42f6-b2e1-39977fc16bb0", reference: "GEM/2026/B/8270154",
    url: "https://mkp.gem.gov.in/example", host: "mkp.gem.gov.in", role: "line_item_schedule",
    state: "processed", outcome: "evidence_recovered", retrieval_state: "downloaded",
    extraction_state: "extracted", verification_state: "verified", local_copy: true,
    parent_url: "https://bidplus.gem.gov.in/showbidDocument/10161292", attempts: 1,
  };
  const summary = { total: 1, legacy: 1, queued: 0, running: 0, local: 1, evidence_recovered: 1 };
  await page.route("**/backend/attachments?*", (route) => {
    const manual = new URL(route.request().url()).searchParams.get("review_only") === "true";
    return route.fulfill({ json: { summary, total: manual ? 0 : 1, items: manual ? [] : [file] } });
  });
  await page.route(`**/backend/attachments/${file.id}`, (route) => route.fulfill({ json: {
    ...file, findings: { items: [{ description: "C-arm", quantity: 1 }] },
  } }));
  await page.route("**/backend/verification/jobs", (route) => route.fulfill({ json: { eligible: 1, queued: 1 } }));
  await page.route("**/backend/attachments/actions", (route) => route.fulfill({ json: { added: 0, queued: 1 } }));
  await page.goto("/#scan-monitor");
  const queue = page.getByRole("table", { name: "Attachment queue" });
  await expect(queue.getByRole("row", { name: /GEM\/2026\/B\/8270154/ })).toContainText("Evidence Recovered", { ignoreCase: true });
  await queue.getByText("Inspect document", { exact: true }).click();
  await expect(queue.getByText("C-arm · 1", { exact: true })).toBeVisible();
  await expect(queue.getByRole("link", { name: "Download protected original" })).toHaveAttribute("href", `/backend/attachments/${file.id}/original`);
  const action = page.waitForRequest((request) => request.url().endsWith("/backend/attachments/actions"));
  await page.getByRole("button", { name: "Resume Remaining Attachments" }).click();
  expect((await action).postDataJSON()).toEqual({ action: "resume" });
  await expect(page.getByText("1 attachment checks queued.", { exact: true })).toBeVisible();
  for (const [name, expected] of [
    ["Run Local OCR on Manual PDFs", "run_local_ocr"],
    ["Reprocess Extracted Manual Attachments", "reprocess_extracted_manual"],
  ]) {
    const posted = page.waitForRequest((request) => request.url().endsWith("/backend/attachments/actions"));
    await page.getByRole("button", { name, exact: true }).click();
    expect((await posted).postDataJSON()).toEqual({ action: expected });
  }
  for (const [name, expected] of [
    ["Refresh Stale Open Tenders", "refresh_stale"],
    ["Reprocess Saved Originals", "reprocess_originals"],
  ]) {
    const posted = page.waitForRequest((request) => request.url().endsWith("/backend/verification/jobs") && request.method() === "POST");
    await page.getByRole("button", { name, exact: true }).click();
    expect((await posted).postDataJSON()).toEqual({ action: expected, limit: 20 });
  }
  await page.getByRole("checkbox", { name: "Show only manual reviews" }).check();
  await expect(page.getByText("No files awaiting manual review.", { exact: true })).toBeVisible();
  await expect(queue).toHaveCount(0);
});
