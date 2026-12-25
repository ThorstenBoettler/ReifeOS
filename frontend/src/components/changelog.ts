// SPDX-License-Identifier: GPL-3.0-only
/**
 * The changelog (`CHANGELOG.md` in the repository, `CHANGELOG.en.md` in English) for the page
 * "Was ist neu". It is bundled when the interface is built; this reads the little Markdown it
 * uses: headings, lists, paragraphs, `code` and **bold**. No HTML is taken from the file.
 */

export interface Span {
  text: string
  code?: boolean
  bold?: boolean
}

export type Block =
  | { kind: 'title' | 'version' | 'section'; text: string }
  | { kind: 'paragraph'; spans: Span[] }
  | { kind: 'list'; items: Span[][] }

/** `code` and **bold** in a line; everything else is text. */
export function spans(line: string): Span[] {
  const found: Span[] = []
  const pattern = /`([^`]+)`|\*\*([^*]+)\*\*/g
  let last = 0
  for (const match of line.matchAll(pattern)) {
    if (match.index > last) found.push({ text: line.slice(last, match.index) })
    if (match[1] !== undefined) found.push({ text: match[1], code: true })
    else found.push({ text: match[2] ?? '', bold: true })
    last = match.index + match[0].length
  }
  if (last < line.length) found.push({ text: line.slice(last) })
  return found
}

/**
 * The heading of a version with its date as the reader's language writes it: both files say
 * `0.11.1 (25.12.2026)`. `date` formats a time in seconds (`useFormat`).
 */
export function versionHeading(text: string, date: (seconds: number) => string): string {
  return text.replace(/\((\d{2})\.(\d{2})\.(\d{4})\)$/, (_, day, month, year) => {
    const midnight = new Date(Number(year), Number(month) - 1, Number(day))
    return `(${date(midnight.getTime() / 1000)})`
  })
}

export function parseChangelog(markdown: string): Block[] {
  const blocks: Block[] = []
  let paragraph: string[] = []
  let items: string[] = []

  function flush(): void {
    if (paragraph.length) blocks.push({ kind: 'paragraph', spans: spans(paragraph.join(' ')) })
    if (items.length) blocks.push({ kind: 'list', items: items.map(spans) })
    paragraph = []
    items = []
  }

  for (const raw of markdown.split(/\r?\n/)) {
    const line = raw.trimEnd()
    const heading = /^(#{1,3}) (.*)$/.exec(line)
    if (heading) {
      flush()
      const level = heading[1]?.length ?? 1
      const text = heading[2] ?? ''
      blocks.push({ kind: level === 1 ? 'title' : level === 2 ? 'version' : 'section', text })
    } else if (line.startsWith('- ')) {
      if (paragraph.length) flush()
      items.push(line.slice(2).trim())
    } else if (line.trim() === '') {
      flush()
    } else if (items.length && raw.startsWith('  ')) {
      // a list item that goes on in the next line
      items[items.length - 1] += ` ${line.trim()}`
    } else {
      if (items.length) flush()
      paragraph.push(line.trim())
    }
  }
  flush()
  return blocks
}
