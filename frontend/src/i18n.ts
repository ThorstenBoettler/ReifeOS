// SPDX-License-Identifier: GPL-3.0-only
/** German and English, the two languages Pi-Ager has too (its gettext files de_DE, en_GB). */
import { createI18n } from 'vue-i18n'

import de from '@/locales/de'
import en from '@/locales/en'

export type Messages = typeof de
export const LOCALES = ['de', 'en'] as const
export type Locale = (typeof LOCALES)[number]
const STORED = 'reifeos.locale'

/** The stored choice, else the browser's first language we have, else German. */
export function pickLocale(stored: string | null, languages: readonly string[]): Locale {
  const wanted = [stored, ...languages].filter((tag): tag is string => Boolean(tag))
  for (const tag of wanted) {
    const base = tag.toLowerCase().split('-')[0]
    const found = LOCALES.find((locale) => locale === base)
    if (found) return found
  }
  return 'de'
}

export function makeI18n(locale: Locale = currentLocale()) {
  return createI18n<[Messages], Locale, false>({
    legacy: false,
    locale,
    fallbackLocale: 'de',
    messages: { de, en },
  })
}

/** Remembers the choice in this browser and sets the page's language for screen readers. */
export function storeLocale(locale: Locale): void {
  try {
    localStorage.setItem(STORED, locale)
  } catch {
    // private mode of some browsers: the choice lasts until the page is reloaded
  }
  document.documentElement.lang = locale
}

export function isLocale(value: unknown): value is Locale {
  return LOCALES.includes(value as Locale)
}

function currentLocale(): Locale {
  let stored: string | null = null
  try {
    stored = localStorage.getItem(STORED)
  } catch {
    // private mode of some browsers
  }
  return pickLocale(stored, navigator.languages ?? [navigator.language])
}
