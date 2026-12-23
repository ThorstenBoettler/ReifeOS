// SPDX-License-Identifier: GPL-3.0-only
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

/** Logs out and shows the login; logged out in this browser even when the Pi does not answer. */
export function useLogout(): () => Promise<void> {
  const auth = useAuthStore()
  const router = useRouter()
  return async () => {
    auth.leaving = true
    try {
      await auth.logout()
    } catch {
      // the session ends with the cookie's lifetime
    }
    try {
      await router.replace({ name: 'login' })
    } finally {
      auth.leaving = false
    }
  }
}
