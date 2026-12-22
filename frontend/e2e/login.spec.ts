// SPDX-License-Identifier: GPL-3.0-only
/** The "Fertig, wenn" of step 4.1 against the real service: set the password, log in. */
import { expect, test, type Page } from '@playwright/test'

const PASSWORD = 'Schinken123'

/**
 * Everything the browser complains about, a broken rule of the CSP included; not the
 * answers with an error that a test asks for on purpose (wrong password, too short).
 */
function complaints(page: Page): string[] {
  const found: string[] = []
  page.on('console', (message) => {
    const text = message.text()
    if (message.type() === 'error' && !text.startsWith('Failed to load resource:')) found.push(text)
  })
  page.on('pageerror', (error) => found.push(error.message))
  return found
}

test.describe.configure({ mode: 'serial' })

test('the first start sets the password', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Passwort festlegen' })).toBeVisible()

  const password = page.getByLabel('Passwort', { exact: true })
  const repeat = page.getByLabel('Passwort wiederholen')
  const submit = page.getByRole('button', { name: 'Festlegen und anmelden' })
  await password.fill('kurz')
  await repeat.fill('kurz')
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText('Das Passwort braucht mindestens 8 Zeichen.')

  await password.fill(PASSWORD)
  await repeat.fill(PASSWORD)
  await submit.click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.locator('[data-test=hardware]')).toHaveText('Simulator')

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Übersicht' })).toBeVisible()
  expect(problems).toEqual([])
})

test('log out and in again', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Anmelden' })).toBeVisible()
  await expect(page.getByLabel('Passwort wiederholen')).toHaveCount(0)

  const password = page.getByLabel('Passwort', { exact: true })
  await password.fill('Falsch123')
  await page.getByRole('button', { name: 'Anmelden' }).click()
  await expect(page.getByRole('alert')).toHaveText('Das Passwort ist falsch.')

  await password.fill(PASSWORD)
  await page.getByRole('button', { name: 'Anmelden' }).click()
  await expect(page.locator('[data-test=version]')).not.toBeEmpty()

  await page.getByRole('button', { name: 'Abmelden' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  expect(problems).toEqual([])
})

test('in English for an English browser', async ({ browser }) => {
  const context = await browser.newContext({ locale: 'en-GB' })
  const page = await context.newPage()
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Log in' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await context.close()
})
