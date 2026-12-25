// SPDX-License-Identifier: GPL-3.0-only
/**
 * Waiting for the service after a change of the parts: it restarts, the page asks every
 * two seconds until a new start time answers, then fetches what came of the change.
 */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { Outcome } from '@/components/form/outcome'
import { useServiceText } from '@/composables/useServiceText'

export const POLL_MS = 2000
export const GIVE_UP_MS = 180_000

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export function useRestart() {
  const { t } = useI18n()
  const serviceText = useServiceText()
  const waiting = ref(false)
  const outcome = ref<Outcome | null>(null)

  /** When the service now running started, unix seconds; `null` if it doesn't answer. */
  async function startedAt(): Promise<number | null> {
    try {
      return unwrap(await api.GET('/api/system')).started_at
    } catch {
      return null
    }
  }

  /** Waits until a service that started after `before` answers; true if it did. */
  async function wait(before: number): Promise<boolean> {
    waiting.value = true
    outcome.value = null
    try {
      for (let waited = 0; waited < GIVE_UP_MS; waited += POLL_MS) {
        await pause(POLL_MS)
        const now = await startedAt()
        if (now !== null && now !== before) {
          outcome.value = await result()
          return true
        }
      }
      outcome.value = { ok: false, text: t('hardware.parts.restartTimeout') }
      return false
    } finally {
      waiting.value = false
    }
  }

  async function result(): Promise<Outcome> {
    try {
      const change = unwrap(await api.GET('/api/system/hardware/change'))
      if (change) return { ok: change.ok, text: serviceText(change.message, change.message_en) }
    } catch {
      // without the helper's note the new start says enough
    }
    return { ok: true, text: t('hardware.parts.restarted') }
  }

  return { waiting, outcome, startedAt, wait }
}
