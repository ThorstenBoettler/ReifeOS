// SPDX-License-Identifier: GPL-3.0-only
/** The manual as the build makes it from `docs/handbuch/` (scripts/manual.ts). */
import { beforeAll, describe, expect, it } from 'vitest'

import { chapterOf, loadChapter, SLUGS, slugsIn, type ManualLanguage } from './chapters'
import type { Chapter } from './types'

describe('user manual in both languages', () => {
  it('has the same chapters in the same order', async () => {
    expect(slugsIn('en').sort()).toEqual(slugsIn('de').sort())
    await Promise.all([loadChapter('', 'de'), loadChapter('', 'en')])
    const order = (language: ManualLanguage) =>
      chapterOf('', language)?.groups.map(({ chapters }) => chapters.map(({ slug }) => slug))
    expect(order('en')).toEqual(order('de'))
  })

  it('has a picture and a heading in one when it has it in the other', async () => {
    const count = (chapter: Chapter | undefined, tag: string) =>
      chapter?.html.split(`<${tag}`).length
    for (const slug of SLUGS) {
      const [german, english] = [await loadChapter(slug, 'de'), await loadChapter(slug, 'en')]
      for (const tag of ['img', 'h3', 'h4', 'table', 'pre']) {
        expect(count(english, tag), `${slug}: <${tag}>`).toBe(count(german, tag))
      }
    }
  })
})

describe.each<{ language: ManualLanguage; groups: string[]; history: string }>([
  { language: 'de', groups: ['Für Nutzer', 'Für Admins'], history: 'Verlauf' },
  { language: 'en', groups: ['For users', 'For admins'], history: 'History' },
])('user manual in "$language"', ({ language, groups: titles, history }) => {
  const chapters = new Map<string, Chapter>()
  const pages = new Map<string, Document>()

  function links(slug: string): HTMLAnchorElement[] {
    return [...(pages.get(slug)?.querySelectorAll('a') ?? [])]
  }

  beforeAll(async () => {
    for (const slug of SLUGS) {
      const chapter = await loadChapter(slug, language)
      if (!chapter) throw new Error(`no chapter ${slug}`)
      chapters.set(slug, chapter)
      pages.set(slug, new DOMParser().parseFromString(chapter.html, 'text/html'))
    }
  })

  it('lists every chapter on its first page, for users and for admins', () => {
    const groups = chapters.get('')?.groups ?? []
    expect(groups.map((group) => group.title)).toEqual(titles)
    const listed = groups.flatMap((group) => group.chapters.map((chapter) => chapter.slug))
    expect([...listed].sort()).toEqual(SLUGS.filter((slug) => slug !== '').sort())
    for (const [n, folder] of ['nutzer/', 'admin/'].entries()) {
      expect(groups[n]?.chapters.every(({ slug }) => slug.startsWith(folder))).toBe(true)
    }
  })

  it('has only links that lead somewhere', () => {
    for (const slug of SLUGS) {
      for (const link of links(slug)) {
        const href = link.getAttribute('href') ?? ''
        const where = `${slug}: ${href}`
        if (href.startsWith('https://')) {
          // a window of its own: the app on the phone has no button back
          expect(link.getAttribute('target'), where).toBe('_blank')
          continue
        }
        const [path = '', anchor] = href.split('#')
        const other = path ? path.replace(/^\/manual\/?/, '') : slug
        expect(SLUGS, where).toContain(other)
        if (anchor !== undefined) {
          expect(pages.get(other)?.getElementById(anchor), where).toBeTruthy()
        }
      }
    }
  })

  it('leads to the repository for what is not in the manual', () => {
    expect(links('').map((link) => link.getAttribute('href'))).toContain(
      'https://github.com/ThorstenBoettler/ReifeOS/blob/main/README.md',
    )
  })

  it('has every picture with words for it and its size', () => {
    let count = 0
    for (const slug of SLUGS) {
      for (const picture of pages.get(slug)?.querySelectorAll('img') ?? []) {
        count += 1
        const where = `${slug}: ${picture.getAttribute('src')}`
        expect(picture.getAttribute('src'), where).toMatch(/\.webp$/)
        expect(picture.getAttribute('alt'), where).not.toBe('')
        expect(Number(picture.getAttribute('width')), where).toBeGreaterThan(100)
        expect(Number(picture.getAttribute('height')), where).toBeGreaterThan(100)
        // the display speaks only German
        if (language === 'en' && !picture.src.endsWith('/display.webp')) {
          expect(picture.getAttribute('src'), where).toContain('/en/bilder/')
        }
      }
    }
    expect(count).toBeGreaterThan(20)
  })

  it('has the title apart from the text and no heading of the page itself', () => {
    expect(chapters.get('nutzer/verlauf')?.title).toBe(history)
    for (const slug of SLUGS) {
      expect(pages.get(slug)?.querySelector('h1, h2'), slug).toBeNull()
    }
  })
})
