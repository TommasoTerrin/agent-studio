import { defineConfig, devices } from "@playwright/test";

// E2E runs against the compose stack already up on http://localhost:3000 (see docs/development-workflow.md).
// Chromium only; the backend must run with AGENT_MODEL=test so no real model is called: start the stack
// with the overlay docker-compose.e2e.yml (see its header), which forces it whatever .env says, and
// also pins the committed public profile.
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
