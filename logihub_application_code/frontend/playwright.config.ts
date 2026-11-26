import { defineConfig } from "@playwright/test";
const liveURL = process.env.LOGIHUB_LIVE_URL;

export default defineConfig({
  testDir: "./e2e",
  testMatch: liveURL ? "**/live-production.spec.ts" : "**/*.spec.ts",
  testIgnore: liveURL ? [] : ["**/live-production.spec.ts"],
  workers: 1,
  timeout: 45000,
  expect: { timeout: 12000 },
  reporter: "list",
  use: {
    baseURL: liveURL || "http://127.0.0.1:3000",
    channel: process.env.PLAYWRIGHT_CHANNEL || "chrome",
    headless: true,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: liveURL ? undefined : [
    { command: "python -m uvicorn main:app --host 127.0.0.1 --port 8000", cwd: "../backend", url: "http://127.0.0.1:8000/", reuseExistingServer: true, timeout: 30000 },
    { command: "npm run dev -- --hostname 127.0.0.1 --port 3000", url: "http://127.0.0.1:3000", reuseExistingServer: true, timeout: 60000 },
  ],
});
