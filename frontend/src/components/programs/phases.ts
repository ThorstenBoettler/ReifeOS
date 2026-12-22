// SPDX-License-Identifier: GPL-3.0-only
/** How the program editor writes phases: names, durations, fan times, and what changed. */
import { useI18n } from 'vue-i18n'

import type { components } from '@/api/schema'
import { same } from '@/composables/useDraft'
import { useFormat } from '@/composables/useFormat'

export type Phase = components['schemas']['PhaseModel']
export type Program = components['schemas']['ProgramOut']

/** What the editor changes of a program. */
export interface ProgramDraft {
  name: string
  description: string
  phases: Phase[]
}

/** The values of a phase the table shows, in its order. */
export const PHASE_VALUES = [
  'duration_hours',
  'temperature',
  'humidity',
  'circulation_duration_s',
  'circulation_period_s',
  'exhaust_duration_s',
  'exhaust_period_s',
  'mode',
  'comment',
] as const
export type PhaseValue = (typeof PHASE_VALUES)[number]

/** A new phase: a day, everything else as in the phase before. */
export function newPhase(): Phase {
  return {
    duration_hours: 24,
    mode: null,
    temperature: null,
    humidity: null,
    circulation_duration_s: null,
    circulation_period_s: null,
    exhaust_duration_s: null,
    exhaust_period_s: null,
    comment: '',
  }
}

/** The first line of the comment: the phase's name, as in the overview. */
export function phaseTitle(phase: Phase): string {
  return (phase.comment ?? '').trim().split(/\r?\n/, 1)[0]?.trim() ?? ''
}

export function usePhaseText() {
  const { t } = useI18n()
  const format = useFormat()

  function name(phase: Phase, index: number): string {
    return phaseTitle(phase) || t('program.phase', { n: index + 1 })
  }

  /** "2 Tage" or "36 Std." */
  function duration(hours: number): string {
    return hours % 24 === 0 ? t('program.days', hours / 24) : t('program.hours', { n: hours })
  }

  /** 600 s → "10 min", 7200 s → "2 Std." */
  function span(seconds: number): string {
    if (seconds % 3600 === 0 && seconds >= 7200) return t('program.hours', { n: seconds / 3600 })
    return t('programs.minutes', { n: format.decimalOrWhole(seconds / 60) })
  }

  /** "10 min an, 30 min Pause", "dauernd", "aus" or "wie davor". */
  function fan(on: number | null | undefined, off: number | null | undefined): string {
    if (on == null && off == null) return t('programs.same')
    if (on === 0) return t('programs.fanOff')
    if (off === 0) return t('programs.fanAlways')
    if (on == null) return t('programs.fanPauseOnly', { off: span(off!) })
    if (off == null) return t('programs.fanOnOnly', { on: span(on) })
    return t('programs.fan', { on: span(on), off: span(off) })
  }

  function temperature(value: number | null | undefined): string {
    return value == null ? t('programs.same') : `${format.temperature(value)}\u00a0°C`
  }

  function humidity(value: number | null | undefined): string {
    return value == null ? t('programs.same') : `${format.humidity(value)}\u00a0%`
  }

  function mode(value: number | null | undefined): string {
    return value == null ? t('programs.same') : t(`modesShort.${value}`)
  }

  /** A value of a phase in words, as the table shows it. */
  function value(phase: Phase, key: PhaseValue): string {
    switch (key) {
      case 'duration_hours':
        return duration(phase.duration_hours)
      case 'temperature':
        return temperature(phase.temperature)
      case 'humidity':
        return humidity(phase.humidity)
      case 'mode':
        return mode(phase.mode)
      case 'comment':
        return phaseTitle(phase)
      default: {
        const seconds = phase[key]
        return seconds == null ? t('programs.same') : span(seconds)
      }
    }
  }

  /** "Phase 4, Luftfeuchte von 75 % auf 76 %", or what changed in short. */
  function changes(before: ProgramDraft | null, after: ProgramDraft | null): string {
    if (!before || !after) return ''
    const parts: string[] = []
    if (before.name !== after.name) parts.push(t('programs.changed.name'))
    if (before.description !== after.description) parts.push(t('programs.changed.description'))
    if (before.phases.length !== after.phases.length) {
      parts.push(
        t('programs.changed.count', { from: before.phases.length, to: after.phases.length }),
      )
    } else {
      const changed = after.phases.flatMap((phase, index) =>
        same(phase, before.phases[index]) ? [] : [index],
      )
      if (changed.length === 1) {
        const index = changed[0]!
        const old = before.phases[index]!
        const now = after.phases[index]!
        const keys = PHASE_VALUES.filter((key) => !same(old[key] ?? null, now[key] ?? null))
        const what =
          keys.length === 1
            ? t('form.fromTo', {
                label: t(`programs.columns.${keys[0]}`),
                from: value(old, keys[0]!),
                to: value(now, keys[0]!),
              })
            : keys.map((key) => t(`programs.columns.${key}`)).join(', ')
        parts.push(`${t('program.phase', { n: index + 1 })}, ${what}`)
      } else if (changed.length) {
        parts.push(t('programs.changed.phases', { phases: changed.map((i) => i + 1).join(', ') }))
      }
    }
    return parts.join('; ')
  }

  return { name, duration, span, fan, temperature, humidity, mode, value, changes }
}
