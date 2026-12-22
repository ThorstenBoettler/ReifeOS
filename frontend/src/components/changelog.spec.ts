// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import changelog from '../../../CHANGELOG.md?raw'

import { parseChangelog, spans } from './changelog'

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

  it('has a version in the repository', () => {
    const blocks = parseChangelog(changelog)
    expect(blocks[0]).toEqual({ kind: 'title', text: 'Was ist neu' })
    expect(blocks.find((block) => block.kind === 'version')).toBeDefined()
  })
})
