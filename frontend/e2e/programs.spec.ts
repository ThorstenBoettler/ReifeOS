// SPDX-License-Identifier: GPL-3.0-only
/** The program editor: change, save, start (step 4.5), files to and from ReifeOS and Pi-Ager. */
import { readFileSync } from 'node:fs'

import { expect, test, type Download, type Locator, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

const CSV = [
  'modus,setpoint_humidity,setpoint_temperature,circulation_air_duration,circulation_air_period,exhaust_air_duration,exhaust_air_period,hours,comment',
  "4,93,20,10,60,,,24,'Angären'",
  ',85,16,,,,,72,',
  '',
].join('\n')

async function exportAs(page: Page, editor: Locator, entry: RegExp): Promise<Download> {
  await editor.getByRole('button', { name: 'Exportieren' }).click()
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('menuitem', { name: entry }).click(),
  ])
  return download
}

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
  await page.locator('[data-test=program-file]').setInputFiles({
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
  const download = await exportAs(page, editor, /^CSV für Pi-Ager/)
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

test('a ReifeOS file brings back everything', async ({ page }) => {
  const problems = complaints(page)
  const program = {
    name: 'Fenchelsalami 50/50',
    description: 'Kaliber 60\nStarterkultur T-SPX',
    phases: [
      {
        duration_hours: 24,
        mode: 4,
        temperature: 19.5,
        humidity: 93,
        circulation_duration_s: 605,
        circulation_period_s: 3600,
        exhaust_duration_s: 0,
        exhaust_period_s: 0,
        comment: 'Angären\nTür zu lassen',
      },
      {
        duration_hours: 72,
        mode: null,
        temperature: null,
        humidity: 85,
        circulation_duration_s: null,
        circulation_period_s: null,
        exhaust_duration_s: null,
        exhaust_period_s: null,
        comment: '',
      },
    ],
  }
  const { id } = await (await page.request.post('/api/programs', { data: program })).json()
  await page.goto(`/programs?id=${id}`)
  const editor = page.locator('[data-test=program-editor]')
  const name = editor.getByRole('textbox', { name: 'Name des Programms' })
  const download = await exportAs(page, editor, /^ReifeOS-Datei/)
  // a file name cannot hold the slash, the file itself keeps it
  expect(download.suggestedFilename()).toMatch(/^Fenchelsalami 50.50\.json$/)

  const file = {
    name: download.suggestedFilename(),
    mimeType: 'application/json',
    buffer: readFileSync(await download.path()),
  }
  await page.locator('[data-test=program-file]').setInputFiles(file)
  await expect(name).toHaveValue('Fenchelsalami 50/50 (importiert)')
  const copy = new URL(page.url()).searchParams.get('id')
  expect(copy).not.toBe(String(id))
  const stored = await (await page.request.get(`/api/programs/${copy}`)).json()
  expect(stored).toMatchObject({ ...program, name: 'Fenchelsalami 50/50 (importiert)' })

  // with the first one gone, its name is free again
  for (const old of [id, copy]) await page.request.delete(`/api/programs/${old}`)
  await page.reload()
  await page.locator('[data-test=program-file]').setInputFiles(file)
  await expect(name).toHaveValue('Fenchelsalami 50/50')
  await page.request.delete(`/api/programs/${new URL(page.url()).searchParams.get('id')}`)
  expect(problems).toEqual([])
})
