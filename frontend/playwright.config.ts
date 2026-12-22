// SPDX-License-Identifier: GPL-3.0-only
import { defineConfig, devices } from '@playwright/test'

const port = Number(process.env.E2E_PORT ?? 8099)
/** A Chromium of its own instead of the one from `npx playwright install`. */
const chromium = process.env.PW_CHROMIUM

export default defineConfig({
  testDir: 'e2e',
  // one service with one database for all tests, which build on each other
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    locale: 'de-DE',
    trace: 'off',
    launchOptions: chromium ? { executablePath: chromium } : {},
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'node e2e/serve.mjs',
    url: `http://127.0.0.1:${port}/api/auth`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
