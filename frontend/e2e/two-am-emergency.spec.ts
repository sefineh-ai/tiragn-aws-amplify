/**
 * The 2 a.m. story, end to end on preview (the history is written in Amharic): the test physician
 * sends an Emergency Scan, the test radiologist claims and signs it, and the public verification
 * page confirms the report is genuine and carries a valid AWS KMS signature.
 * Uses the test's own accounts (the operator's `test_accounts` command; never the judges' demo
 * accounts, never production) and a synthetic image (no real patient data).
 */
import { expect, test, type Page } from '@playwright/test'

const PASSWORD = process.env.TIRAGN_E2E_PASSWORD ?? ''
const PHYSICIAN = 'e2e-physician@tiragn.com.et'
const RADIOLOGIST = 'e2e-radiologist@tiragn.com.et'
/** "Automated check: coughed up blood twice since last night." Amazon Translate alone gives "He bled". */
const HISTORY_AM = 'ራስ-ሰር ሙከራ፦ ከትናንት ምሽት ጀምሮ ሁለት ጊዜ ደም አስሏል።'

test.skip(!PASSWORD, 'Set TIRAGN_E2E_PASSWORD to the test accounts\' password (root .env.preview).')

async function signIn(page: Page, email: string) {
  await page.addInitScript(() => localStorage.setItem('tiragn.lang', 'en'))
  // Urgent alerts (a new or escalated Emergency case elsewhere) pop up over the page: dismiss them.
  await page.addLocatorHandler(page.getByRole('alert').filter({ has: page.getByRole('button', { name: 'Dismiss' }) }),
    async (alert) => { await alert.getByRole('button', { name: 'Dismiss' }).click() }, { noWaitAfter: true })
  await page.goto('/sign-in')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).not.toHaveURL(/sign-in/)
}

async function signOut(page: Page) {
  await page.getByRole('button', { name: /Account menu/ }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
}

/** RPT-XXXX-XXXX-XXXX: the first 12 hex digits of the report's UUID (as the backend prints it). */
const reportCode = (id: string) => {
  const h = id.replace(/-/g, '').toUpperCase()
  return `RPT-${h.slice(0, 4)}-${h.slice(4, 8)}-${h.slice(8, 12)}`
}

test('an Emergency Scan is read, signed and verifiable', async ({ page }) => {
  // 1. The referring physician sends an Emergency case.
  await signIn(page, PHYSICIAN)
  await page.goto('/cases/new')
  await page.getByLabel('Patient name').fill('E2E Test Patient')
  await page.getByLabel('Sex').selectOption('F')
  await page.getByLabel('Scan type').selectOption('CR')
  await page.getByLabel('Body part').fill('Chest')
  await page.getByRole('radio', { name: /Emergency/ }).check()
  // Written in Amharic, as a patient or physician may write it (FR-WEB-11).
  await page.getByLabel('Clinical history').fill(HISTORY_AM)
  await page.getByRole('button', { name: /Continue to images/ }).click()
  await expect(page).toHaveURL(/\/cases\/[0-9a-f-]{36}/)
  const caseId = page.url().match(/cases\/([0-9a-f-]{36})/)![1]
  const heading = page.getByRole('heading', { level: 1, name: /^TRG-/ })
  await expect(heading).toBeVisible()
  const caseNumber = (await heading.textContent())!.trim()

  await page.locator('input[type=file]:not([webkitdirectory])').first().setInputFiles('e2e/fixtures/film-photo.png')
  await expect(page.getByText('Uploaded', { exact: true })).toBeVisible({ timeout: 60_000 })
  await page.getByRole('button', { name: 'Submit for reporting' }).click()
  await expect(page.getByText('Waiting for our radiologists').first()).toBeVisible({ timeout: 120_000 })
  await signOut(page)

  // 2. The radiologist claims it from the queue and signs the report.
  await signIn(page, RADIOLOGIST)
  await page.goto('/queue')
  await expect(page.getByRole('heading', { name: 'Queue' })).toBeVisible()
  // A radiologist holds one case at a time: return any case an earlier, interrupted run left claimed.
  const earlier = page.getByRole('link', { name: 'Open your case' })
  await expect(earlier.or(page.getByRole('button', { name: 'Claim' })).first()).toBeVisible()  // the queue has loaded
  if (await earlier.isVisible()) {
    await earlier.click()
    await page.getByRole('button', { name: 'Release case' }).click()
    await page.getByLabel('Reason').fill('Automated end-to-end check, released')
    await page.getByRole('button', { name: 'Return to queue' }).click()
    await page.goto('/queue')
  }
  const row = page.locator('li, tr, article').filter({ hasText: caseNumber }).first()
  await row.getByRole('button', { name: 'Claim' }).click()
  await expect(page).toHaveURL(new RegExp(`/cases/${caseId}`))
  // Our radiologists read the Amharic history side by side with its English translation (Amazon Translate).
  const history = page.locator('.bilingual').first()
  await expect(history.locator('[lang=am]')).toContainText(HISTORY_AM)
  await expect(history.locator('[lang=en]')).toContainText('translated by Amazon Translate')
  await expect(history.locator('[lang=en]')).toContainText(/coughed up blood/i) // the clinical term list (glossary.py)
  await page.getByRole('button', { name: 'Blank report' }).click()
  // Type at once: the move to "Being reported" a moment later must not drop the text.
  await page.getByRole('textbox', { name: /^Findings/ }).fill('Automated check. No acute abnormality on this synthetic image.')
  await page.getByRole('textbox', { name: /^Impression/ }).fill('Normal synthetic study.')
  await expect(page.getByText('Being reported').first()).toBeVisible()
  await expect(page.getByRole('textbox', { name: /^Findings/ })).toHaveValue(/No acute abnormality/)
  // The English report starts with the history in English.
  await expect(page.getByRole('textbox', { name: 'Clinical information' })).toHaveValue(/coughed up blood/i)
  await page.getByRole('button', { name: 'Sign report' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Password').fill(PASSWORD)
  // The case page reloads the case after signing; its report then carries the ID.
  const signed = page.waitForResponse(async (r) => {
    if (!r.url().endsWith(`/cases/${caseId}`) || r.request().method() !== 'GET' || !r.ok()) return false
    const body = await r.json().catch(() => null)
    return body?.report?.status === 'signed'
  }, { timeout: 60_000 })
  await dialog.getByRole('button', { name: 'Sign', exact: true }).click()
  const reportId: string = (await (await signed).json()).report.id

  // 3. Anyone can check the signed report on the public verification page.
  await signOut(page)
  await page.goto(`/verify/${reportCode(reportId)}`)
  await expect(page.getByText('Genuine report, unchanged since signing')).toBeVisible()
  await expect(page.getByText(/^Valid: ECDSA P-256 with SHA-256/)).toBeVisible()
})
