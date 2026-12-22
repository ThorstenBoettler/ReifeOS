// SPDX-License-Identifier: GPL-3.0-only
/** The "Fertig, wenn" of step 4.2: every page in the design, light and dark switchable. */
import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

const PAGES = [
  ['Übersicht', '/'],
  ['Verlauf', '/history'],
  ['Reifeprogramme', '/programs'],
  ['Waagen', '/scales'],
  ['Webcam', '/webcam'],
  ['Ereignisse', '/events'],
  ['Regelung', '/settings/control'],
  ['Hardware', '/settings/hardware'],
  ['Benachrichtigungen', '/settings/notifications'],
  ['System', '/settings/system'],
] as const

/** Pages that are done; the others say in which step they come. */
const READY: string[] = [
  '/',
  '/history',
  '/programs',
  '/scales',
  '/settings/control',
  '/settings/hardware',
  '/settings/notifications',
  '/settings/system',
]

const DARK_BACKGROUND = 'rgb(20, 28, 29)'
const LIGHT_BACKGROUND = 'rgb(231, 236, 230)'

function theme(page: Page): Promise<string | undefined> {
  return page.evaluate(() => document.documentElement.dataset.theme)
}

function background(page: Page): Promise<string> {
  return page.evaluate(() => getComputedStyle(document.body).backgroundColor)
}

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test('every page is in the side bar', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/')
  const navigation = page.getByRole('navigation', { name: 'Seiten' })
  for (const [name, path] of PAGES) {
    const link = navigation.getByRole('link', { name, exact: true })
    await link.click()
    await expect(page).toHaveURL(new RegExp(`${path}$`))
    await expect(page.getByRole('heading', { name, level: 1 })).toBeVisible()
    await expect(link).toHaveAttribute('aria-current', 'page')
    const placeholder = page.locator('[data-test=placeholder]')
    if (READY.includes(path)) await expect(placeholder).toHaveCount(0)
    else await expect(placeholder).toContainText('Schritt 4.')
    await expect(page).toHaveTitle(`${name} · ReifeOS`)
  }
  await expect(page.locator('[data-test=hardware]')).toHaveText('Simulator')
  expect(problems).toEqual([])
})

test('light, dark and automatic', async ({ page }) => {
  const problems = complaints(page)
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/')
  expect(await theme(page)).toBe('light')

  await page.getByRole('radio', { name: 'Dunkel' }).click()
  await expect(page.getByRole('radio', { name: 'Dunkel' })).toHaveAttribute('aria-checked', 'true')
  expect(await theme(page)).toBe('dark')
  expect(await background(page)).toBe(DARK_BACKGROUND)

  // the choice holds on the next visit, before the app has even loaded (public/theme.js)
  await page.route('**/assets/*.js', (route) => route.abort())
  await page.reload()
  expect(await theme(page)).toBe('dark')
  await page.unroute('**/assets/*.js')
  await page.reload()

  await page.getByRole('radio', { name: 'Automatisch' }).click()
  expect(await theme(page)).toBe('light')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect.poll(() => theme(page)).toBe('dark')
  await page.emulateMedia({ colorScheme: 'light' })
  await expect.poll(() => background(page)).toBe(LIGHT_BACKGROUND)
  expect(problems).toEqual([])
})

test.describe('on the phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

  test('tabs at the bottom, the rest under "Mehr"', async ({ page }) => {
    const problems = complaints(page)
    await page.goto('/')
    const tabs = page.getByRole('navigation', { name: 'Seiten' })
    await expect(tabs.getByRole('link')).toHaveText([
      'Übersicht',
      'Verlauf',
      'Programme',
      'Webcam',
      'Mehr',
    ])
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('ReifeOS')

    await tabs.getByRole('link', { name: 'Verlauf' }).tap()
    await expect(page.getByRole('heading', { name: 'Verlauf', level: 1 })).toBeVisible()

    await tabs.getByRole('link', { name: 'Mehr' }).tap()
    await page.getByRole('link', { name: 'Waagen' }).tap()
    await expect(page).toHaveURL(/\/scales$/)
    await expect(page.getByRole('heading', { name: 'Waagen', level: 1 })).toBeVisible()
    await expect(tabs.getByRole('link', { name: 'Mehr' })).toHaveAttribute('aria-current', 'page')

    // nothing sticks out to the side
    for (const path of [
      '/',
      '/more',
      '/programs',
      '/scales',
      '/settings/control',
      '/settings/hardware',
      '/settings/notifications',
      '/settings/system',
    ]) {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        390,
      )
    }

    await page.goto('/more')
    await page.getByRole('radio', { name: 'Dunkel' }).tap()
    expect(await theme(page)).toBe('dark')
    await page.getByRole('button', { name: 'Abmelden' }).tap()
    await expect(page).toHaveURL(/\/login$/)
    expect(problems).toEqual([])
  })
})
