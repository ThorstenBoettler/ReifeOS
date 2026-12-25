// SPDX-License-Identifier: GPL-3.0-only
/** What the app does when the service refuses a request: no session any more, or not the role. */
import type { Router } from 'vue-router'

import { onForbidden, onSessionLost } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

export function watchSession(router: Router): void {
  onSessionLost(() => {
    const auth = useAuthStore()
    auth.sessionLost()
    const here = router.currentRoute.value
    // A logout ends the live connection and what is still being loaded too, but it goes to
    // the login by itself, and without the way back to this page.
    if (!here.meta.public && !auth.leaving) {
      const restored = auth.restoring ? { restored: '1' } : {}
      void router.replace({ name: 'login', query: { next: here.fullPath, ...restored } })
    }
  })

  // the pages then offer what the new role allows
  onForbidden(() => {
    useAuthStore()
      .refresh()
      .catch(() => {
        // the page has already said that it was refused
      })
  })
}
