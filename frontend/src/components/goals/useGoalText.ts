// SPDX-License-Identifier: GPL-3.0-only
/** A target weight in words: how much lighter, how far on the way, and when. */
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import { useLiveStore } from '@/stores/live'
import type { WeightGoal } from '@/stores/weightGoals'

/** Percent lost from `start`, negative if it got heavier. */
export function lossPercent(start: number, grams: number): number {
  return ((start - grams) / start) * 100
}

/** To one place, as shown: 32, not 31.97. */
const tenth = (value: number) => Math.round(value * 10) / 10

/** Whether the weight still belongs to the piece the goal was set for. */
export const fits = (goal: WeightGoal) =>
  goal.state !== 'changed' && goal.state !== 'empty' && goal.state !== 'no_weight'

export function useGoalText() {
  const { t } = useI18n()
  const format = useFormat()
  const live = useLiveStore()

  /** "1. Feb." that stays on one line */
  const day = (seconds: number) => format.day(seconds).replaceAll(' ', '\u00a0')
  const sameDay = (a: number, b: number) => format.date(a) === format.date(b)

  return {
    /** "23,2 % leichter" */
    loss(goal: WeightGoal, grams: number): string {
      const percent = tenth(lossPercent(goal.start_g, grams))
      if (percent === 0) return t('goals.same')
      const shown = format.decimal(Math.abs(percent))
      return t(percent > 0 ? 'goals.lighter' : 'goals.heavier', { percent: shown })
    },

    /** How much of the way is done, 0 to 1. */
    share(goal: WeightGoal, grams: number): number {
      const done = (goal.start_g - grams) / (goal.start_g - goal.target_g)
      return Math.min(Math.max(done, 0), 1)
    },

    start: (goal: WeightGoal) =>
      t('goals.from', { g: format.grams(goal.start_g), date: day(goal.start_at) }),
    target: (goal: WeightGoal) =>
      t('goals.to', {
        g: format.grams(goal.target_g),
        percent: format.decimalOrWhole(tenth(lossPercent(goal.start_g, goal.target_g))),
      }),

    /** What the forecast says, in one sentence. */
    outlook(goal: WeightGoal): string {
      switch (goal.state) {
        case 'forecast': {
          const now = Date.now() / 1000 + live.clockOffset
          const at = goal.expected_at ?? now
          return at <= now || sameDay(at, now)
            ? t('goals.today')
            : t('goals.expected', { date: day(at) })
        }
        case 'reached':
          return t('goals.reached', { date: day(goal.reached_at ?? 0) })
        case 'early':
          return t('goals.early', { time: format.dayTime(goal.forecast_from ?? 0) })
        case 'changed':
          return t('goals.changed', {
            date: day(goal.changed_at ?? 0),
            from: format.grams(goal.changed_from_g ?? 0),
            to: format.grams(goal.changed_to_g ?? 0),
          })
        case 'slow':
          return t('goals.slow')
        case 'empty':
          return t('goals.empty')
        default:
          return t('goals.noWeight')
      }
    },

    /** "Wahrscheinlich zwischen 31. Dez. und 8. Jan.", empty if that is one day. */
    span(goal: WeightGoal): string {
      const { earliest_at: from, latest_at: to } = goal
      if (goal.state !== 'forecast' || from === null || to === null || sameDay(from, to)) return ''
      return t('goals.span', { from: day(from), to: day(to) })
    },

    /** "In den letzten 24 Stunden 25 g leichter" */
    lastDay(goal: WeightGoal): string {
      if (goal.last_day_g === null) return ''
      const grams = Math.round(goal.last_day_g)
      if (grams === 0) return t('goals.lastDaySame')
      return t(grams < 0 ? 'goals.lastDay' : 'goals.lastDayMore', {
        g: format.grams(Math.abs(grams)),
      })
    },
  }
}
