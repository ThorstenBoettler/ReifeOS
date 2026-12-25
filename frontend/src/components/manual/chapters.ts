// SPDX-License-Identifier: GPL-3.0-only
/**
 * The chapters of the user manual (`docs/handbuch/`, in English in `en/`); each one loads when
 * it is opened. A chapter has the same address in both languages.
 */
import type { NavigationGuardReturn, RouteLocationNormalized } from 'vue-router'

import { BUILT_IN, type Locale } from '@/i18n'

import type { Chapter } from './types'

export type ManualLanguage = (typeof BUILT_IN)[number]

const FOLDERS: Record<ManualLanguage, string> = {
  de: '../../../../docs/handbuch/',
  en: '../../../../docs/handbuch/en/',
}
const FIRST = 'README'

const files = import.meta.glob<Chapter>('../../../../docs/handbuch/**/*.md')
const loaded = new Map<string, Chapter>()

function pathOf(slug: string, language: ManualLanguage): string {
  return `${FOLDERS[language]}${slug || FIRST}.md`
}

/** The path of every chapter in the app, below `/manual/`; the first page is ''. */
export const SLUGS: readonly string[] = slugsIn('de')

export function slugsIn(language: ManualLanguage): string[] {
  const inEnglish = (path: string) => path.startsWith(FOLDERS.en)
  return Object.keys(files)
    .filter((path) => inEnglish(path) === (language === 'en'))
    .map((path) => path.slice(FOLDERS[language].length, -'.md'.length))
    .map((name) => (name === FIRST ? '' : name))
}

/** The manual for the language of the interface: English also for the uploaded languages. */
export function manualLanguage(locale: Locale): ManualLanguage {
  return locale === 'de' ? 'de' : 'en'
}

/** Loads a chapter; without one of this name there is nothing to load. */
export async function loadChapter(
  slug: string,
  language: ManualLanguage,
): Promise<Chapter | undefined> {
  const path = pathOf(slug, language)
  const load = SLUGS.includes(slug) ? files[path] : undefined
  if (load && !loaded.has(path)) loaded.set(path, await load())
  return loaded.get(path)
}

/** A chapter that is loaded already. */
export function chapterOf(slug: string, language: ManualLanguage): Chapter | undefined {
  return loaded.get(pathOf(slug, language))
}

/** The chapter in the address: `/manual/nutzer/waagen` is `nutzer/waagen`. */
export function slugOf(route: Pick<RouteLocationNormalized, 'params'>): string {
  return [route.params.chapter ?? []].flat().join('/')
}

/**
 * Before the page changes: the text is there then, and the router can go to a heading in it.
 * It loads both languages (a few kilobytes), so that a change of the language on the page
 * needs no loading. Without such a chapter, e.g. from an old bookmark, it goes to the first
 * page.
 */
export async function prepareChapter(to: RouteLocationNormalized): Promise<NavigationGuardReturn> {
  const slug = slugOf(to)
  const [chapter] = await Promise.all(
    [slug, ''].flatMap((name) => BUILT_IN.map((language) => loadChapter(name, language))),
  )
  return chapter ? true : '/manual'
}
