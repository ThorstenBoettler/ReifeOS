// SPDX-License-Identifier: GPL-3.0-only
/** The "Fertig, wenn" of step 4.5 for the program editor: change, save, start, CSV. */
import { readFileSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

const CSV = [
  'modus,setpoint_humidity,setpoint_temperature,circulation_air_duration,circulation_air_period,exhaust_air_duration,exhaust_air_period,hours,comment',
  "4,93,20,10,60,,,24,'Angären'",
  ',85,16,,,,,72,',
  '',
].join('\n')

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
  await page.request.delete('/api/program-run')
  // a program needs control settings to run
  await page.request.patch('/api/settings', { data: { climate: { mode: 3 } } })
})

test('import, change, save, export and start a program', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/programs')
  await page.locator('[data-test=csv-file]').setInputFiles({
    name: 'Coppa E2E.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(CSV),
  })
  await expect(page).toHaveURL(/\/programs\?id=\d+$/)
  const editor = page.locator('[data-test=program-editor]')
  await expect(editor.getByRole('textbox', { name: 'Name des Programms' })).toHaveValue('Coppa E2E')
  await expect(editor.locator('[data-test=phase-1]')).toContainText('Angären')
  await expect(editor.locator('[data-test=phase-2]')).toContainText('3 Tage')

  // change the second phase
  await editor
    .locator('[data-test=phase-2]')
    .getByRole('button', { name: 'Phase 2', exact: true })
    .click()
  const humidity = editor.getByRole('spinbutton', { name: 'Luftfeuchte' })
  await humidity.fill('82')
  await humidity.press('Tab')
  const bar = page.locator('[data-test=unsaved]')
  await expect(bar).toContainText('Nicht gespeichert: Phase 2, Luftfeuchte von 85 % auf 82 %')

  // leaving asks first; staying keeps the change
  await page
    .getByRole('navigation', { name: 'Seiten' })
    .getByRole('link', { name: 'Verlauf' })
    .click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Bleiben' }).click()
  await expect(page).toHaveURL(/\/programs/)

  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('status')).toHaveText(
    'Gespeichert: Phase 2, Luftfeuchte von 85 % auf 82 %.',
  )
  const id = new URL(page.url()).searchParams.get('id')
  const stored = await (await page.request.get(`/api/programs/${id}`)).json()
  expect(stored.phases.map((phase: { humidity: number }) => phase.humidity)).toEqual([93, 82])

  // export: the same file as Pi-Ager writes, with the change
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    editor.getByRole('button', { name: 'Als CSV exportieren' }).click(),
  ])
  expect(download.suggestedFilename()).toBe('Coppa E2E.csv')
  expect(readFileSync(await download.path(), 'utf8')).toBe(CSV.replace(',85,16', ',82,16'))

  // start from the second phase
  await editor.getByRole('button', { name: 'Starten' }).click()
  const dialog = page.getByRole('dialog', { name: '„Coppa E2E“ starten' })
  await dialog.getByRole('combobox', { name: 'Ab Phase' }).selectOption('2')
  await dialog.getByRole('button', { name: 'Jetzt starten' }).click()
  await expect(editor.locator('[data-test=run-note]')).toContainText('gerade in Phase 2')
  await expect(page.locator('.list .active')).toContainText('läuft')
  const run = await (await page.request.get('/api/program-run')).json()
  expect([run.program_name, run.phase]).toEqual(['Coppa E2E', 2])
  await page.request.delete('/api/program-run')
  expect(problems).toEqual([])
})
