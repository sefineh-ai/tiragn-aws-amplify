/**
 * End-to-end check of the 2 a.m. story (NFR-REL, AC-01): runs against preview before every
 * production deploy. TIRAGN_E2E_URL picks the site (default: preview).
 */
import { defineConfig, devices } from '@playwright/test'

const baseURL = process.env.TIRAGN_E2E_URL ?? 'https://preview-wefb--tiragn.amplify.app'
// The test creates and signs a case, so it never runs where judges look at the live app.
if (new URL(baseURL).hostname === 'tiragn.amplify.app') {
  throw new Error('The end-to-end test runs on preview only, never on production.')
}

export default defineConfig({
  testDir: 'e2e',
  timeout: 300_000,
  expect: { timeout: 30_000 },
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL,
    locale: 'en-US',
    timezoneId: 'Africa/Addis_Ababa',
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
    channel: process.env.CI ? undefined : 'chrome',
  },
})
