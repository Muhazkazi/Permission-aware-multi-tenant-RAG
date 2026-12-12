import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  testMatch: "**/*.spec.ts",
  timeout: 150000,
  use: { baseURL: "http://127.0.0.1:5173", reducedMotion: "reduce" },
  webServer: {
    command: "node node_modules/vite/bin/vite.js",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: !process.env.CI,
  },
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
