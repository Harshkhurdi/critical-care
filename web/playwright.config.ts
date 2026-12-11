import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 15_000,
  use: { baseURL: `http://127.0.0.1:${process.env.CRITICALCARE_WEB_PORT ?? "3000"}`, browserName: "chromium" },
  outputDir: "../.runtime/playwright-results",
});
