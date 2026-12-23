// SPDX-License-Identifier: GPL-3.0-only
/** WLAN and hotspot: the state the panels share, loaded once for both. */
import { ref } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { useErrorText } from '@/composables/useErrorText'

export type NetworkStatus = components['schemas']['NetworkStatus']
/** The Pi's address in its own hotspot (NetworkManager's shared mode). */
export const HOTSPOT_ADDRESS = '10.42.0.1'
export type WifiNetwork = components['schemas']['WifiNetwork']

export function useNetwork() {
  const describeError = useErrorText()
  const status = ref<NetworkStatus | null>(null)
  const problem = ref<string | null>(null)

  async function load(): Promise<void> {
    try {
      status.value = unwrap(await api.GET('/api/system/network'))
      problem.value = null
    } catch (error) {
      problem.value = describeError(error)
    }
  }

  return { status, problem, load }
}

/** 0 to 3 bars for a signal of 0 to 100. */
export function bars(signal: number | null | undefined): number {
  if (signal === null || signal === undefined) return 0
  if (signal >= 70) return 3
  if (signal >= 45) return 2
  return signal >= 20 ? 1 : 0
}
