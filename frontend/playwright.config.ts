import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  testMatch: "**/*.spec.ts",
  workers: 1,
  timeout: 75000,
  expect: { timeout: 12000 },
  use: {
    channel: "msedge",
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000",
    headless: true,
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
});
