<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script setup lang="ts">
import { watch, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterView, useRoute, useRouter } from 'vue-router'

import AppShell from '@/components/AppShell.vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { t } = useI18n()

watchEffect(() => {
  const name = t('app.name')
  document.title = route.meta.title ? `${t(route.meta.title)} · ${name}` : name
})

// a new role while a page is open that it does not allow
watch(
  () => auth.user?.role,
  () => {
    if (auth.loggedIn && route.meta.role && !auth.may(route.meta.role)) void router.replace('/')
  },
)
</script>

<template>
  <template v-if="route.matched.length">
    <RouterView v-if="route.meta.public || route.meta.plain" />
    <AppShell v-else>
      <RouterView />
    </AppShell>
  </template>
</template>
