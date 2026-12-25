// SPDX-License-Identifier: GPL-3.0-only
/** The report of a curing run (0.3.0): find the run, save its PDF, also of one that runs. */
import { readFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
  await page.request.delete('/api/program-run')
})

async function report(page: Page, name: string): Promise<{ name: string; data: Buffer }> {
  const row = page.locator('[data-test=run]').filter({ hasText: name }).first()
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    row.getByRole('button').click(),
  ])
  return { name: download.suggestedFilename(), data: readFileSync(await download.path()) }
}

test('save the report of a finished run', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/programs')
  await page.getByRole('tab', { name: 'Reifeprotokolle' }).click()
  await expect(page).toHaveURL(/\/programs\?tab=reports$/)
  const row = page.locator('[data-test=run]').filter({ hasText: 'Salami vom Vormonat' })
  await expect(row).toContainText('fertig')
  await expect(row).toContainText('24 Tage')

  const short = await report(page, 'Salami vom Vormonat')
  expect(short.name).toMatch(/^Reifeprotokoll Salami vom Vormonat \d{4}-\d\d-\d\d\.pdf$/)
  expect(short.data.subarray(0, 5).toString()).toBe('%PDF-')
  expect(short.data.length).toBeGreaterThan(50_000)

  await page.getByRole('switch', { name: 'Jede einzelne Schaltung anhängen' }).click()
  const long = await report(page, 'Salami vom Vormonat')
  expect(long.data.length).toBeGreaterThan(short.data.length)

  // the language of the page is the language of the report
  await page.getByRole('radio', { name: 'English' }).click()
  const english = await report(page, 'Salami vom Vormonat')
  expect(english.name).toMatch(/^Curing report Salami vom Vormonat \d{4}-\d\d-\d\d\.pdf$/)
  expect(english.data.includes('/Lang (en)')).toBe(true)
  await page.getByRole('radio', { name: 'Deutsch' }).click()
  expect(problems).toEqual([])
})

test('a program that runs has a report so far', async ({ page }) => {
  await page.request.patch('/api/settings', { data: { climate: { mode: 3 } } })
  const created = await page.request.post('/api/programs', {
    data: { name: `Bericht ${Date.now()}`, phases: [{ duration_hours: 24, temperature: 15 }] },
  })
  const program = (await created.json()) as { id: number; name: string }
  await page.goto('/programs?tab=reports')
  await expect(page.locator('[data-test=run]').first()).toBeVisible()
  // the list notices the start by itself
  await page.request.post('/api/program-run', { data: { program_id: program.id } })
  const row = page.locator('[data-test=run]').filter({ hasText: program.name })
  await expect(row).toContainText('läuft')
  const pdf = await report(page, program.name)
  expect(pdf.data.subarray(0, 5).toString()).toBe('%PDF-')
  await page.request.delete('/api/program-run')
  await expect(row).toContainText('angehalten')
  await page.request.delete(`/api/programs/${program.id}`)
})
