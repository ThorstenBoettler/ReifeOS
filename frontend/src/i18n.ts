// SPDX-License-Identifier: GPL-3.0-only
/**
 * German and English, the two languages Pi-Ager has too (its gettext files de_DE, en_GB), and
 * those an admin has uploaded (`stores/languages.ts`).
 */
import { createI18n } from 'vue-i18n'

import de from '@/locales/de'
import en from '@/locales/en'

export type Messages = typeof de
export const BUILT_IN = ['de', 'en'] as const
/** `de`, `en` or the code of an uploaded language, e.g. `fr` or `pt-BR`. */
export type Locale = string
const STORED = 'reifeos.locale'
/** Tells the service the language of the page (backend: reifeos/api/page_language.py). */
const COOKIE = 'reifeos_language'

/** The stored choice, else the browser's first language we have, else German. */
export function pickLocale(
  stored: string | null,
  languages: readonly string[],
  available: readonly Locale[] = BUILT_IN,
): Locale {
  const wanted = [stored, ...languages].filter((tag): tag is string => Boolean(tag))
  const base = (tag: string) => tag.toLowerCase().split('-')[0]
  for (const tag of wanted) {
    const found =
      available.find((locale) => locale.toLowerCase() === tag.toLowerCase()) ??
      available.find((locale) => base(locale) === base(tag))
    if (found) return found
  }
  return 'de'
}

export function makeI18n(locale: Locale = currentLocale()) {
  return createI18n<[Messages], Locale, false>({
    legacy: false,
    locale,
    // what an uploaded language lacks
    fallbackLocale: 'en',
    messages: { de, en },
  })
}

/** Sets the page's language, for screen readers and for the texts of the service. */
export function announceLocale(locale: Locale): void {
  document.documentElement.lang = locale
  document.cookie = `${COOKIE}=${locale}; path=/; max-age=31536000; samesite=lax`
}

/** Remembers the choice in this browser. */
export function storeLocale(locale: Locale): void {
  try {
    localStorage.setItem(STORED, locale)
  } catch {
    // private mode of some browsers: the choice lasts until the page is reloaded
  }
  announceLocale(locale)
}

export function isBuiltIn(locale: Locale): boolean {
  return (BUILT_IN as readonly Locale[]).includes(locale)
}

export function currentLocale(available: readonly Locale[] = BUILT_IN): Locale {
  let stored: string | null = null
  try {
    stored = localStorage.getItem(STORED)
  } catch {
    // private mode of some browsers
  }
  return pickLocale(stored, navigator.languages ?? [navigator.language], available)
}
