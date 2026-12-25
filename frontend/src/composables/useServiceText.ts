// SPDX-License-Identifier: GPL-3.0-only
import { useI18n } from 'vue-i18n'

/**
 * The service writes its texts in German and sends the English next to them (`message` and
 * `message_en`); this picks the one for the language of the page.
 */
export function useServiceText(): (german: string, english: string) => string {
  const { locale } = useI18n()
  return (german, english) => (locale.value === 'en' ? english : german)
}
