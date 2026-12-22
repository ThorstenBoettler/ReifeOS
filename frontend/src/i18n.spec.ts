// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import { pickLocale } from '@/i18n'
import de from '@/locales/de'
import en from '@/locales/en'

function keys(messages: object, prefix = ''): string[] {
  return Object.entries(messages).flatMap(([key, value]) =>
    typeof value === 'object' && value !== null
      ? keys(value as object, `${prefix}${key}.`)
      : [`${prefix}${key}`],
  )
}

describe('languages', () => {
  it('follows the stored choice, then the browser, else German', () => {
    expect(pickLocale('en', ['de-DE'])).toBe('en')
    expect(pickLocale(null, ['fr-FR', 'en-GB', 'de'])).toBe('en')
    expect(pickLocale(null, ['de-AT'])).toBe('de')
    expect(pickLocale('xx', ['fr'])).toBe('de')
    expect(pickLocale(null, [])).toBe('de')
  })

  it('has every text in both languages', () => {
    expect(keys(en).sort()).toEqual(keys(de).sort())
  })
})
