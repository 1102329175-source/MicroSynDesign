import { defineConfig } from "@playwright/test";
import path from "node:path";

const root = path.resolve(__dirname, "..");
const workspace = path.join(root, "workspace", "browser-tests", String(Date.now()));
export default defineConfig({
  testDir: "./e2e",
  outputDir: "../workspace/playwright-results",
  workers: 1,
  timeout: 75_000,
  expect: { timeout: 12_000 },
  use: {
    baseURL: "http://127.0.0.1:3325",
    viewport: { width: 1440, height: 900 },
    channel: process.env.PLAYWRIGHT_CHANNEL || (process.platform === "win32" ? "msedge" : undefined),
    screenshot: "only-on-failure",
  },
  webServer: [
    { command: "uv run --locked python -m uvicorn ui_fixture:app --app-dir tests --host 127.0.0.1 --port 8325", cwd: root,
      env: { LLM_PROVIDER: "demo", MICRO_LITERATURE_ONLINE: "false", MICRO_WORKSPACE: workspace },
      url: "http://127.0.0.1:8325/api/health", reuseExistingServer: false },
    { command: "npm run dev -- --hostname 127.0.0.1 --port 3325", cwd: __dirname,
      env: { MICRO_API_ORIGIN: "http://127.0.0.1:8325", MICRO_NEXT_DIST_DIR: ".next/e2e" }, url: "http://127.0.0.1:3325", timeout: 120_000,
      reuseExistingServer: false },
  ],
});
