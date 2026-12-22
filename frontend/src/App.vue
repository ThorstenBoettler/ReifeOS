<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script setup lang="ts">
import { watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterView, useRoute } from 'vue-router'

import AppShell from '@/components/AppShell.vue'

const route = useRoute()
const { t } = useI18n()

watchEffect(() => {
  const name = t('app.name')
  document.title = route.meta.title ? `${t(route.meta.title)} · ${name}` : name
})
</script>

<template>
  <template v-if="route.matched.length">
    <RouterView v-if="route.meta.public" />
    <AppShell v-else>
      <RouterView />
    </AppShell>
  </template>
</template>
