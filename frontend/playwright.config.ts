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
    // 127.0.0.1 counts as HTTPS for the browser: no service worker between page.route and the app
    serviceWorkers: 'block',
    launchOptions: chromium ? { executablePath: chromium } : {},
  },
  projects: [
    // the login sets the password on the first start; the other tests log in with it
    { name: 'login', testMatch: 'login.spec.ts', use: { ...devices['Desktop Chrome'] } },
    {
      name: 'pages',
      testMatch: [
        'pages.spec.ts',
        'overview.spec.ts',
        'goals.spec.ts',
        'history.spec.ts',
        'settings.spec.ts',
        'programs.spec.ts',
        'reports.spec.ts',
        'admin.spec.ts',
        'languages.spec.ts',
        'more.spec.ts',
        'timelapse.spec.ts',
        'users.spec.ts',
        'setup.spec.ts',
      ],
      dependencies: ['login'],
      use: { ...devices['Desktop Chrome'] },
    },
    {
      // the whole Chromium: the small headless one Playwright takes otherwise has no
      // notifications
      name: 'push',
      testMatch: 'push.spec.ts',
      dependencies: ['login'],
      use: { ...devices['Desktop Chrome'], channel: 'chromium' },
    },
  ],
  webServer: {
    command: 'node e2e/serve.mjs',
    url: `http://127.0.0.1:${port}/api/auth`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
