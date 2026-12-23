<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Ereignisse": the events of the cabinet, and the service's log for looking
  into problems, for admins. Pi-Ager's page "Logs" had both as files.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import EventList from '@/components/events/EventList.vue'
import LogPanel from '@/components/events/LogPanel.vue'
import PageTabs from '@/components/PageTabs.vue'
import { useAuthStore } from '@/stores/auth'
import { useLive } from '@/stores/live'

const { t } = useI18n()
const auth = useAuthStore()
const tabs = computed(() => [
  { value: 'events' as const, title: t('events.title') },
  ...(auth.isAdmin ? [{ value: 'log' as const, title: t('events.log.title') }] : []),
])
// the live connection, for new events while the page is open
useLive()
</script>

<template>
  <PageTabs class="page" :label="t('pages.events.title')" :tabs="tabs">
    <template #events><EventList /></template>
    <template #log><LogPanel /></template>
  </PageTabs>
</template>

<style scoped>
.page {
  max-width: 60rem;
}
</style>
