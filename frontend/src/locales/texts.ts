// SPDX-License-Identifier: GPL-3.0-only
/**
 * The texts of the interface as people translate them: a flat list without the syntax of
 * vue-i18n, in which "@" is `{'@'}`. The build puts that list next to the interface
 * (`texts.json`, vite.config.ts), the service makes the language files of it, and what
 * comes back becomes messages again.
 */
interface Messages {
  [key: string]: string | Messages
}

const PLURAL = ' | '

/** Every text by its place, e.g. `login.title`. */
export function flatten(messages: object, prefix = ''): [path: string, message: string][] {
  return Object.entries(messages as Messages).flatMap(([key, value]) =>
    typeof value === 'string' ? [[`${prefix}${key}`, value]] : flatten(value, `${prefix}${key}.`),
  )
}

/** A message as it reads: `{'@'}BotFather` is "@BotFather". */
export function plain(message: string): string {
  return message.replace(/\{'([^']*)'\}/g, '$1')
}

/** What there is to translate: each text in both languages as it reads. */
export function translatable(
  german: object,
  english: object,
): [path: string, german: string, english: string][] {
  const other = new Map(flatten(english))
  return flatten(german)
    .filter(([, message]) => message)
    .map(([path, message]) => [path, plain(message), plain(other.get(path)!)])
}

/** The reverse of `plain`. Only what `source` has too keeps its meaning: placeholders, plural. */
function toMessage(text: string, source: string): string {
  const plural = source.includes(PLURAL)
  return text.replace(/\{\w+\}|[{}@$|]/g, (found) =>
    found.length > 1 || (found === '|' && plural) ? found : `{'${found}'}`,
  )
}

/** Messages for vue-i18n from translations by their place; `source` has every text. */
export function toMessages(translations: Record<string, string>, source: object): object {
  const messages: Messages = {}
  for (const [path, message] of flatten(source)) {
    const text = Object.hasOwn(translations, path) ? translations[path] : undefined
    if (text === undefined) continue
    const keys = path.split('.')
    const last = keys.pop()!
    let place = messages
    for (const key of keys) place = (place[key] ??= {}) as Messages
    place[last] = toMessage(text, message)
  }
  return messages
}
