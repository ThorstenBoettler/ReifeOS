// SPDX-License-Identifier: GPL-3.0-only
/**
 * A language of one's own (0.21.0): the template goes out as a file, comes back translated,
 * and the page and what the service says are in that language.
 */
import { readFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

interface LanguageFile {
  language: string
  name: string
  texts: { id: string; de: string; en: string; translation: string }[]
}

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

test.afterEach(async ({ page }) => {
  // the other tests find German and English only
  await page.request.patch('/api/settings', { data: { system: { language: 'de' } } })
  await page.request.delete('/api/languages/fr')
})

async function download(page: Page, button: string): Promise<LanguageFile> {
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.locator(`[data-test=${button}]`).click(),
  ])
  expect(file.suggestedFilename()).toMatch(/^reifeos-fr(-rest)?\.json$/)
  return JSON.parse(readFileSync(await file.path(), 'utf-8')) as LanguageFile
}

async function upload(page: Page, content: LanguageFile): Promise<void> {
  await page.locator('[data-test=language-picker]').setInputFiles({
    name: 'reifeos-fr.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(content)),
  })
}

/** Texts of the interface and of the service, by the German one. */
const FRENCH: Record<string, string> = {
  System: 'Système',
  Übersicht: "Vue d'ensemble",
  'Weitere Sprachen': 'Autres langues',
  'Das aktuelle Passwort stimmt nicht.': "Le mot de passe actuel n'est pas correct.",
  '{translated} von {total} Texten sind übersetzt, die anderen erscheinen auf Englisch.':
    '{translated} textes sur {total} sont traduits.',
  '„{name}“ ist die Systemsprache. Bitte dort erst eine andere wählen.':
    '{name} est la langue du système.',
}

test('from the template to a page in French and back', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/system')
  await page.getByRole('combobox', { name: 'Neue Sprache' }).selectOption('fr')
  const file = await download(page, 'language-template')
  expect(file).toMatchObject({ language: 'fr', name: 'Français' })
  expect(file.texts.length).toBeGreaterThan(1800)

  for (const text of file.texts) text.translation = FRENCH[text.de] ?? ''
  // one without its placeholder
  const broken = file.texts.find((text) => text.de.includes('{phases}'))!
  broken.translation = 'Phase'
  await upload(page, file)
  await expect(page.getByText('„Français“ ist gespeichert.')).toBeVisible()
  const wrong = page.locator('[data-test=language-broken]')
  await expect(wrong).toContainText('Eine Übersetzung geht so nicht')
  await expect(wrong).toContainText('Der Platzhalter')

  // everybody can choose it now; the page is loaded again
  await page.locator('nav.side').getByRole('radio', { name: 'Français' }).click()
  await expect(page.getByRole('heading', { name: 'Autres langues' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr')
  await expect(page.locator('nav.side')).toContainText("Vue d'ensemble")
  await expect(page.locator('[data-test=languages]')).toContainText('sont traduits.')
  // what is missing is in English
  await expect(page.getByRole('heading', { name: 'Restore a backup' })).toBeVisible()

  // the system language as well, which cannot be deleted then
  await page.locator('[data-test=system-language]').getByRole('radio', { name: 'Français' }).click()
  await expect(page.getByText('Notifications are in “Français” from now on')).toBeVisible()
  await page.locator('[data-test=language-delete-fr]').click()
  const dialog = page.getByRole('alertdialog')
  await dialog.getByRole('button', { name: 'Delete' }).click()
  await expect(dialog.getByRole('alert')).toHaveText('Français est la langue du système.')
  await dialog.getByRole('button', { name: 'Cancel' }).click()

  // go on with the rest; the page shows the new text at once
  const rest = await download(page, 'language-missing-fr')
  expect(rest.texts.length).toBeLessThan(file.texts.length)
  rest.texts = rest.texts.filter((text) => text.de === 'Backup einspielen')
  rest.texts.forEach((text) => (text.translation = 'Restaurer une sauvegarde'))
  await upload(page, rest)
  await expect(page.getByRole('heading', { name: 'Restaurer une sauvegarde' })).toBeVisible()

  // deleted: the page is in the language of the browser again
  await page.locator('[data-test=system-language]').getByRole('radio', { name: 'Deutsch' }).click()
  await page.locator('[data-test=language-delete-fr]').click()
  await dialog.getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByRole('heading', { name: 'Weitere Sprachen' })).toBeVisible()
  await expect(page.getByText('„Français“ ist gelöscht.')).toBeVisible()
  await expect(page.locator('[data-test=languages]')).toHaveCount(0)
  expect(problems).toEqual([])
})

test('a file that is none is refused', async ({ page }) => {
  await page.goto('/settings/system')
  await page.locator('[data-test=language-picker]').setInputFiles({
    name: 'programm.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{"format": "reifeos-programme"}'),
  })
  await expect(page.getByText('Das ist keine Sprachdatei von ReifeOS.')).toBeVisible()
  await expect(page.locator('[data-test=languages]')).toHaveCount(0)
})
