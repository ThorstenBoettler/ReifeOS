// SPDX-License-Identifier: GPL-3.0-only
/** The languages offered for a new language file. */

/**
 * By their own name, which browsers do not know for all of them. Written from left to right,
 * since the interface is; any other language goes by editing the file.
 */
const OWN_NAMES: Record<string, string> = {
  af: 'Afrikaans',
  bg: 'Български',
  bs: 'Bosanski',
  ca: 'Català',
  cs: 'Čeština',
  da: 'Dansk',
  el: 'Ελληνικά',
  es: 'Español',
  et: 'Eesti',
  eu: 'Euskara',
  fi: 'Suomi',
  fr: 'Français',
  ga: 'Gaeilge',
  gl: 'Galego',
  hr: 'Hrvatski',
  hu: 'Magyar',
  id: 'Bahasa Indonesia',
  is: 'Íslenska',
  it: 'Italiano',
  ja: '日本語',
  ko: '한국어',
  lb: 'Lëtzebuergesch',
  lt: 'Lietuvių',
  lv: 'Latviešu',
  mk: 'Македонски',
  nb: 'Norsk bokmål',
  nl: 'Nederlands',
  pl: 'Polski',
  pt: 'Português',
  'pt-BR': 'Português (Brasil)',
  ro: 'Română',
  ru: 'Русский',
  sk: 'Slovenčina',
  sl: 'Slovenščina',
  sq: 'Shqip',
  sr: 'Српски',
  sv: 'Svenska',
  th: 'ไทย',
  tr: 'Türkçe',
  uk: 'Українська',
  vi: 'Tiếng Việt',
  zh: '中文',
}

export interface NewLanguage {
  code: string
  /** In the language itself: Français. */
  name: string
  /** For the list, in the language of the page as well: Französisch – Français. */
  label: string
}

/** All but `taken`, by their name in `locale`. */
export function newLanguages(locale: string, taken: readonly string[]): NewLanguage[] {
  const names = new Intl.DisplayNames([locale], { type: 'language' })
  return Object.entries(OWN_NAMES)
    .filter(([code]) => !taken.includes(code))
    .map(([code, name]) => {
      const here = names.of(code) ?? code
      return { code, name, label: here === name ? name : `${here} – ${name}` }
    })
    .sort((a, b) => a.label.localeCompare(b.label, locale))
}
