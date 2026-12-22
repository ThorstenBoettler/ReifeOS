// SPDX-License-Identifier: GPL-3.0-only
/** A button's errand to the service: busy while it runs, then what came of it. */
import { ref } from 'vue'

import { useErrorText } from '@/composables/useErrorText'

import type { Outcome } from './outcome'

export function useAction() {
  const describeError = useErrorText()
  const busy = ref(false)
  const outcome = ref<Outcome | null>(null)

  /**
   * Runs `task`; its text (if any) becomes the success message, a failure the service's
   * reason. True if it worked.
   */
  async function run(task: () => Promise<string | void>): Promise<boolean> {
    busy.value = true
    outcome.value = null
    try {
      const text = await task()
      outcome.value = text ? { ok: true, text } : null
      return true
    } catch (error) {
      outcome.value = { ok: false, text: describeError(error) }
      return false
    } finally {
      busy.value = false
    }
  }

  return { busy, outcome, run }
}
