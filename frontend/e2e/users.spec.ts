// SPDX-License-Identifier: GPL-3.0-only
/**
 * Users and roles (0.6.0) with two browsers against the real service. The other tests log in
 * with the password alone, which works while there is one user: this one removes the users it
 * adds, also when it fails.
 */
import { expect, test, type Browser, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

const ANNA = 'Salami4567'

async function admin(page: Page): Promise<void> {
  const answer = await page.request.post('/api/auth/login', {
    data: { name: 'admin', password: PASSWORD },
  })
  expect(answer.status()).toBe(204)
}

test.afterEach(async ({ page }) => {
  await admin(page)
  const users = (await (await page.request.get('/api/users')).json()) as { id: number }[]
  for (const user of users.filter(({ id }) => id !== 1)) {
    expect((await page.request.delete(`/api/users/${user.id}`)).status()).toBe(204)
  }
})

/** A browser of its own for the second user, logged in through the page. */
async function logIn(browser: Browser, name: string, password: string): Promise<Page> {
  const page = await (await browser.newContext({ locale: 'de-DE' })).newPage()
  await page.goto('/login')
  await page.getByLabel('Benutzername').fill(name)
  await page.getByLabel('Passwort', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Anmelden' }).click()
  await expect(page.getByRole('heading', { name: 'Übersicht', level: 1 })).toBeVisible()
  return page
}

test('a viewer watches, becomes a user while watching, and is removed', async ({
  page,
  browser,
}) => {
  const problems = complaints(page)
  await admin(page)
  await page.goto('/')
  await page
    .getByRole('navigation', { name: 'Seiten' })
    .getByRole('link', { name: 'Benutzer', exact: true })
    .click()
  await expect(page.locator('[data-test=users-only-one]')).toBeVisible()
  await page.getByRole('button', { name: 'Benutzer anlegen' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Benutzername').fill('Anna')
  await dialog.getByLabel('Passwort', { exact: true }).fill(ANNA)
  await dialog.getByRole('button', { name: 'Anlegen' }).click()
  await expect(page.getByText('„Anna“ kann sich jetzt anmelden.')).toBeVisible()

  // Anna watches: live values, but nothing to press, and no page of the administration
  const anna = await logIn(browser, 'anna', ANNA)
  const annasProblems = complaints(anna)
  const pages = anna.getByRole('navigation', { name: 'Seiten' })
  await expect(anna.locator('[data-test=control-state]').first()).toBeVisible()
  await expect(anna.locator('[data-test=account-line]')).toContainText('Viewer')
  await expect(pages.getByRole('link', { name: 'Regelung' })).toHaveCount(0)
  await expect(anna.getByRole('button', { name: 'Anhalten' })).toHaveCount(0)
  await anna.goto('/settings/system')
  await expect(anna).toHaveURL(/\/$/)
  // the service itself refuses, whatever the page shows
  const refused = await anna.request.put('/api/control/light', { data: { on: true } })
  expect(refused.status()).toBe(403)

  // the admin makes her a user: her open page gets the buttons without a reload
  await page.locator('li', { hasText: 'Anna' }).getByRole('button', { name: 'ändern' }).click()
  await dialog.getByRole('radio', { name: 'User' }).click()
  await dialog.getByRole('button', { name: 'Speichern' }).click()
  await expect(anna.getByRole('button', { name: 'Anhalten' })).toBeVisible()
  await expect(pages.getByRole('link', { name: 'Regelung' })).toBeVisible()
  await expect(pages.getByRole('link', { name: 'System' })).toHaveCount(0)

  // removed: her browser is at the login at once
  await page.locator('li', { hasText: 'Anna' }).getByRole('button', { name: 'löschen' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Löschen' }).click()
  await expect(page.getByText('„Anna“ ist gelöscht.')).toBeVisible()
  await expect(anna).toHaveURL(/\/login/)
  // and with one user left, the password is enough again
  await expect(anna.getByLabel('Benutzername')).toHaveCount(0)
  expect([...problems, ...annasProblems]).toEqual([])
  await anna.context().close()
})

test('everyone changes their own password', async ({ page, browser }) => {
  await admin(page)
  const added = await page.request.post('/api/users', {
    data: { name: 'Bernd', role: 'viewer', password: ANNA },
  })
  expect(added.status()).toBe(201)
  const bernd = await logIn(browser, 'Bernd', ANNA)
  await bernd.locator('[data-test=account-line]').click()
  await expect(bernd.getByRole('heading', { name: 'Mein Konto', level: 1 })).toBeVisible()
  await bernd.getByLabel('Bisheriges Passwort').fill(ANNA)
  await bernd.getByLabel('Neues Passwort', { exact: true }).fill('Coppa7890')
  await bernd.getByLabel('Neues Passwort wiederholen').fill('Coppa7890')
  await bernd.getByRole('button', { name: 'Passwort ändern' }).click()
  await expect(bernd.getByText('Passwort geändert.')).toBeVisible()
  await bernd.getByRole('button', { name: 'Abmelden' }).click()
  await bernd.context().close()
  const again = await logIn(browser, 'Bernd', 'Coppa7890')
  await again.context().close()
})
