// SPDX-License-Identifier: GPL-3.0-only
/** The events in groups for the table "Welche Ereignisse wohin", and what changed there. */
import { useI18n } from 'vue-i18n'

import type { components } from '@/api/schema'
import { same } from '@/composables/useDraft'

import { MESSAGE_CHANNELS, type MessageChannel } from './channels'

export type EventKind = components['schemas']['EventKind']
/** As the service sends them: with every field (the schema marks fields with defaults optional). */
export type BeepPattern = Required<components['schemas']['BeepPatternSettings']>
export interface Buzzer {
  patterns: Record<string, BeepPattern>
  events: Partial<Record<EventKind, string>>
}
/** What the messages are written in, on every channel. */
export type MessageLanguage = Required<components['schemas']['NotificationSettings']>['language']
export interface Routing {
  language: MessageLanguage
  events: Partial<Record<EventKind, MessageChannel[]>>
}

/** The part of the settings that this page changes. */
export interface Delivery {
  notifications: Routing
  buzzer: Buzzer
}

export const EVENT_GROUPS: { key: string; kinds: EventKind[] }[] = [
  {
    key: 'alarms',
    kinds: [
      'temperature_low',
      'temperature_high',
      'humidifier_failure',
      'compressor_not_running',
      'compressor_not_stopping',
      'sensor_failed',
      'sensor_recovered',
      'safe_state_entered',
      'safe_state_left',
      'task_crashed',
    ],
  },
  { key: 'power', kinds: ['power_failed', 'power_restored', 'ups_battery_low', 'ups_battery_ok'] },
  {
    key: 'program',
    kinds: [
      'program_started',
      'program_phase',
      'program_finished',
      'program_stopped',
      'program_failed',
      'control_started',
      'control_stopped',
    ],
  },
  {
    key: 'other',
    kinds: [
      'switch_opened',
      'switch_closed',
      'defrost_started',
      'defrost_stopped',
      'backup_finished',
      'backup_failed',
      'timelapse_failed',
      'update_available',
      'update_finished',
      'update_failed',
      'update_rolled_back',
    ],
  },
]

/** `channel` added to or taken from the channels of `kind`; none left removes the entry. */
export function route(
  routing: Routing,
  kind: EventKind,
  channel: MessageChannel,
  on: boolean,
): void {
  const now = new Set(routing.events[kind] ?? [])
  if (on) now.add(channel)
  else now.delete(channel)
  const ordered = MESSAGE_CHANNELS.filter((c) => now.has(c))
  if (ordered.length) routing.events[kind] = ordered
  else delete routing.events[kind]
}

/** The beep sequence of `kind`; '' removes it. */
export function beep(buzzer: Buzzer, kind: EventKind, pattern: string): void {
  if (pattern) buzzer.events[kind] = pattern
  else delete buzzer.events[kind]
}

/** A new beep sequence with Pi-Ager's values for "short". */
export function addPattern(buzzer: Buzzer, name: string): void {
  buzzer.patterns[name] = { repeat: 3, on_s: 0.5, off_s: 0.5, pause_s: 0.5 }
}

/** Removes a beep sequence and the events that sounded it. */
export function dropPattern(buzzer: Buzzer, name: string): void {
  delete buzzer.patterns[name]
  for (const [kind, used] of Object.entries(buzzer.events)) {
    if (used === name) delete buzzer.events[kind as EventKind]
  }
}

export function useDeliveryText() {
  const i18n = useI18n()
  const { t, locale } = i18n

  const event = (kind: string) => (i18n.te(`eventKinds.${kind}`) ? t(`eventKinds.${kind}`) : kind)
  const pattern = (name: string) =>
    i18n.te(`notifications.patternNames.${name}`) ? t(`notifications.patternNames.${name}`) : name
  const list = (parts: string[]) =>
    new Intl.ListFormat(locale.value, { type: 'conjunction' }).format(parts)

  /** "Stromausfall: E-Mail und Pushover", "Tonfolge „kurz“ entfernt" … */
  function summary(before: Delivery | null, after: Delivery | null): string {
    if (!before || !after) return ''
    const parts: string[] = []
    const { language } = after.notifications
    if (language !== before.notifications.language)
      parts.push(t(`notifications.languageChange.${language}`))
    // per event: "Stromausfall: E-Mail und Pushover, Summer lang"
    const changes = new Map<EventKind, string[]>()
    const add = (kind: EventKind, text: string) =>
      changes.set(kind, [...(changes.get(kind) ?? []), text])
    const kinds = new Set([
      ...Object.keys(before.notifications.events),
      ...Object.keys(after.notifications.events),
    ]) as Set<EventKind>
    for (const kind of kinds) {
      const old = before.notifications.events[kind] ?? []
      const now = after.notifications.events[kind] ?? []
      if (same(old, now)) continue
      add(
        kind,
        now.length
          ? list(now.map((c) => t(`notifications.shortNames.${c}`)))
          : t('notifications.noMessage'),
      )
    }
    const beeps = new Set([
      ...Object.keys(before.buzzer.events),
      ...Object.keys(after.buzzer.events),
    ]) as Set<EventKind>
    for (const kind of beeps) {
      const now = after.buzzer.events[kind]
      if (before.buzzer.events[kind] === now) continue
      add(
        kind,
        now ? t('notifications.beepChange', { pattern: pattern(now) }) : t('notifications.beepOff'),
      )
    }
    for (const [kind, texts] of changes) parts.push(`${event(kind)}: ${texts.join(', ')}`)
    const names = new Set([
      ...Object.keys(before.buzzer.patterns),
      ...Object.keys(after.buzzer.patterns),
    ])
    for (const name of names) {
      const old = before.buzzer.patterns[name]
      const now = after.buzzer.patterns[name]
      if (same(old, now)) continue
      const key = !now ? 'patternRemoved' : !old ? 'patternAdded' : 'patternChanged'
      parts.push(t(`notifications.${key}`, { name: pattern(name) }))
    }
    if (parts.length > 3)
      return t('form.many', { n: parts.length, first: parts.slice(0, 2).join(', ') })
    return list(parts)
  }

  return { event, pattern, summary }
}
