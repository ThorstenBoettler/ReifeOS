// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import { announceLocale, BUILT_IN, makeI18n, pickLocale, type Messages } from '@/i18n'
import de from '@/locales/de'
import en from '@/locales/en'
import { flatten, plain, toMessages, translatable } from '@/locales/texts'

const paths = (messages: object) => flatten(messages).map(([path]) => path)

describe('languages', () => {
  it('follows the stored choice, then the browser, else German', () => {
    expect(pickLocale('en', ['de-DE'])).toBe('en')
    expect(pickLocale(null, ['fr-FR', 'en-GB', 'de'])).toBe('en')
    expect(pickLocale(null, ['de-AT'])).toBe('de')
    expect(pickLocale('xx', ['fr'])).toBe('de')
    expect(pickLocale(null, [])).toBe('de')
  })

  it('takes an uploaded language the same way', () => {
    const available = ['de', 'en', 'fr', 'pt', 'pt-BR']
    expect(pickLocale('fr', ['de'], available)).toBe('fr')
    expect(pickLocale(null, ['fr-CH', 'de'], available)).toBe('fr')
    expect(pickLocale(null, ['pt-BR'], available)).toBe('pt-BR')
    expect(pickLocale(null, ['pt-PT'], available)).toBe('pt')
    // deleted meanwhile
    expect(pickLocale('nl', ['en'], available)).toBe('en')
  })

  it('has every text in both languages', () => {
    expect(paths(en).sort()).toEqual(paths(de).sort())
  })

  it.each([...BUILT_IN])('can show every text in %s', (locale) => {
    // vue-i18n reads {, }, @, $ and | as syntax: a stray "@BotFather" broke a whole dialog
    const { t } = makeI18n(locale).global
    for (const path of paths(de)) {
      expect(() => t(path, { n: 2 }), path).not.toThrow()
    }
  })

  it('tells the page and the service which one it is', () => {
    announceLocale('fr')
    expect(document.documentElement.lang).toBe('fr')
    expect(document.cookie).toContain('reifeos_language=fr')
  })
})

/** `t` of a page in French, with these texts from the service. */
function french(texts: Record<string, string>, source: object = de) {
  const { global } = makeI18n('de')
  global.setLocaleMessage('fr', toMessages(texts, source) as Messages)
  global.locale.value = 'fr'
  return global.t as (path: string, ...values: unknown[]) => string
}

describe('an uploaded language', () => {
  it('shows its texts, and English for the missing ones', () => {
    const t = french({ 'login.title': 'Se connecter' })
    expect(t('login.title')).toBe('Se connecter')
    expect(t('login.password')).toBe(en.login.password)
  })

  it('shows every sign a text has', () => {
    const source = { mail: 'x', percent: '{n} x', plural: '{n} x | {n} y' }
    const texts = {
      mail: "a@b.fr, {'x'} $t @:login.title | \\ %{n} 100 % <b>",
      percent: '{n} % @ {n}|{n}',
      plural: '{n} œuf @x | {n} œufs @y',
    }
    const t = french(texts, source)
    // the placeholder in "mail" is none, the service would not have taken it
    expect(t('mail', { n: 5 })).toBe("a@b.fr, {'x'} $t @:login.title | \\ %5 100 % <b>")
    expect(t('percent', { n: 5 })).toBe('5 % @ 5|5')
    expect(t('plural', 1)).toBe('1 œuf @x')
    expect(t('plural', 7)).toBe('7 œufs @y')
  })

  it('has no text beside the ones of the interface', () => {
    const texts = { 'login.title': 'A', 'login.title.more': 'B', '__proto__.x': 'C', nope: 'D' }
    expect(toMessages(texts, de)).toEqual({ login: { title: 'A' } })
    expect(toMessages({}, de)).toEqual({})
  })

  it('says the same as the built-in one when nothing is changed', () => {
    const original = makeI18n('de').global.t as (path: string, ...values: unknown[]) => string
    const texts = flatten(de).map(([path, message]) => [path, plain(message)])
    const t = french(Object.fromEntries(texts))
    const values = new Proxy({}, { get: (_, key) => String(key), has: () => true })
    for (const [path] of flatten(de)) {
      expect(t(path, values), path).toBe(original(path, values))
      expect(t(path, 2), path).toBe(original(path, 2))
    }
  })
})

describe('the texts for the language file', () => {
  const texts = translatable(de, en)

  it('are all texts, as they read', () => {
    expect(texts.length).toBeGreaterThan(1000)
    expect(texts).toContainEqual(['login.title', de.login.title, en.login.title])
    for (const [path, ...both] of texts) {
      for (const text of both) expect(text, path).not.toMatch(/^$|\{'|'\}/)
    }
  })

  it('have the same placeholders and forms in both languages', () => {
    const forms = (text: string) => [
      ...[...new Set(text.match(/\{\w+\}/g))].sort(),
      text.split(' | ').length,
    ]
    for (const [path, german, english] of texts) {
      expect(forms(english), path).toEqual(forms(german))
    }
  })
})
