import { expect, test } from "@playwright/test";

test("top navigation fits every section across desktop, tablet and mobile", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Verified active", exact: true })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Workspace navigation" });
  const toggle = page.getByRole("button", { name: "Open navigation" });
  for (const width of [1440, 1251, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    if (width <= 760) await toggle.click();
    await expect(nav.getByRole("link")).toHaveCount(10);
    const position = await nav.evaluate(node => {
      const rect = node.getBoundingClientRect();
      return rect.bottom <= document.querySelector("main")!.getBoundingClientRect().top &&
        Array.from(node.querySelectorAll("a")).every(link => {
          const box = link.getBoundingClientRect();
          return box.left >= 0 && box.right <= innerWidth;
        });
    });
    expect(position).toBe(true);
    if (width <= 760) {
      await page.keyboard.press("Tab");
      await expect(nav.getByRole("link").first()).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(toggle).toBeFocused();
      await expect(nav).toBeHidden();
    }
  }
});

test("section changes close the phone menu and retain filtered URLs when skipping navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 820 });
  await page.goto("/");
  const menu = page.getByRole("button", { name: "Open navigation" });
  const nav = page.getByRole("navigation", { name: "Workspace navigation" });
  for (const label of ["Tenders", "Scan Monitor", "Review Queue", "Institutions", "Coverage & Recovery", "Human Assistance", "Activity", "Insights", "Settings", "Overview"]) {
    await menu.click();
    await nav.getByRole("link", { name: label, exact: true }).click();
    await expect(page.getByRole("heading", { name: label, level: 1 })).toBeVisible();
    await expect(nav).toBeHidden();
    await expect(page.getByRole("main")).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
  await page.locator(".metric-primary").click();
  await expect(page.getByRole("heading", { level: 1, name: "Tenders" })).toBeVisible();
  const filtered = page.url();
  await page.locator(".skip-link").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  expect(page.url()).toBe(filtered);
});
