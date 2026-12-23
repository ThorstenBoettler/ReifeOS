// SPDX-License-Identifier: GPL-3.0-only
/** The measurements switched off in the history charts; this browser remembers them. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

export const STORED_HIDDEN = 'reifeos.history.hidden'

export const useHiddenSeries = defineStore('hiddenSeries', () => {
  /** The series as the API names them, e.g. `meat_2`. */
  const hidden = ref<ReadonlySet<string>>(new Set(storedNames()))

  function toggle(name: string): void {
    const next = new Set(hidden.value)
    if (!next.delete(name)) next.add(name)
    hidden.value = next
    try {
      if (next.size === 0) localStorage.removeItem(STORED_HIDDEN)
      else localStorage.setItem(STORED_HIDDEN, JSON.stringify([...next]))
    } catch {
      // not kept in private mode; this page still switches
    }
  }

  return { hidden, toggle }
})

function storedNames(): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORED_HIDDEN) ?? '[]')
    if (Array.isArray(stored)) return stored.filter((name) => typeof name === 'string')
  } catch {
    // private mode of some browsers, or not a list
  }
  return []
}
