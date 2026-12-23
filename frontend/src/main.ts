// SPDX-License-Identifier: GPL-3.0-only
import '@fontsource-variable/archivo/wdth.css'
import '@/styles/base.css'

import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { onForbidden, onSessionLost } from '@/api/client'
import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'

const app = createApp(App)
const pinia = createPinia()
const router = makeRouter()
const i18n = makeI18n()
app.use(pinia).use(router).use(i18n)
document.documentElement.lang = i18n.global.locale.value
useThemeStore(pinia)

onSessionLost(() => {
  useAuthStore(pinia).sessionLost()
  const here = router.currentRoute.value
  if (!here.meta.public) {
    void router.replace({ name: 'login', query: { next: here.fullPath } })
  }
})

// the pages then offer what the new role allows
onForbidden(() => {
  useAuthStore(pinia)
    .refresh()
    .catch(() => {
      // the page has already said that it was refused
    })
})

// the first page only after the login check, so the frame never shows before the login
void router.isReady().finally(() => app.mount('#app'))

// The installed app's page for when the Pi is away, and the browser push (public/sw.js).
// Browsers have service workers only over HTTPS, so on the plain address of the Pi there is
// none.
if (import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      // without it the app works the same, it only has no offline page and no push
    })
  })
  // a click on a push message while the app is open
  navigator.serviceWorker.addEventListener('message', (event: MessageEvent<unknown>) => {
    const { type, path } = (event.data ?? {}) as { type?: string; path?: string }
    if (type === 'open' && path) void router.push(path)
  })
}
