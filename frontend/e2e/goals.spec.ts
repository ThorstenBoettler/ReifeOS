// SPDX-License-Identifier: GPL-3.0-only
/**
 * Target weights (0.19.0) against the real service: the two pieces hang since the made-up
 * history begins (e2e/seed-history.py), 30 days ago. Scale 2, since admin.spec.ts tares the
 * other one.
 */
import { expect, test } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test('enter a target weight, see the date, remove it', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/scales')
  const card = page.locator('[data-test=scale-2]')
  await card.getByRole('button', { name: 'Zielgewicht eingeben' }).click()

  const dialog = page.getByRole('dialog', { name: 'Zielgewicht für Waage 2' })
  await expect(dialog).toContainText('erkannt aus dem Gewichtsverlauf')
  // 2500 g are left of a piece that lost 22 % in 30 days
  const start = dialog.getByRole('spinbutton', { name: 'Startgewicht' })
  await expect(start).toHaveValue(/^3[12]\d\d$/)
  await dialog.getByRole('spinbutton', { name: 'Verlust' }).fill('32')
  await dialog.getByRole('spinbutton', { name: 'Zielgewicht' }).click()
  await expect(dialog.getByRole('spinbutton', { name: 'Zielgewicht' })).toHaveValue(/^21\d\d$/)
  await dialog.getByRole('button', { name: 'Speichern' }).click()
  await expect(dialog).toBeHidden()

  await expect(card.locator('[data-test=goal-target]')).toContainText('(32 %)')
  await expect(card.locator('[data-test=goal-outlook]')).toContainText(/Ziel erreicht etwa am \d/)
  await expect(card.locator('[data-test=goal-span]')).toContainText('Wahrscheinlich zwischen')
  await expect(card.locator('[data-test=goal-chart] canvas')).toBeVisible()

  // on the overview, wide and on the phone
  await page.goto('/')
  const goal = page.locator('[data-test=goal-2]:visible')
  await expect(goal).toContainText('% leichter')
  await expect(goal.locator('[data-test=goal-outlook]')).toContainText('Ziel erreicht etwa am')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(goal).toHaveCount(1)
  await expect(goal).toContainText('% leichter')
  await expect(page.locator('.list [data-test=scale-2]')).toHaveCount(0)
  await expect(page.locator('.list [data-test=scale-1]')).toBeVisible()

  await goal.click()
  await expect(page).toHaveURL(/\/scales$/)
  await card.getByRole('button', { name: 'Zielgewicht ändern' }).click()
  await dialog.getByRole('button', { name: 'Zielgewicht entfernen' }).click()
  await expect(dialog).toBeHidden()
  await expect(card.locator('[data-test=goal-outlook]')).toHaveCount(0)
  expect(problems).toEqual([])
})
