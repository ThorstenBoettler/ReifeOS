// SPDX-License-Identifier: GPL-3.0-only
/**
 * The languages there are: German and English, whose texts are part of the interface, and
 * what an admin has uploaded (page "System"), whose texts come from the service.
 */
import { defineStore } from 'pinia'
import { computed, shallowRef } from 'vue'
import type { Composer } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { announceLocale, currentLocale, isBuiltIn, type Locale, type Messages } from '@/i18n'
import de from '@/locales/de'
import { toMessages } from '@/locales/texts'

export type UploadedLanguage = components['schemas']['LanguageOut']

export interface Language {
  code: Locale
  /** In the language itself. */
  name: string
}

const BUILT_IN: Language[] = [
  { code: 'de', name: 'Deutsch' },
  { code: 'en', name: 'English' },
]

type I18n = Pick<Composer, 'locale' | 'setLocaleMessage'>

export const useLanguagesStore = defineStore('languages', () => {
  const uploaded = shallowRef<UploadedLanguage[]>([])
  const all = computed<Language[]>(() => [...BUILT_IN, ...uploaded.value])
  const wanted = () => currentLocale(all.value.map((language) => language.code))

  async function show(locale: Locale, i18n: I18n): Promise<void> {
    if (!isBuiltIn(locale)) {
      const params = { path: { code: locale } }
      const texts = unwrap(await api.GET('/api/languages/{code}/interface', { params }))
      i18n.setLocaleMessage(locale, toMessages(texts, de) as Messages)
    }
    i18n.locale.value = locale
  }

  /**
   * When the page opens: ask the service which languages there are, and show the page in the
   * one this browser wants. Without an answer it stays with German or English.
   */
  async function load(i18n: I18n): Promise<void> {
    try {
      uploaded.value = unwrap(await api.GET('/api/languages'))
      await show(wanted(), i18n)
    } finally {
      announceLocale(i18n.locale.value)
    }
  }

  /** After a language was uploaded or deleted. The page keeps its language if it is still there. */
  async function refresh(i18n: I18n): Promise<void> {
    uploaded.value = unwrap(await api.GET('/api/languages'))
    const locale = i18n.locale.value
    if (isBuiltIn(locale)) return
    await show(uploaded.value.some(({ code }) => code === locale) ? locale : wanted(), i18n)
    announceLocale(i18n.locale.value)
  }

  return { uploaded, all, load, refresh }
})
