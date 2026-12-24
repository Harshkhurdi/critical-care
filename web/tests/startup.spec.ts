import { expect, test } from "@playwright/test";

test("loads live database metrics and opens an official notice", async ({ page, request }) => {
  const summaryResponse = await request.get("/backend/overview/summary");
  expect(summaryResponse.ok()).toBe(true);
  const summary = await summaryResponse.json();
  expect(summary.schema_ready).toBe(true);
  expect(summary.registered_sources).toBeGreaterThan(0);
  expect(typeof summary.worker_heartbeat_recent).toBe("boolean");

  const overviewResponse = await request.get("/backend/overview");
  expect(overviewResponse.ok()).toBe(true);
  const overview = await overviewResponse.json();
  expect(overview.categories).toHaveLength(5);
  expect(overview.regions).toHaveLength(6);
  expect(overview.sources.length).toBeGreaterThan(0);

  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const loaded = page.waitForResponse((response) => response.url().endsWith("/backend/overview"));
  await page.goto("/");
  expect((await loaded).ok()).toBe(true);
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "System readiness" })).toBeVisible();
  await expect(page.getByText("PostgreSQL", { exact: true })).toBeVisible();
  await expect(page.getByText("Syringe and infusion pumps", { exact: true })).toBeVisible();

  const navigation = page.getByRole("navigation", { name: "Workspace navigation" });
  await navigation.getByRole("link", { name: "Coverage & Recovery" }).click();
  await expect(page.getByRole("heading", { name: "Official source registry" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Regional equipment coverage" }).locator("tbody tr")).toHaveCount(30);
  await page.getByText("View source-completeness matrix", { exact: true }).click();
  const requiredSources = page.getByRole("table", { name: "Required procurement sources" });
  const sharedSource = requiredSources.getByRole("row", { name: /Government Medical College Narnaul/ });
  await expect(sharedSource).toContainText("Shared official publication");
  await expect(sharedSource).toContainText("Direct Automated");
  await expect(sharedSource.getByRole("list", { name: "Official publication routes" }).getByRole("link")).toHaveAttribute("href", "https://gmcmewat.ac.in/Tender");
  await expect(sharedSource.getByText("Open portal and import tender", { exact: true })).toHaveCount(0);
  const jammuSource = requiredSources.getByRole("row", { name: /AIIMS Jammu institutional connector/ });
  await expect(jammuSource).toBeVisible();
  await expect(jammuSource).toContainText("Excluded from automation");
  await expect(jammuSource).toContainText("Historical quotation archive");

  await navigation.getByRole("link", { name: "Review Queue" }).click();
  await expect(page.getByRole("heading", { name: "Review candidates" })).toBeVisible();
  const candidate = overview.tenders.find((tender: { status: string }) => tender.status === "review");
  if (candidate) {
    await page.getByRole("textbox", { name: "Search tenders or IDs" }).fill(candidate.id);
    await page.getByRole("button", { name: candidate.title, exact: true }).click();
    const details = page.getByRole("dialog");
    await expect(details.getByRole("link", { name: "Open official notice" })).toHaveAttribute("href", candidate.url);
    await page.keyboard.press("Escape");
    await expect(details).toHaveCount(0);
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export CSV" }).click();
    expect((await download).suggestedFilename()).toBe("criticalcare-tenders.csv");
  }
  expect(pageErrors).toEqual([]);
});

test("offers accessible mobile navigation and a persistent theme", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("spinbutton", { name: "Protected originals budget (MiB)", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await page.getByLabel("Theme", { exact: true }).selectOption("dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
});

test("shows live source analytics and PostgreSQL storage detail", async ({ page }) => {
  await page.goto("/#insights");
  await expect(page.getByRole("heading", { name: "Source yield and scan outcomes" })).toBeVisible();
  const table = page.getByRole("region", { name: "Source yield and scan outcome table" });
  await expect(table.getByRole("cell", { name: "GeM All Bids" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Verification backlog" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Official documents and amendments" })).toBeVisible();
  const period = page.waitForResponse((response) => response.url().endsWith("/backend/insights?days=7"));
  await page.getByLabel("Insights period").selectOption("7");
  expect((await period).ok()).toBe(true);

  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("link", { name: "Settings" }).click();
  await page.getByText("PostgreSQL storage detail", { exact: true }).click();
  await expect(page.getByText("Cluster WAL retained", { exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "PostgreSQL table sizes" }).getByText("source_observations", { exact: true })).toBeVisible();
});
