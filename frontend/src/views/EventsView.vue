<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Ereignisse": the events of the cabinet, and the service's log for looking
  into problems. Pi-Ager's page "Logs" had both as files.
-->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import EventList from '@/components/events/EventList.vue'
import LogPanel from '@/components/events/LogPanel.vue'
import PageTabs from '@/components/PageTabs.vue'
import { useLive } from '@/stores/live'

const { t } = useI18n()
// the live connection, for new events while the page is open
useLive()
</script>

<template>
  <PageTabs
    class="page"
    :label="t('pages.events.title')"
    :tabs="[
      { value: 'events', title: t('events.title') },
      { value: 'log', title: t('events.log.title') },
    ]"
  >
    <template #events><EventList /></template>
    <template #log><LogPanel /></template>
  </PageTabs>
</template>

<style scoped>
.page {
  max-width: 60rem;
}
</style>
