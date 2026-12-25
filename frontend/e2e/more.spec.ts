// SPDX-License-Identifier: GPL-3.0-only
/** Events and log, webcam, what is new, the language, and the app on the phone. */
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

test('the user manual is in the app, chapter by chapter', async ({ page, baseURL }) => {
  const problems = complaints(page)
  const elsewhere: string[] = []
  page.on('request', (request) => {
    const url = request.url()
    if (url.startsWith('http') && !url.startsWith(`${baseURL}/`)) elsewhere.push(url)
  })
  await page.goto('/')
  const side = page.getByRole('navigation', { name: 'Seiten' })
  await side.getByRole('link', { name: 'Benutzerhandbuch' }).click()
  await expect(page).toHaveURL('/manual')
  await expect(page.getByRole('heading', { name: 'Benutzerhandbuch', level: 1 })).toBeVisible()
  const picture = page.getByRole('img', { name: 'Die Übersicht am Computer' })
  // it is there, in the shape the page has kept free for it
  const shape = () =>
    picture.evaluate((img: HTMLImageElement) => [
      img.naturalWidth / img.naturalHeight,
      img.width / img.height,
    ])
  await expect.poll(async () => (await shape())[0]).toBeGreaterThan(0)
  const [real, kept] = await shape()
  expect(kept).toBeCloseTo(real ?? 0, 1)

  // a link in the text far down, then back to the same place
  const text = page.locator('[data-test=manual]')
  await text.getByRole('link', { name: 'Backup', exact: true }).click()
  await expect(page).toHaveURL('/manual/admin/backup')
  await expect(page.getByRole('heading', { name: 'Backup', level: 2 })).toBeVisible()
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await page.goBack()
  await expect(page).toHaveURL('/manual')
  await expect(text.getByRole('link', { name: 'Backup', exact: true })).toBeInViewport()

  // straight to a heading, as from a bookmark
  await page.goto('/manual/admin/hardware#demo-modus')
  await expect(page.getByRole('heading', { name: 'Demo-Modus' })).toBeInViewport()
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(500)
  expect(elsewhere).toEqual([])
  expect(problems).toEqual([])
})

test('the user manual changes its language with the interface', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/manual/nutzer/waagen')
  const text = page.locator('[data-test=manual]')
  await expect(page.getByRole('heading', { name: 'Waagen und Zielgewicht' })).toBeVisible()
  await page.locator('[data-test=language-en]').click()
  await expect(page.getByRole('heading', { name: 'Scales and target weight' })).toBeVisible()
  await expect(page).toHaveURL('/manual/nutzer/waagen')
  const picture = text.getByRole('img', { name: 'Two scales with target weight and forecast' })
  const width = () => picture.evaluate((img: HTMLImageElement) => img.naturalWidth)
  await expect.poll(width).toBeGreaterThan(0)

  // the links stay in the language
  await text.getByRole('link', { name: 'All chapters' }).click()
  await text.getByRole('link', { name: 'Hardware', exact: true }).click()
  await expect(text.getByRole('heading', { name: 'Demo mode' })).toBeAttached()
  await page.locator('[data-test=language-de]').click()
  await expect(text.getByRole('heading', { name: 'Demo-Modus' })).toBeAttached()
  expect(problems).toEqual([])
})

test('the user manual on the phone, under "Mehr"', async ({ page }) => {
  const problems = complaints(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/more')
  await page.getByRole('link', { name: 'Benutzerhandbuch' }).click()
  await page.locator('[data-test=manual]').getByRole('link', { name: 'Hardware' }).click()
  await expect(page.getByRole('heading', { name: 'Hardware', level: 2 })).toBeVisible()
  // the pictures and tables stay within the screen
  const [wide, screen] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    window.innerWidth,
  ])
  expect(wide).toBe(screen)
  await page.getByRole('link', { name: 'Alle Kapitel' }).click()
  await expect(page).toHaveURL('/manual')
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
