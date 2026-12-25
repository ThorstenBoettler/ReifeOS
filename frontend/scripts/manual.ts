// SPDX-License-Identifier: GPL-3.0-only
/**
 * Builds the user manual (`docs/handbuch/`, in English in `en/`) into the interface: every
 * chapter becomes a module with its text as HTML, its pictures become files of the build. The
 * app needs no Markdown reader for it, and the manual is there without internet and fits the
 * version.
 */
import { readFileSync } from 'node:fs'
import { basename, dirname, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

import { Marked, type Token, type Tokens } from 'marked'
import type { Plugin } from 'vite'

import type { Chapter, ChapterGroup } from '../src/components/manual/types'

/** The manual in the repository, outside of `frontend/`. */
export const MANUAL = fileURLToPath(new URL('../../docs/handbuch', import.meta.url))
/** The English one: the same files again, so that a chapter has one address in both. */
const ENGLISH = resolve(MANUAL, 'en')
const REPOSITORY = fileURLToPath(new URL('../..', import.meta.url))
/** What a chapter links to outside of the manual is not on the Pi. */
const ONLINE = 'https://github.com/ThorstenBoettler/ReifeOS/blob/main/'
/** Stands in the HTML where the address of a picture goes; no text has this character. */
const MARK = '\0'

interface Built extends Chapter {
  /** The files of the pictures, in the order of the marks in `html`. */
  pictures: string[]
}

/** The anchor GitHub gives a heading, so the links in the manual work in both places. */
export function slug(heading: string): string {
  return heading
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}_ -]/gu, '')
    .replaceAll(' ', '-')
}

function escape(text: string): string {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;')
}

/** Width and height of a WebP picture: the page keeps the place while it loads. */
export function webpSize(data: Buffer): [width: number, height: number] {
  const kind = data.toString('latin1', 12, 16)
  if (kind === 'VP8X') return [data.readUIntLE(24, 3) + 1, data.readUIntLE(27, 3) + 1]
  if (kind === 'VP8 ') return [data.readUInt16LE(26) & 0x3fff, data.readUInt16LE(28) & 0x3fff]
  if (kind === 'VP8L') {
    const bits = data.readUInt32LE(21)
    return [(bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1]
  }
  throw new Error('not a WebP picture')
}

/** The folder of the manual a file belongs to, German or English; none for other files. */
function manualOf(file: string): string | undefined {
  return [ENGLISH, MANUAL].find((folder) => resolve(file).startsWith(folder + sep))
}

/** Where a link leads in the app: another chapter (`/manual/...`) or GitHub. */
function target(href: string, file: string): string {
  if (/^[a-z]+:/i.test(href) || href.startsWith('#')) return href
  const [path = '', anchor] = href.split('#')
  const linked = resolve(dirname(file), decodeURI(path))
  readFileSync(linked) // a link into nowhere stops the build
  const hash = anchor === undefined ? '' : `#${anchor}`
  const folder = manualOf(linked)
  if (folder === undefined) {
    return ONLINE + relative(REPOSITORY, linked).replaceAll('\\', '/') + hash
  }
  if (folder !== manualOf(file)) throw new Error(`${file}: ${href} is in another language`)
  const chapter = relative(folder, linked).replaceAll('\\', '/')
  if (!chapter.endsWith('.md')) throw new Error(`${file}: ${href} is not a chapter`)
  return `/manual/${chapter.replace(/(^README)?\.md$/, '')}`.replace(/\/$/, '') + hash
}

/** The chapters as the tables of the first page list them, one group for each heading. */
function groups(tokens: Token[], file: string): ChapterGroup[] {
  const found: ChapterGroup[] = []
  let title = ''
  for (const token of tokens) {
    if (token.type === 'heading') title = (token as Tokens.Heading).text
    if (token.type !== 'table') continue
    const links = (token as Tokens.Table).rows
      .map((row) => row[0]?.tokens[0])
      .filter((cell): cell is Tokens.Link => cell?.type === 'link')
    if (links.length === 0) continue
    found.push({
      title,
      chapters: links.map((link) => ({
        slug: target(link.href, file).replace('/manual/', ''),
        title: link.text,
      })),
    })
  }
  return found
}

/** One chapter: its first heading as the title, the rest one level deeper as HTML. */
export function buildChapter(markdown: string, file: string): Built {
  const pictures: string[] = []
  const anchors = new Map<string, number>()

  function picture(source: string, alt: string, shown?: string): string {
    const path = resolve(dirname(file), source)
    const [width, height] = webpSize(readFileSync(path))
    pictures.push(path)
    const wide = Number(shown ?? width)
    const size = `width="${wide}" height="${Math.round((height * wide) / width)}"`
    return `<img src="${MARK}" alt="${escape(alt)}" ${size} loading="lazy">`
  }

  const marked = new Marked({
    renderer: {
      heading({ tokens, depth, text }) {
        const base = slug(text)
        const again = anchors.get(base) ?? 0
        anchors.set(base, again + 1)
        const id = again ? `${base}-${again}` : base
        const level = Math.min(depth + 1, 6)
        return `<h${level} id="${id}">${this.parser.parseInline(tokens)}</h${level}>\n`
      },
      link({ href, tokens }) {
        const to = target(href, file)
        const outside = /^https?:/.test(to) ? ' target="_blank" rel="noopener"' : ''
        return `<a href="${escape(to)}"${outside}>${this.parser.parseInline(tokens)}</a>`
      },
      image({ href, text }) {
        return picture(href, text)
      },
      table(token) {
        const row = (cells: Tokens.TableCell[], tag: string) =>
          `<tr>${cells
            .map(({ tokens, align }) => {
              const side = align ? ` class="${align}"` : ''
              return `<${tag}${side}>${this.parser.parseInline(tokens)}</${tag}>`
            })
            .join('')}</tr>`
        const rows = token.rows.map((cells) => row(cells, 'td')).join('')
        return (
          `<div class="table" tabindex="0"><table><thead>${row(token.header, 'th')}</thead>` +
          `<tbody>${rows}</tbody></table></div>\n`
        )
      },
      html({ text }) {
        // Markdown cannot say how wide a picture is; no other HTML gets into the app
        const tag = text.trim()
        const value = (name: string) => new RegExp(`\\s${name}="([^"]*)"`).exec(tag)?.[1]
        const source = value('src')
        if (!/^<img\s[^<>]*>$/.test(tag) || source === undefined) {
          throw new Error(`${file}: only <img> as HTML, not ${tag}`)
        }
        return picture(source, value('alt') ?? '', value('width'))
      },
    },
  })

  const tokens = marked.lexer(markdown)
  const first = tokens.findIndex((token) => token.type === 'heading')
  const heading = tokens[first] as Tokens.Heading | undefined
  if (heading?.depth !== 1) throw new Error(`${file}: no title`)
  const rest = Object.assign(tokens.toSpliced(first, 1), { links: tokens.links })
  return {
    title: heading.text,
    html: marked.parser(rest),
    groups: basename(file) === 'README.md' ? groups(tokens, file) : [],
    pictures,
  }
}

/** `import('.../docs/handbuch/nutzer/waagen.md')` gives the chapter (`components/manual/`). */
export function manual(): Plugin {
  return {
    name: 'reifeos-manual',
    enforce: 'pre',
    load(id) {
      if (!id.startsWith(MANUAL) || !id.endsWith('.md')) return null
      const { title, html, groups, pictures } = buildChapter(readFileSync(id, 'utf8'), id)
      const text = html.split(MARK).map((part) => JSON.stringify(part))
      const code = [
        ...pictures.map((path, n) => `import picture${n} from ${JSON.stringify(path)}`),
        `export const title = ${JSON.stringify(title)}`,
        `export const groups = ${JSON.stringify(groups)}`,
        `export const html = ${text.reduce((all, part, n) => `${all} + picture${n - 1} + ${part}`)}`,
      ]
      return { code: code.join('\n'), moduleType: 'js', map: null }
    },
  }
}
