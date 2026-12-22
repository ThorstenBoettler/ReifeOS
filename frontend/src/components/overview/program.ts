// SPDX-License-Identifier: GPL-3.0-only
/** The running curing program as the overview tells it: day, phases, next change. */
import { computed, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { components } from '@/api/schema'
import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

type Phase = components['schemas']['PhaseModel']
export type StepState = 'done' | 'now' | 'later'

/** Phases shorter than this count in hours, longer ones in days. */
const HOURS_UP_TO = 48

export interface Step {
  index: number
  n: number
  state: StepState
  /** Share of the step that has passed, 0 to 1. */
  share: number
  hours: number
  /** The first line of the comment, else "Phase 3". */
  name: string
  /** The name comes from the comment, not "Phase 3". */
  named: boolean
  /** "2 Tage", for the current step "Tag 4 von 10". */
  where: string
  /** "15,0 °C, 80 %" */
  climate: string
}

/** A full stop, unless the text already ends with one ("17. Jan."). */
export function sentence(text: string): string {
  return text.endsWith('.') ? text : `${text}.`
}

export function useProgram(status: Ref<Status | null>) {
  const { t } = useI18n()
  const format = useFormat()

  const run = computed(() => (status.value?.program?.running ? status.value.program : null))

  /** Share of the current phase that has passed. */
  const progress = computed(() => {
    const r = run.value
    if (!r || r.phase_elapsed_s === null || r.phase_remaining_s === null) return 0
    const whole = r.phase_elapsed_s + r.phase_remaining_s
    return whole > 0 ? r.phase_elapsed_s / whole : 0
  })

  const steps = computed<Step[]>(() => {
    const r = run.value
    if (!r) return []
    const at = (r.phase ?? 1) - 1
    return r.phases.map((phase, index) => {
      const state: StepState = index < at ? 'done' : index === at ? 'now' : 'later'
      const comment = (phase.comment ?? '').trim().split(/\r?\n/, 1)[0]?.trim() ?? ''
      return {
        index,
        n: index + 1,
        state,
        share: state === 'done' ? 1 : state === 'now' ? progress.value : 0,
        hours: phase.duration_hours,
        name: comment || t('program.phase', { n: index + 1 }),
        named: comment !== '',
        where: state === 'now' && r.hour ? position(phase, r.hour) : length(phase.duration_hours),
        climate: climateOf(phase),
      }
    })
  })

  const current = computed(() => steps.value.find((step) => step.state === 'now') ?? null)

  /** Up to four steps around the current one, as in the mockup. */
  const shown = computed(() => {
    const at = current.value?.index ?? 0
    const first = Math.max(0, Math.min(at - 1, steps.value.length - 4))
    return steps.value.slice(first, first + 4)
  })

  /** "Tag 9 von 36" of the whole program. */
  const day = computed(() => {
    const r = run.value
    if (!r || r.phase === null || r.hour === null) return ''
    const hours = r.phases.map((phase) => phase.duration_hours)
    const before = hours.slice(0, r.phase - 1).reduce((sum, h) => sum + h, 0)
    const total = hours.reduce((sum, h) => sum + h, 0)
    return t('program.day', {
      day: Math.floor((before + r.hour - 1) / 24) + 1,
      days: Math.max(1, Math.ceil(total / 24)),
    })
  })

  /** "Tag 9 von 36. Nächster Phasenwechsel am 27. Dez. um 14:00, fertig am 17. Jan." */
  const summary = computed(() => {
    const r = run.value
    const now = status.value?.time
    const parts = day.value ? [sentence(day.value)] : []
    if (r && now !== undefined && r.phase_remaining_s !== null && r.remaining_s !== null) {
      const change = now + r.phase_remaining_s
      const end = now + r.remaining_s
      parts.push(
        sentence(
          r.phase === r.phases.length
            ? t('program.lastPhase', { day: format.day(end), time: format.time(end) })
            : t('program.next', {
                day: format.day(change),
                time: format.time(change),
                end: format.day(end),
              }),
        ),
      )
    }
    if (r && !r.picked_up) parts.push(t('program.starting'))
    return parts.join(' ')
  })

  function length(hours: number): string {
    return hours < HOURS_UP_TO
      ? t('program.hours', { n: hours })
      : t('program.days', Math.round(hours / 24))
  }

  function position(phase: Phase, hour: number): string {
    const hours = phase.duration_hours
    return hours < HOURS_UP_TO
      ? t('program.hourOf', { hour, hours })
      : t('program.dayOf', { day: Math.floor((hour - 1) / 24) + 1, days: Math.ceil(hours / 24) })
  }

  function climateOf(phase: Phase): string {
    const parts: string[] = []
    if (typeof phase.temperature === 'number')
      parts.push(`${format.temperature(phase.temperature)}\u00a0°C`)
    if (typeof phase.humidity === 'number') parts.push(`${format.humidity(phase.humidity)}\u00a0%`)
    return parts.join(', ')
  }

  return { run, steps, current, shown, day, summary }
}
