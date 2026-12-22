// SPDX-License-Identifier: GPL-3.0-only
import '@/styles/base.css'

import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { onSessionLost } from '@/api/client'
import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { useAuthStore } from '@/stores/auth'

const app = createApp(App)
const pinia = createPinia()
const router = makeRouter()
const i18n = makeI18n()
app.use(pinia).use(router).use(i18n)
document.documentElement.lang = i18n.global.locale.value

onSessionLost(() => {
  useAuthStore(pinia).sessionLost()
  const here = router.currentRoute.value
  if (!here.meta.public) {
    void router.replace({ name: 'login', query: { next: here.fullPath } })
  }
})

app.mount('#app')
