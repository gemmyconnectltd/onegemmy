import { defineConfig, devices } from "@playwright/test";

// Browser flows against the local apps (the dev servers you already run: frontend on :3000, API on :8000). Nothing is started here.
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: "list",
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000", trace: "retain-on-failure", ...devices["Desktop Chrome"] },
});
