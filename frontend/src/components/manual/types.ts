// SPDX-License-Identifier: GPL-3.0-only
/** A chapter of the user manual as the build makes it (`scripts/manual.ts`). */
export interface Chapter {
  title: string
  /** Without the title; the headings start at `<h3>`, after the title of the page. */
  html: string
  /** The list of all chapters, only on the first page. */
  groups: ChapterGroup[]
}

export interface ChapterGroup {
  title: string
  chapters: ChapterEntry[]
}

export interface ChapterEntry {
  /** The path of its file without the ending: `nutzer/waagen`; the first page is ''. */
  slug: string
  title: string
}
