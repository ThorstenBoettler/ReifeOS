// SPDX-License-Identifier: GPL-3.0-only
/** Step 4.7: events and log, webcam, what is new, the language, and the app on the phone. */
import { expect, test } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test('events from the service, as a file too', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/events')
  // the simulator started the control when the service came up
  await expect(page.locator('[data-test=event]').first()).toBeVisible()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Als CSV' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^reifeos-ereignisse-\d{4}-\d\d-\d\d\.csv$/)
  expect(problems).toEqual([])
})

test('events in English, also what happens while the page is open', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/events')
  await page.getByRole('radio', { name: 'English' }).click()
  const events = page.locator('[data-test=event]')
  // the first password came with the first start
  await expect(events.filter({ hasText: 'Password set' }).first()).toBeVisible()
  await expect(events.filter({ hasText: 'Passwort' })).toHaveCount(0)

  const added = await page.request.post('/api/users', {
    data: { name: 'Käse-Otto', role: 'viewer', password: PASSWORD },
  })
  const { id } = (await added.json()) as { id: number }
  // the other tests log in with the password alone, which takes a single user
  expect((await page.request.delete(`/api/users/${id}`)).status()).toBe(204)
  await expect(
    events.filter({ hasText: 'User “Käse-Otto” (Viewer) added by “admin”' }),
  ).toBeVisible()
  await expect(events.filter({ hasText: 'User “Käse-Otto” deleted by “admin”' })).toBeVisible()

  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'As CSV' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^reifeos-events-\d{4}-\d\d-\d\d\.csv$/)
  expect(problems).toEqual([])
})

test('the log of the service', async ({ page }) => {
  const problems = complaints(page)
  // the browser tests have no system helper (it runs as root on the Pi)
  await page.route('**/api/system/log?*', (route) =>
    route.fulfill({
      json: {
        unit: 'reifeos',
        lines: ['2026-12-22T21:30:00+01:00 reifeos[612]: Regelung gestartet'],
        truncated: false,
      },
    }),
  )
  await page.goto('/events')
  await page.getByRole('tab', { name: 'Protokoll' }).click()
  await expect(page).toHaveURL(/\/events\?tab=log$/)
  await expect(page.locator('[data-test=log-lines-text]')).toHaveText(/Regelung gestartet/)
  expect(problems).toEqual([])
})

test('a picture from the webcam and the light', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/webcam')
  const picture = page.locator('[data-test=webcam-picture]')
  await expect(picture).toBeVisible()
  // the simulator's picture has arrived and is drawn
  await expect
    .poll(() => picture.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0)
  // "Licht an" or, while the timer has it on, "Dauerhaft an"
  const toggle = page.locator('[data-test=light-toggle]')
  const before = await toggle.textContent()
  await toggle.click()
  await expect(page.locator('[data-test=light-state]')).toHaveText('Von Hand eingeschaltet.')
  await expect(toggle).toHaveText('Zurück zur Zeitsteuerung')
  await toggle.click()
  await expect(toggle).toHaveText(before ?? '')
  expect(problems).toEqual([])
})

test('what is new, and English', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/system')
  await page.getByRole('link', { name: 'Was ist neu' }).click()
  await expect(page.getByRole('heading', { name: 'Was ist neu', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2 }).first()).toHaveText(/^\d+\.\d+\.\d+ \(/)

  await page.getByRole('radio', { name: 'English' }).click()
  await expect(page.getByRole('heading', { name: "What's new", level: 1 })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: "What's new", level: 1 })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.lang)).toBe('en')
  await page.getByRole('radio', { name: 'Deutsch' }).click()
  await expect(page.getByRole('heading', { name: 'Was ist neu', level: 1 })).toBeVisible()
  expect(problems).toEqual([])
})

test('the description of the API opens in its own window and leads back', async ({
  page,
  context,
}) => {
  // Swagger UI comes from the internet; the way back must be there without it
  await context.route('https://cdn.jsdelivr.net/**', (route) => route.abort())
  await page.goto('/settings/system')
  const opened = page.waitForEvent('popup')
  await page.getByRole('link', { name: 'Beschreibung der API' }).click()
  const docs = await opened
  await expect(docs).toHaveURL('/api/docs')
  // the click closes the window, now and then before Playwright is through with the click
  const back = docs.getByRole('link', { name: 'Zurück zu ReifeOS' })
  await Promise.all([
    docs.waitForEvent('close'),
    back.click().catch((error: unknown) => {
      if (!docs.isClosed()) throw error
    }),
  ])
  await expect(page).toHaveURL('/settings/system')

  // in the same window, as an app may open it: there is nothing to close
  await page.goto('/api/docs')
  await page.getByRole('link', { name: 'Zurück zu ReifeOS' }).click()
  await expect(page.getByRole('heading', { name: 'System', level: 1 })).toBeVisible()
})

test('everything a phone needs to install the app', async ({ page, request }) => {
  await page.goto('/')
  const href = await page.locator('link[rel=manifest]').getAttribute('href')
  expect(href).toBe('/manifest.webmanifest')
  const answer = await request.get(href ?? '')
  expect(answer.headers()['content-type']).toBe('application/manifest+json')
  const manifest = (await answer.json()) as {
    display: string
    start_url: string
    icons: { src: string; sizes: string; purpose?: string }[]
  }
  expect(manifest.display).toBe('standalone')
  expect(manifest.start_url).toBe('/')
  expect(manifest.icons.map((icon) => icon.sizes)).toEqual(['192x192', '512x512', '512x512'])
  for (const icon of [...manifest.icons.map((icon) => icon.src), '/icons/apple-touch-icon.png']) {
    const png = await request.get(icon)
    expect(png.status(), icon).toBe(200)
    expect(png.headers()['content-type']).toBe('image/png')
  }
  // iOS 27 takes the Home Screen icon only from the page itself
  const touch = await page.locator('link[rel=apple-touch-icon]').getAttribute('href')
  expect(touch).toMatch(/^data:image\/png;base64,/)
  const inlined = Buffer.from(touch?.split(',')[1] ?? '', 'base64')
  const file = await (await request.get('/icons/apple-touch-icon.png')).body()
  expect(inlined.equals(file)).toBe(true)
  const worker = await request.get('/sw.js')
  expect(worker.headers()['content-type']).toBe('text/javascript; charset=utf-8')
  expect((await request.get('/offline.html')).status()).toBe(200)
})
