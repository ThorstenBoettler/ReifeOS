// SPDX-License-Identifier: GPL-3.0-only
/** Version and hardware of the service, for the foot of the navigation and the system page. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type SystemInfo = components['schemas']['SystemInfo']

export const useSystemStore = defineStore('system', () => {
  const info = ref<SystemInfo | null>(null)
  const problem = ref<unknown>(null)
  let loading: Promise<void> | null = null

  /** Asks the service once; again only after a failure. */
  function load(): Promise<void> {
    loading ??= (async () => {
      try {
        info.value = unwrap(await api.GET('/api/system'))
        problem.value = null
      } catch (error) {
        problem.value = error
        loading = null
      }
    })()
    return loading
  }

  return { info, problem, load }
})
