// SPDX-License-Identifier: GPL-3.0-only
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent } from 'vue'

import { makeI18n } from '@/i18n'

import {
  addPattern,
  beep,
  dropPattern,
  EVENT_GROUPS,
  route,
  useDeliveryText,
  type Delivery,
} from './events'

function delivery(): Delivery {
  return {
    notifications: { language: 'de', events: { power_failed: ['email', 'pushover'] } },
    buzzer: {
      patterns: {
        short: { repeat: 3, on_s: 0.5, off_s: 0.5, pause_s: 0.5 },
        long: { repeat: 3, on_s: 3, off_s: 3, pause_s: 2 },
      },
      events: { power_failed: 'short' },
    },
  }
}

function texts() {
  let found: ReturnType<typeof useDeliveryText> | undefined
  mount(
    defineComponent({
      setup() {
        found = useDeliveryText()
        return () => null
      },
    }),
    { global: { plugins: [makeI18n('de')] } },
  )
  return found!
}

describe('which events go where', () => {
  it('has every event once', () => {
    const kinds = EVENT_GROUPS.flatMap((group) => group.kinds)
    expect(new Set(kinds).size).toBe(kinds.length)
    expect(kinds).toHaveLength(32)
  })

  it('keeps the channels in their order and drops an empty entry', () => {
    const now = delivery()
    route(now.notifications, 'power_failed', 'openwa', true)
    route(now.notifications, 'power_failed', 'email', false)
    expect(now.notifications.events.power_failed).toEqual(['pushover', 'openwa'])
    route(now.notifications, 'power_failed', 'pushover', false)
    route(now.notifications, 'power_failed', 'openwa', false)
    expect(now.notifications.events).toEqual({})
  })

  it('removes a beep sequence with the events that sounded it', () => {
    const now = delivery()
    beep(now.buzzer, 'power_restored', 'long')
    addPattern(now.buzzer, 'Tür')
    expect(now.buzzer.patterns['Tür']).toEqual({ repeat: 3, on_s: 0.5, off_s: 0.5, pause_s: 0.5 })
    dropPattern(now.buzzer, 'short')
    expect(now.buzzer.events).toEqual({ power_restored: 'long' })
    beep(now.buzzer, 'power_restored', '')
    expect(now.buzzer.events).toEqual({})
  })

  it('says per event what changed', () => {
    const { summary } = texts()
    const before = delivery()
    const after = delivery()
    route(after.notifications, 'power_restored', 'email', true)
    beep(after.buzzer, 'power_restored', 'long')
    route(after.notifications, 'power_failed', 'email', false)
    route(after.notifications, 'power_failed', 'pushover', false)
    expect(summary(before, after)).toBe(
      'Stromausfall: keine Nachricht und Strom wieder da: E-Mail, Summer lang',
    )
    expect(summary(before, delivery())).toBe('')
  })

  it('names new, changed and removed beep sequences', () => {
    const { summary } = texts()
    const after = delivery()
    addPattern(after.buzzer, 'Tür')
    after.buzzer.patterns.long!.repeat = 5
    expect(summary(delivery(), after)).toBe('Tonfolge „lang“ und Tonfolge „Tür“ neu')
    // removing "kurz" also silences the power failure: four changes in all
    dropPattern(after.buzzer, 'short')
    expect(summary(delivery(), after)).toBe(
      '4 Änderungen, darunter Stromausfall: Summer aus, Tonfolge „kurz“ entfernt',
    )
  })
})
