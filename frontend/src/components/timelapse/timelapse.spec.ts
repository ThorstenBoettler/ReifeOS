// SPDX-License-Identifier: GPL-3.0-only
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent } from 'vue'

import { makeI18n } from '@/i18n'

import {
  dayOf,
  fileName,
  INTERVALS,
  picturesIn,
  typicalBytes,
  useTimelapseText,
  type Timelapse,
} from './timelapse'

function timelapse(changes: Partial<Timelapse> = {}): Timelapse {
  return {
    id: 1,
    name: 'Coppa',
    run_id: null,
    started_at: Date.UTC(2026, 11, 23, 12) / 1000,
    ended_at: null,
    pictures: 0,
    bytes: 0,
    first_at: null,
    last_at: null,
    last_number: 0,
    ...changes,
  }
}

function texts(locale: 'de' | 'en' = 'de') {
  let found: ReturnType<typeof useTimelapseText> | undefined
  mount(
    defineComponent({
      setup() {
        found = useTimelapseText()
        return () => null
      },
    }),
    { global: { plugins: [makeI18n(locale)] } },
  )
  return found!
}

describe('what a timelapse amounts to', () => {
  it('counts the pictures of an interval', () => {
    expect(picturesIn(28, 60)).toBe(672)
    expect(picturesIn(1, 5)).toBe(288)
    expect(picturesIn(28, 1440)).toBe(28)
  })

  it('takes the size of a picture from the newest timelapse that has some', () => {
    expect(typicalBytes([])).toBe(50_000)
    const known = timelapse({ pictures: 4, bytes: 80_000 })
    expect(typicalBytes([timelapse(), known, timelapse({ pictures: 1, bytes: 1 })])).toBe(20_000)
  })

  it('counts the days from 1, also with a clock that was wrong', () => {
    const start = 1_766_400_000
    expect(dayOf(start, start)).toBe(1)
    expect(dayOf(start, start + 86_399)).toBe(1)
    expect(dayOf(start, start + 86_400)).toBe(2)
    expect(dayOf(start, start - 5 * 86_400)).toBe(1)
  })

  it('says how often and how long', () => {
    const text = texts()
    expect(INTERVALS.map((minutes) => text.interval(minutes))).toEqual([
      'alle 5 Minuten',
      'alle 10 Minuten',
      'alle 15 Minuten',
      'alle 30 Minuten',
      'jede Stunde',
      'alle 2 Stunden',
      'alle 3 Stunden',
      'alle 4 Stunden',
      'alle 6 Stunden',
      'alle 12 Stunden',
      'alle 24 Stunden',
    ])
    expect(text.interval(1)).toBe('jede Minute')
    expect(text.interval(90)).toBe('alle 90 Minuten')
    expect(text.length(0.2)).toBe('1 Sekunde')
    expect(text.length(33.6)).toBe('34 Sekunden')
    expect(text.length(124.6)).toBe('2:05 Minuten')
    expect(texts('en').interval(60)).toBe('every hour')
  })

  it('names the file after it, without what file systems refuse', () => {
    expect(fileName(timelapse(), 'mp4')).toBe('Timelapse Coppa 2026-12-23.mp4')
    expect(fileName(timelapse({ name: ' a/b\\c: "d"?\n' }), 'webm')).toBe(
      'Timelapse a b c d 2026-12-23.webm',
    )
    expect(fileName(timelapse({ name: '???' }), 'mp4')).toBe('Timelapse 2026-12-23.mp4')
  })
})
