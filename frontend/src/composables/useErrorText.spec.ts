// SPDX-License-Identifier: GPL-3.0-only
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent } from 'vue'

import { apiError, OfflineError } from '@/api/client'
import { makeI18n, type Locale } from '@/i18n'

import { useErrorText } from './useErrorText'

function textOf(error: unknown, locale: Locale): string {
  let describeError: ReturnType<typeof useErrorText>
  mount(
    defineComponent({
      setup() {
        describeError = useErrorText()
        return () => null
      },
    }),
    { global: { plugins: [makeI18n(locale)] } },
  )
  return describeError!(error)
}

describe('what went wrong, in the language of the page', () => {
  it("is the service's reason", () => {
    const wrong = apiError(401, {
      detail: 'Das Passwort ist falsch.',
      detail_en: 'The password is wrong.',
    })
    expect(textOf(wrong, 'de')).toBe('Das Passwort ist falsch.')
    expect(textOf(wrong, 'en')).toBe('The password is wrong.')
  })

  it('is every value that is not valid', () => {
    const invalid = apiError(422, {
      detail: [
        {
          loc: ['body', 'host'],
          msg: 'Value error, nur der Name',
          msg_en: 'only the name',
        },
        { loc: ['body', 'port'], msg: 'Input should be positive' },
      ],
    })
    expect(textOf(invalid, 'de')).toBe('nur der Name Input should be positive')
    expect(textOf(invalid, 'en')).toBe('only the name Input should be positive')
  })

  it('is at least the status if the answer says nothing', () => {
    expect(textOf(apiError(502, undefined), 'en')).toBe('HTTP 502')
    expect(textOf(apiError(500, { detail: 'Kaputt' }), 'en')).toBe('Kaputt')
    expect(textOf(new OfflineError(), 'en')).toContain('not')
  })
})
