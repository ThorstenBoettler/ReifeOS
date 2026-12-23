// SPDX-License-Identifier: GPL-3.0-only
/**
 * The setup assistant of step 5.1 in a real browser, on a phone. The simulator has no
 * system helper and no hotspot; their answers are stand-ins here (page.route).
 */
import { devices, expect, test } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.use({ ...devices['Pixel 7'] })

const SETUP_HOTSPOT = {
  wifi: {
    device: 'wlan0',
    state: 'connected',
    connection: 'reifeos-setup',
    ssid: 'ReifeOS-Einrichtung',
    signal: null,
    addresses: ['10.42.0.1/24'],
    country: 'DE',
  },
  hotspot: { configured: false, active: true, ssid: null, address: '10.42.0.1', open: true },
  ethernet: [],
  saved: [],
  last_change: null,
}

test('emergency hotspot, WLAN, address', async ({ page }) => {
  const problems = complaints(page)
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
  const sent: Record<string, unknown> = {}
  await page.route('**/api/system/network', (route) => route.fulfill({ json: SETUP_HOTSPOT }))
  await page.route('**/api/system/network/scan', (route) =>
    route.fulfill({
      json: [
        { ssid: 'Keller', signal: 41, channel: 1, security: 'WPA2', in_use: false },
        { ssid: 'Werkstatt', signal: 78, channel: 6, security: 'WPA2', in_use: false },
        { ssid: 'Nachbar 5G', signal: 22, channel: 36, security: 'WPA3', in_use: false },
      ],
    }),
  )
  await page.route('**/api/system/network/hotspot', (route) => {
    sent.hotspot = route.request().postDataJSON()
    return route.fulfill({ json: { ssid: 'Reifeschrank-Notfall', active: false } })
  })
  await page.route('**/api/system/network/wifi', (route) => {
    sent.wifi = route.request().postDataJSON()
    return route.fulfill({ status: 202, json: { switching: true, address: null } })
  })

  await page.goto('/setup')
  await expect(page.getByRole('heading', { name: 'Notfall-Hotspot' })).toBeVisible()
  await page.getByLabel('Name').fill('Reifeschrank-Notfall')
  await page.getByLabel('Passwort').fill('Notfall123')
  await page.getByRole('button', { name: 'Speichern und weiter' }).click()

  await expect(page.getByRole('heading', { name: 'WLAN' })).toBeVisible()
  await page.getByRole('button', { name: 'Werkstatt' }).click()
  await page.getByLabel('Passwort für „Werkstatt“').fill('Werkstatt-WLAN')
  await page.getByRole('button', { name: 'Verbinden' }).click()

  await expect(page.getByRole('heading', { name: 'Fast fertig' })).toBeVisible()
  await expect(page.locator('[data-test=setup-address]')).toHaveText(/^http:\/\/.+:8080$/)
  expect(sent).toEqual({
    hotspot: { ssid: 'Reifeschrank-Notfall', password: 'Notfall123' },
    wifi: { ssid: 'Werkstatt', password: 'Werkstatt-WLAN', country: 'DE', hidden: false },
  })
  expect(problems).toEqual([])
})
