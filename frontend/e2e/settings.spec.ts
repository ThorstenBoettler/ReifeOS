// SPDX-License-Identifier: GPL-3.0-only
/**
 * The "Fertig, wenn" of step 4.5 for the settings: every save says whether it worked, and
 * a changed setpoint can also go into the phase of the running program.
 */
import { expect, test } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
  await page.request.delete('/api/program-run')
  await page.request.patch('/api/settings', {
    data: { climate: { mode: 3, setpoint_temperature: 15, setpoint_humidity: 80 } },
  })
})

async function settings(page: import('@playwright/test').Page) {
  const answer = await page.request.get('/api/settings')
  return (await answer.json()) as { values: Record<string, Record<string, unknown>> }
}

test('saving the control settings says whether it worked', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/control')
  const bar = page.locator('[data-test=unsaved]')
  const temperature = page.getByRole('spinbutton', { name: 'Solltemperatur' })
  await expect(temperature).toHaveValue('15,0')
  await expect(bar).toHaveCount(0)

  await temperature.fill('16,5')
  await temperature.press('Tab')
  await page.getByRole('radio', { name: 'Kühlen mit Befeuchtung' }).click()
  await expect(bar).toContainText(
    'Nicht gespeichert: Betriebsart: Kühlen mit Befeuchtung und Solltemperatur von 15,0 °C auf 16,5 °C',
  )
  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('status')).toContainText('Gespeichert: Betriebsart')
  const climate = (await settings(page)).values.climate
  expect([climate.mode, climate.setpoint_temperature]).toEqual([1, 16.5])

  // the service refuses: the low limit above the high one
  const low = page.getByRole('spinbutton', { name: 'Temperatur Grenzwert tief' })
  await low.fill('50')
  await low.press('Tab')
  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('alert')).toContainText('monitoring')
  await expect(bar).toContainText('Nicht gespeichert: Temperatur Grenzwert tief')
  expect((await settings(page)).values.monitoring.temperature_low).toBe(0)

  await bar.getByRole('button', { name: 'Verwerfen' }).click()
  await expect(low).toHaveValue('0,0')
  await expect(bar).toHaveCount(0)
  expect(problems).toEqual([])
})

test('a setpoint also goes into the running phase', async ({ page }) => {
  const problems = complaints(page)
  const created = await page.request.post('/api/programs', {
    data: {
      name: 'Salami E2E',
      phases: [
        { duration_hours: 48, mode: 3, temperature: 18, humidity: 90 },
        { duration_hours: 72, temperature: 15, humidity: 80 },
      ],
    },
  })
  const program = (await created.json()) as { id: number }
  expect(
    (await page.request.post('/api/program-run', { data: { program_id: program.id } })).status(),
  ).toBe(201)

  await page.goto('/')
  await page.locator('.topbar').getByRole('button', { name: 'Sollwerte ändern' }).click()
  const dialog = page.getByRole('dialog', { name: 'Sollwerte ändern' })
  await expect(dialog.getByRole('spinbutton', { name: 'Temperatur' })).toHaveValue('18,0')
  await dialog.getByRole('button', { name: 'Temperatur erhöhen' }).click()
  await dialog.getByRole('button', { name: 'Temperatur erhöhen' }).click()
  await expect(dialog).toContainText('vorher 18,0')
  await expect(dialog).toContainText('„Salami E2E“ stellt diese Werte beim nächsten Phasenwechsel')
  await dialog.getByRole('switch').click()
  await dialog.getByRole('button', { name: 'Übernehmen' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('.cabinet')).toContainText('Soll 18,2 °C')

  const stored = await (await page.request.get(`/api/programs/${program.id}`)).json()
  expect(stored.phases[0].temperature).toBe(18.2)
  expect(stored.phases[1].temperature).toBe(15)
  await page.request.delete('/api/program-run')
  expect(problems).toEqual([])
})
