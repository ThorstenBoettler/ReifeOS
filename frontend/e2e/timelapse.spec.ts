// SPDX-License-Identifier: GPL-3.0-only
/**
 * Timelapse (0.5.0): record one with the simulator's webcam, watch one, and make the video
 * of it in the browser, with and without the encoder that browsers only show over HTTPS.
 */
import { readFile } from 'node:fs/promises'

import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test('record a timelapse: light on, picture, light off', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/webcam')
  await page.getByRole('tab', { name: 'Timelapse' }).click()
  await expect(page).toHaveURL(/tab=timelapse/)

  await page.getByLabel('Ein Bild').selectOption('alle 30 Minuten')
  await expect(page.locator('[data-test=timelapse-estimate]')).toContainText('1.344 Bilder')

  await page.getByLabel('Name').fill('Coppa')
  await page.getByRole('button', { name: 'Aufnahme starten' }).click()
  const recording = page.locator('[data-test=recording]')
  await expect(recording).toContainText('Nimmt gerade ein Bild auf')
  const lit = await page.request.get('/api/status')
  expect(await lit.json()).toMatchObject({ camera_light: true, relays: { light: true } })
  await expect(recording).toContainText('1 Bild,')
  await expect(recording).toContainText('nächstes ')
  const dark = await page.request.get('/api/status')
  expect(await dark.json()).toMatchObject({ camera_light: false })

  // still the same after a reload: the service has it, not the browser
  await page.reload()
  await expect(recording).toContainText('Coppa')
  await expect(page.getByLabel('Ein Bild')).toHaveValue('30')
  await page.locator('[data-test=recording-stop]').click()
  await page.locator('[data-test=stop-recording-confirm]').click()
  await expect(recording).toBeHidden()

  const first = page.locator('[data-test=timelapse]').first()
  await expect(first).toContainText('Coppa')
  await first.getByRole('button', { name: '„Coppa“ löschen' }).click()
  await page.locator('[data-test=delete-timelapse-confirm]').click()
  await expect(page.locator('[data-test=timelapse]')).toHaveCount(1)
  expect(problems).toEqual([])
})

/** Makes the video of the seeded timelapse and saves it. */
async function makeVideo(page: Page): Promise<{ name: string; data: Buffer; seconds: number }> {
  await page.goto('/webcam?tab=timelapse')
  await page.getByRole('button', { name: '„Salami vom Vormonat“ ansehen' }).click()
  await expect(page.locator('[data-test=where]')).toContainText('Bild 48 von 48')
  await page.getByRole('radio', { name: 'schnell' }).click()
  await page.locator('[data-test=video-make]').click()
  const video = page.locator('[data-test=video]')
  await expect(video).toBeVisible({ timeout: 20_000 })
  // it plays: the browser could read what it has made
  await expect
    .poll(() => video.evaluate((element: HTMLVideoElement) => element.currentTime))
    .toBeGreaterThan(0.2)
  // a recording may only know its length at its end
  const seconds = await video.evaluate(async (element: HTMLVideoElement) => {
    if (!element.ended) await new Promise((resolve) => (element.onended = resolve))
    return element.currentTime
  })
  const size = await video.evaluate((element: HTMLVideoElement) => [
    element.videoWidth,
    element.videoHeight,
  ])
  expect(size).toEqual([160, 120])
  const download = page.waitForEvent('download')
  await page.locator('[data-test=video-save]').click()
  const file = await download
  return { name: file.suggestedFilename(), data: await readFile(await file.path()), seconds }
}

test('watch a timelapse and make a video of it', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/webcam?tab=timelapse')
  await page.getByRole('button', { name: '„Salami vom Vormonat“ ansehen' }).click()
  const where = page.locator('[data-test=where]')
  await expect(where).toContainText('Tag 2, ')
  await page.locator('[data-test=slider]').fill('0')
  await expect(where).toContainText('Tag 1, ')
  await expect(where).toContainText('Bild 1 von 48')
  await page.locator('[data-test=play]').click()
  await expect(where).toContainText('Bild 48 von 48')

  const { name, data, seconds } = await makeVideo(page)
  expect(name).toMatch(/^Timelapse Salami vom Vormonat \d{4}-\d\d-\d\d\.mp4$/)
  expect(data.subarray(4, 8).toString()).toBe('ftyp')
  // 47 pictures, one is gone from the card, and the last one for 1.5 seconds
  expect(seconds).toBeCloseTo(47 / 30 + 1.5, 1)
  expect(problems).toEqual([])
})

test('a video without the encoder, as over plain HTTP', async ({ page }) => {
  const problems = complaints(page)
  await page.addInitScript(() => Reflect.deleteProperty(globalThis, 'VideoEncoder'))
  await page.goto('/webcam?tab=timelapse')
  const { name, data, seconds } = await makeVideo(page)
  expect(name).toMatch(/\.(mp4|webm)$/)
  expect(data.length).toBeGreaterThan(1_000)
  // recorded in real time: a busy computer may take a little longer
  expect(seconds).toBeGreaterThan(2.9)
  expect(seconds).toBeLessThan(5)
  expect(problems).toEqual([])
})
