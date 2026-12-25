// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import english from '../../../CHANGELOG.en.md?raw'
import german from '../../../CHANGELOG.md?raw'

import { parseChangelog, spans, versionHeading } from './changelog'

describe('the changelog', () => {
  it('reads headings, lists over several lines, paragraphs, code and bold', () => {
    const blocks = parseChangelog(
      [
        '# Was ist neu',
        '',
        'Erste Zeile',
        'zweite Zeile.',
        '',
        '## 0.2.0',
        '',
        '### Oberfläche',
        '',
        '- Neu: `reifeos events`',
        '  geht weiter.',
        '- **Wichtig**: <b>kein HTML</b>',
      ].join('\n'),
    )
    expect(blocks).toEqual([
      { kind: 'title', text: 'Was ist neu' },
      { kind: 'paragraph', spans: [{ text: 'Erste Zeile zweite Zeile.' }] },
      { kind: 'version', text: '0.2.0' },
      { kind: 'section', text: 'Oberfläche' },
      {
        kind: 'list',
        items: [
          [{ text: 'Neu: ' }, { text: 'reifeos events', code: true }, { text: ' geht weiter.' }],
          [{ text: 'Wichtig', bold: true }, { text: ': <b>kein HTML</b>' }],
        ],
      },
    ])
    expect(spans('ohne alles')).toEqual([{ text: 'ohne alles' }])
  })

  it.each([
    ['German', german, 'Was ist neu'],
    ['English', english, "What's new"],
  ])('has a version in the repository in %s', (_, changelog, title) => {
    const blocks = parseChangelog(changelog)
    expect(blocks[0]).toEqual({ kind: 'title', text: title })
    expect(blocks.find((block) => block.kind === 'version')).toBeDefined()
  })

  it('writes the date of a version in the language of the reader', () => {
    const format = (locale: string) => (seconds: number) =>
      new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(seconds * 1000)
    expect(versionHeading('0.11.1 (25.12.2026)', format('de'))).toBe('0.11.1 (25.12.2026)')
    expect(versionHeading('0.11.1 (25.12.2026)', format('en'))).toBe('0.11.1 (Dec 25, 2026)')
    expect(versionHeading('0.11.1', format('en'))).toBe('0.11.1')
  })
})
