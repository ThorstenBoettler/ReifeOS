// SPDX-License-Identifier: GPL-3.0-only
/** What the bar for unsaved changes says: "Solltemperatur von 15,0 auf 15,5 °C". */
import { useI18n } from 'vue-i18n'

import { valueAt } from '@/composables/useDraft'

import { fieldOf, labelKey, type Field, type Section } from './fields'

export function useChangeSummary(sections: Section[]) {
  const i18n = useI18n()
  const { t, locale } = i18n

  function number(value: unknown, field: Field): string {
    if (typeof value !== 'number') return '–'
    const digits = field.kind === 'number' ? (field.digits ?? 0) : 0
    const shown = field.kind === 'minutes' ? value / 60 : value
    const text = new Intl.NumberFormat(locale.value, {
      minimumFractionDigits: digits,
      maximumFractionDigits: Math.max(digits, 2),
    }).format(shown)
    const unit = field.kind === 'number' ? field.unit : field.kind === 'minutes' ? 'min' : ''
    return unit ? `${text}\u00a0${unit}` : text
  }

  function option(value: unknown, field: Field): string {
    const key = `settings.options.${field.path}.${String(value)}`
    return i18n.te(key) ? t(key) : t(`modes.${String(value)}`)
  }

  /** One change in words, with the old value where it helps. */
  function describe(field: Field, before: unknown, after: unknown): string {
    const label = t(labelKey(field))
    const old = valueAt(before, field.path)
    const now = valueAt(after, field.path)
    switch (field.kind) {
      case 'number':
      case 'minutes':
        return t('form.fromTo', { label, from: number(old, field), to: number(now, field) })
      case 'choice':
        return t('form.became', { label, value: option(now, field) })
      case 'switch':
        return t('form.became', { label, value: t(now ? 'form.on' : 'form.off') })
      default:
        return label
    }
  }

  return (paths: string[], before: unknown, after: unknown): string => {
    const fields: Field[] = []
    const others: string[] = []
    for (const path of paths) {
      const field = fieldOf(path, sections)
      if (!field) others.push(path)
      else if (!fields.includes(field)) fields.push(field)
    }
    const parts = [...fields.map((field) => describe(field, before, after)), ...others]
    if (parts.length > 3)
      return t('form.many', { n: parts.length, first: parts.slice(0, 2).join(', ') })
    return new Intl.ListFormat(locale.value, { type: 'conjunction' }).format(parts)
  }
}
