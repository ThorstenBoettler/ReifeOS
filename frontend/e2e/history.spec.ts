// SPDX-License-Identifier: GPL-3.0-only
/**
 * The "Fertig, wenn" of step 4.4: 30 days of history to look at and zoom, with the mouse
 * and on the phone with two fingers. The service has 30 days of made-up measurements
 * (e2e/seed-history.py), one a minute, with defrosting every eight hours.
 */
import { expect, test, type Locator, type Page, type Response } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

const DAY = 86_400

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

/** The next load of the measurements, as start, end and points. */
function nextLoad(page: Page): Promise<{ start: number; end: number; points: number }> {
  return page
    .waitForResponse(
      (answer: Response) =>
        answer.url().includes('/api/history/measurements') && answer.status() === 200,
    )
    .then((answer) => {
      const query = new URL(answer.url()).searchParams
      return {
        start: Number(query.get('start')),
        end: Number(query.get('end')),
        points: Number(query.get('points')),
      }
    })
}

/** Where the temperature chart is, once its lines are there. */
async function chartArea(
  page: Page,
): Promise<{ over: Locator; x: number; y: number; width: number; height: number }> {
  const over = page.locator('[data-test=chart-temperature] .u-over')
  await expect(page.locator('[data-test=line-setpoint_temperature]')).toBeVisible()
  await over.scrollIntoViewIfNeeded()
  const found = await over.boundingBox()
  if (!found) throw new Error('the chart is not visible')
  return { over, ...found }
}

test('thirty days at a glance', async ({ page }) => {
  const problems = complaints(page)
  const first = nextLoad(page)
  await page.goto('/history')
  await expect(page.getByRole('heading', { name: 'Verlauf', level: 1 })).toBeVisible()
  const day = await first
  expect(day.end - day.start).toBe(DAY)
  // about one value per pixel of the chart
  expect(day.points).toBeGreaterThan(500)
  expect(day.points).toBeLessThan(1280)

  const history = page.locator('[data-test=history]')
  for (const kind of ['temperature', 'humidity', 'weight', 'meat', 'relays'])
    await expect(history.locator(`[data-test=chart-${kind}] canvas`)).toBeVisible()
  await expect(history.locator('[data-test=chart-temperature]')).toContainText('Soll')
  await expect(history.locator('.legend')).toContainText('Abtauen')
  await expect(history.locator('[data-test=chart-temperature] .side')).toContainText(/\d+,\d°C/)
  await expect(history.locator('[data-test=chart-weight]')).toContainText('Waage 2')
  await expect(history.locator('[data-test=chart-relays]')).toContainText('Kühlung')

  const month = nextLoad(page)
  await page.locator('[data-test=span-30d]').click()
  const loaded = await month
  expect(loaded.end - loaded.start).toBe(30 * DAY)
  await expect(page.locator('[data-test=span-30d]')).toHaveAttribute('aria-pressed', 'true')
  await expect(history.locator('[data-test=window]')).toContainText(' bis ')
  expect(problems).toEqual([])
})

test('hide a line, also after the next visit', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/history')
  const chart = page.locator('[data-test=chart-weight]')
  const second = chart.getByRole('checkbox', { name: 'Waage 2' })
  await expect(second).toBeChecked()
  // the colours of the lines in the canvas: weight 2 is gone once it is hidden
  const has = (variable: string) =>
    chart.locator('canvas').evaluate((element, name) => {
      const canvas = element as HTMLCanvasElement
      const hex = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
      const want = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16))
      const { data } = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height)
      for (let i = 0; i < data.length; i += 4)
        if (data[i + 3] === 255 && want.every((part, at) => Math.abs(data[i + at] - part) < 4))
          return true
      return false
    }, variable)
  await expect.poll(() => has('--weight-2')).toBe(true)

  await chart.getByText('Waage 2').click()
  await expect(second).not.toBeChecked()
  await expect.poll(() => has('--weight-2')).toBe(false)
  expect(await has('--weight')).toBe(true)

  await page.reload()
  await expect(second).not.toBeChecked()
  await chart.getByText('Waage 1').click()
  await expect(chart).toContainText('Alle Linien sind ausgeblendet')
  await expect(chart.locator('canvas')).toHaveCount(0)
  expect(problems).toEqual([])
})

test('zoom with the mouse, back with a double click', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/history')
  const area = await chartArea(page)
  const over = area.over

  // mark the middle fifth of the last 24 hours: about five hours, loaded in finer detail
  const zoomed = nextLoad(page)
  const y = area.y + area.height / 2
  await page.mouse.move(area.x + area.width * 0.4, y)
  await page.mouse.down()
  await page.mouse.move(area.x + area.width * 0.6, y, { steps: 5 })
  await page.mouse.up()
  const window = await zoomed
  expect(window.end - window.start).toBeGreaterThan(3.5 * 3600)
  expect(window.end - window.start).toBeLessThan(6.5 * 3600)
  await expect(page.locator('[data-test=reset]')).toBeVisible()
  await expect(page.locator('[data-test=span-24h]')).toHaveAttribute('aria-pressed', 'false')

  const back = nextLoad(page)
  await over.dblclick()
  const whole = await back
  expect(whole.end - whole.start).toBe(DAY)
  await expect(page.locator('[data-test=reset]')).toHaveCount(0)
  expect(problems).toEqual([])
})

test.describe('on the phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('two fingers zoom, one finger moves, the button goes back', async ({ page }) => {
    const problems = complaints(page)
    await page.goto('/history')
    const area = await chartArea(page)
    const touch = await page.context().newCDPSession(page)
    const y = area.y + area.height / 2
    const middle = area.x + area.width / 2
    const fingers = (apart: number) => [
      { x: middle - apart / 2, y, id: 1 },
      { x: middle + apart / 2, y, id: 2 },
    ]

    // spread two fingers from 40 to 160 pixels: a quarter of the window
    const pinched = nextLoad(page)
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: fingers(40) })
    for (const apart of [60, 80, 100, 120, 140, 160])
      await touch.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: fingers(apart),
      })
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    const zoomed = await pinched
    expect(zoomed.end - zoomed.start).toBeGreaterThan(0.2 * DAY)
    expect(zoomed.end - zoomed.start).toBeLessThan(0.3 * DAY)
    await expect(page.locator('[data-test=reset]')).toBeVisible()

    // one finger to the right: further back in time, as wide as before
    const moved = nextLoad(page)
    const finger = (x: number) => [{ x, y, id: 1 }]
    await touch.send('Input.dispatchTouchEvent', {
      type: 'touchStart',
      touchPoints: finger(middle),
    })
    for (const shift of [20, 40, 60, 80])
      await touch.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: finger(middle + shift),
      })
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    const later = await moved
    expect(later.end).toBeLessThan(zoomed.end - 600)
    expect(later.end - later.start).toBeCloseTo(zoomed.end - zoomed.start, -2)

    const back = nextLoad(page)
    await page.locator('[data-test=reset]').tap()
    const whole = await back
    expect(whole.end - whole.start).toBe(DAY)
    expect(problems).toEqual([])
  })
})

test('the overview shows the last 24 hours', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/')
  const history = page.locator('[data-test=history]')
  await expect(history.getByRole('heading', { name: 'Verlauf', level: 2 })).toBeVisible()
  for (const kind of ['temperature', 'humidity', 'relays'])
    await expect(history.locator(`[data-test=chart-${kind}] canvas`)).toBeVisible()
  await expect(history.locator('[data-test=chart-weight]')).toHaveCount(0)
  expect(problems).toEqual([])
})
