// SPDX-License-Identifier: GPL-3.0-only
/** The chapters of the user manual (`docs/handbuch/`); each one loads when it is opened. */
import type { NavigationGuardReturn, RouteLocationNormalized } from 'vue-router'

import type { Chapter } from './types'

const FOLDER = '../../../../docs/handbuch/'
const FIRST = 'README'

const files = import.meta.glob<Chapter>('../../../../docs/handbuch/**/*.md')
const loaded = new Map<string, Chapter>()

/** The path of every chapter in the app, below `/manual/`; the first page is ''. */
export const SLUGS: readonly string[] = Object.keys(files).map((path) => {
  const name = path.slice(FOLDER.length, -'.md'.length)
  return name === FIRST ? '' : name
})

/** Loads a chapter; without one of this name there is nothing to load. */
export async function loadChapter(slug: string): Promise<Chapter | undefined> {
  const load = SLUGS.includes(slug) ? files[`${FOLDER}${slug || FIRST}.md`] : undefined
  if (load && !loaded.has(slug)) loaded.set(slug, await load())
  return loaded.get(slug)
}

/** A chapter that is loaded already. */
export function chapterOf(slug: string): Chapter | undefined {
  return loaded.get(slug)
}

/** The chapter in the address: `/manual/nutzer/waagen` is `nutzer/waagen`. */
export function slugOf(route: Pick<RouteLocationNormalized, 'params'>): string {
  return [route.params.chapter ?? []].flat().join('/')
}

/**
 * Before the page changes: the text is there then, and the router can go to a heading in it.
 * Without such a chapter, e.g. from an old bookmark, it goes to the first page.
 */
export async function prepareChapter(to: RouteLocationNormalized): Promise<NavigationGuardReturn> {
  const [chapter] = await Promise.all([loadChapter(slugOf(to)), loadChapter('')])
  return chapter ? true : '/manual'
}
