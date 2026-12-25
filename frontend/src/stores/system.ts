// SPDX-License-Identifier: GPL-3.0-only
/** Version and hardware of the service, for the foot of the navigation and the system page. */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type SystemInfo = components['schemas']['SystemInfo']

export const useSystemStore = defineStore('system', () => {
  const info = ref<SystemInfo | null>(null)
  const problem = ref<unknown>(null)
  /** A simulated cabinet with data of its own, switched on the page "Hardware" (0.22.0). */
  const demo = computed(() => info.value?.demo === true)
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

  /** Asks again: the service was away and may have come back as another one. */
  function reload(): Promise<void> {
    loading = null
    return load()
  }

  return { info, problem, demo, load, reload }
})
