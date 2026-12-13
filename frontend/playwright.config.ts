import { defineConfig } from "@playwright/test";
import { randomUUID } from "node:crypto";

process.env.ASK_TEST_PASSWORD ??= randomUUID();
const baseURL = "http://127.0.0.1:5174";
export default defineConfig({
  testDir: "tests",
  testMatch: "**/*.spec.ts",
  timeout: 150000,
  use: { baseURL, reducedMotion: "reduce" },
  webServer: [
    {
      cwd: "..",
      command: "python -m frontend.tests.ask_server",
      url: "http://127.0.0.1:8011/health",
      env: {
        PUBLIC_ORIGIN: baseURL,
        DEMO_MODE: "true",
        DEMO_PASSWORD_KEY: process.env.ASK_TEST_PASSWORD,
        ASK_TEST_PASSWORD: process.env.ASK_TEST_PASSWORD,
      },
    },
    {
      command: "node node_modules/vite/bin/vite.js --mode e2e --port 5174",
      url: baseURL,
    },
  ],
  workers: 2,
  projects: [1440, 390].flatMap((width) =>
    (["light", "dark"] as const).map((colorScheme) => ({
      name: width + "-" + colorScheme,
      use: {
        viewport: { width, height: width === 1440 ? 900 : 844 },
        colorScheme,
      },
    })),
  ),
});
