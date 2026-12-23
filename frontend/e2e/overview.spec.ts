// SPDX-License-Identifier: GPL-3.0-only
/**
 * The "Fertig, wenn" of step 4.3: the overview as in the mockup, kept up to date over the
 * WebSocket. Runs against the real service with the simulator (one probe, two scales and
 * the outside sensor, e2e/serve.mjs).
 */
import { expect, test, type WebSocketRoute } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test('the cabinet with live values, stop and start', async ({ page }) => {
  const problems = complaints(page)
  await page.request.patch('/api/settings', {
    // no wait before the compressor, so that the cooling switches at once
    data: {
      climate: { mode: 0, setpoint_temperature: 30, setpoint_humidity: 75, compressor_delay_s: 0 },
    },
  })
  await page.goto('/')

  const bar = page.locator('.topbar')
  const cabinet = page.locator('.cabinet')
  await expect(bar.getByRole('status')).toHaveText('Regelung läuft')
  await expect(bar.locator('[data-test=mode]')).toHaveText('Kühlen')
  await expect(cabinet.locator('[data-test=temperature]')).toHaveText(/^\s*\d+,\d\s*°C\s*$/)
  await expect(cabinet).toContainText('Soll 30,0 °C')
  await expect(cabinet.locator('[data-test=scale-1]')).toContainText(/\d g/)
  await expect(cabinet.locator('[data-test=scale-2]')).toContainText(/\d g/)
  await expect(cabinet.locator('[data-test=probe-1]')).toContainText('°C')
  // the measured values below the meat stand in one row
  const tops = await cabinet
    .locator('.tag')
    .evaluateAll((tags) => tags.map((tag) => Math.round(tag.getBoundingClientRect().top)))
  expect(tops).toHaveLength(3)
  expect(new Set(tops).size).toBe(1)
  await expect(page.locator('[data-test=outside]').first()).toContainText('Außenfühler')

  // a new setpoint arrives over the WebSocket, without reloading the page
  await page.request.patch('/api/settings', {
    data: { climate: { mode: 1, setpoint_temperature: 12 } },
  })
  await expect(cabinet).toContainText('Soll 12,0 °C')
  await expect(bar.locator('[data-test=mode]')).toHaveText('Kühlen + Befeuchten')
  // the control decides with the next measurement, every 10 seconds
  await expect(cabinet.locator('[data-test=relay-cooling]')).toHaveClass(/\bon\b/, {
    timeout: 20_000,
  })

  // stopping asks first; the status line follows the service
  await bar.getByRole('button', { name: 'Anhalten' }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Regelung anhalten?' })
  await dialog.getByRole('button', { name: 'Abbrechen' }).click()
  await expect(dialog).toBeHidden()
  await expect(bar.getByRole('status')).toHaveText('Regelung läuft')

  await bar.getByRole('button', { name: 'Anhalten' }).click()
  await dialog.getByRole('button', { name: 'Anhalten' }).click()
  await expect(bar.getByRole('status')).toHaveText('Angehalten')
  await expect(cabinet.locator('.chip.on')).toHaveCount(0)

  await bar.getByRole('button', { name: 'Starten' }).click()
  await expect(bar.getByRole('status')).toHaveText('Regelung läuft')
  expect(problems).toEqual([])
})

test('on the phone: values, relays as tiles, scales as a list', async ({ page }) => {
  const problems = complaints(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')

  await expect(page.locator('.cabinet')).toBeHidden()
  const main = page.locator('main')
  await expect(main.getByRole('status').first()).toHaveText('Regelung läuft')
  await expect(main.getByRole('button', { name: 'Anhalten' })).toBeVisible()
  await expect(main.locator('.readout [data-test=temperature]')).toHaveText(/\d+,\d/)
  await expect(main.locator('[data-test^=tile-]')).toHaveCount(8)
  await expect(main.locator('[data-test=tile-cooling]')).toContainText('Kühlung')
  await expect(main.locator('.list [data-test=scale-2]')).toContainText(/\d g/)
  await expect(main.locator('[data-test=program-card]')).toContainText(
    'Gerade läuft kein Reifeprogramm.',
  )
  expect(problems).toEqual([])
})

test('says so when the connection is gone and connects again by itself', async ({ page }) => {
  const problems = complaints(page)
  const sockets: WebSocketRoute[] = []
  await page.routeWebSocket(/\/api\/live$/, (socket) => {
    sockets.push(socket)
    socket.connectToServer()
  })
  await page.goto('/')
  const state = page.locator('.topbar').getByRole('status')
  await expect(state).toHaveText('Regelung läuft')

  // as when the service restarts
  await sockets[0].close({ code: 1012, reason: 'restart' })
  await expect(page.getByText('Keine Verbindung zum Pi')).toBeVisible()
  await expect(state).toHaveText('Keine Verbindung')

  await expect(state).toHaveText('Regelung läuft')
  await expect(page.getByText('Keine Verbindung zum Pi')).toBeHidden()
  expect(sockets).toHaveLength(2)
  expect(problems).toEqual([])
})
