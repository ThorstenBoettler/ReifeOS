// SPDX-License-Identifier: GPL-3.0-only
/** Numbers, weights and times as the browser's language writes them (15,2 °C or 15.2 °C). */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const SIZES = [
  { unit: 'gigabyte', bytes: 1e9 },
  { unit: 'megabyte', bytes: 1e6 },
  { unit: 'kilobyte', bytes: 1e3 },
] as const

export function useFormat() {
  const { locale } = useI18n()
  const formats = computed(() => {
    const number = (digits: number) =>
      new Intl.NumberFormat(locale.value, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })
    return {
      one: number(1),
      none: number(0),
      upTo2: new Intl.NumberFormat(locale.value, { maximumFractionDigits: 2 }),
      moment: new Intl.DateTimeFormat(locale.value, {
        weekday: 'short',
        day: 'numeric',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      }),
      day: new Intl.DateTimeFormat(locale.value, { day: 'numeric', month: 'short' }),
      time: new Intl.DateTimeFormat(locale.value, { hour: '2-digit', minute: '2-digit' }),
      dayTime: new Intl.DateTimeFormat(locale.value, {
        day: 'numeric',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      }),
      date: new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium' }),
      dateTime: new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' }),
      size: SIZES.map(({ unit, bytes }) => ({
        bytes,
        format: new Intl.NumberFormat(locale.value, {
          style: 'unit',
          unit,
          maximumFractionDigits: 1,
        }),
      })),
    }
  })

  return {
    /** 15,2 */
    temperature: (value: number) => formats.value.one.format(value),
    /** 79 */
    humidity: (value: number) => formats.value.none.format(value),
    /** 1.898 */
    count: (value: number) => formats.value.none.format(value),
    /** 1.360 */
    grams: (value: number) => formats.value.none.format(value),
    /** 8,9 */
    decimal: (value: number) => formats.value.one.format(value),
    /** 10 or 1,5: as many places as the value has, up to two */
    decimalOrWhole: (value: number) => formats.value.upTo2.format(value),
    /** Mo., 21. Dez., 08:15 */
    moment: (seconds: number) => formats.value.moment.format(seconds * 1000),
    /** 27. Dez. */
    day: (seconds: number) => formats.value.day.format(seconds * 1000),
    /** 14:00 */
    time: (seconds: number) => formats.value.time.format(seconds * 1000),
    /** 27. Dez., 14:00 */
    dayTime: (seconds: number) => formats.value.dayTime.format(seconds * 1000),
    /** 23,4 MB */
    size: (bytes: number) => {
      const sizes = formats.value.size
      const size = sizes.find((s) => bytes >= s.bytes) ?? sizes.at(-1)!
      return size.format.format(bytes / size.bytes)
    },
    /** 27.12.2026 */
    date: (seconds: number) => formats.value.date.format(seconds * 1000),
    /** 27.12.2026, 14:00 */
    dateTime: (seconds: number) => formats.value.dateTime.format(seconds * 1000),
  }
}
