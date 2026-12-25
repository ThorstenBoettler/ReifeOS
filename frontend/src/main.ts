// SPDX-License-Identifier: GPL-3.0-only
import '@fontsource-variable/archivo/wdth.css'
import '@/styles/base.css'

import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { watchSession } from '@/session'
import { useLanguagesStore } from '@/stores/languages'
import { useThemeStore } from '@/stores/theme'

const app = createApp(App)
const pinia = createPinia()
let show = () => {}
const router = makeRouter(undefined, undefined, new Promise((resolve) => (show = resolve)))
const i18n = makeI18n()
app.use(pinia).use(router).use(i18n)
useThemeStore(pinia)
const languages = useLanguagesStore(pinia).load(i18n.global)

watchSession(router)

// the first page only after the login check, so the frame never shows before the login, and
// in the right language from the start
void Promise.allSettled([router.isReady(), languages]).then(() => {
  app.mount('#app')
  show()
})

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
