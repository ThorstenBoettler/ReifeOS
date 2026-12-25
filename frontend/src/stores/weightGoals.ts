// SPDX-License-Identifier: GPL-3.0-only
/**
 * The target weights of the scales and when they will be reached (0.19.0). The service
 * calculates; the browser asks again every ten minutes and when somebody changed a goal.
 */
import { defineStore } from 'pinia'
import { onBeforeUnmount, onMounted, shallowRef, watch } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { useLiveStore } from '@/stores/live'

export type WeightGoal = components['schemas']['GoalOut']
export type NewGoal = components['schemas']['GoalIn']

/** As often as the service calculates again (KEEP_S in reifeos.weight_goals). */
const RELOAD_MS = 600_000

export const useWeightGoalsStore = defineStore('weightGoals', () => {
  const goals = shallowRef<WeightGoal[]>([])

  /** Without an answer the goals known so far stay: the weights matter more. */
  async function load(): Promise<void> {
    try {
      goals.value = unwrap(await api.GET('/api/weight-goals'))
    } catch {
      // the pages have their own way to say that the Pi is away
    }
  }

  async function save(number: number, goal: NewGoal): Promise<void> {
    goals.value = unwrap(
      await api.PUT('/api/weight-goals/{number}', { params: { path: { number } }, body: goal }),
    )
  }

  async function remove(number: number): Promise<void> {
    goals.value = unwrap(
      await api.DELETE('/api/weight-goals/{number}', { params: { path: { number } } }),
    )
  }

  const of = (number: number) => goals.value.find((goal) => goal.number === number) ?? null

  return { goals, load, save, remove, of }
})

/** The goals for the component that calls it, kept up to date while it is shown. */
export function useWeightGoals() {
  const store = useWeightGoalsStore()
  const live = useLiveStore()
  let timer: ReturnType<typeof setInterval> | undefined
  onMounted(() => {
    void store.load()
    timer = setInterval(() => void store.load(), RELOAD_MS)
  })
  onBeforeUnmount(() => clearInterval(timer))
  watch(
    () => live.event,
    (event) => {
      if (event?.kind === 'weight_goal_changed') void store.load()
    },
  )
  return store
}
