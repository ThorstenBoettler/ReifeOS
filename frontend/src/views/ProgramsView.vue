<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Reifeprogramme": the programs themselves, and everything that ran, each with
  its report to download.
-->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import PageTabs from '@/components/PageTabs.vue'
import ProgramsPanel from '@/components/programs/ProgramsPanel.vue'
import RunList from '@/components/programs/RunList.vue'

const { t } = useI18n()
const route = useRoute()
</script>

<template>
  <PageTabs
    :class="{ picked: route.query.id !== undefined }"
    :label="t('pages.programs.title')"
    :tabs="[
      { value: 'programs', title: t('pages.programs.short') },
      { value: 'reports', title: t('reports.title') },
    ]"
  >
    <template #programs><ProgramsPanel /></template>
    <template #reports><RunList /></template>
  </PageTabs>
</template>

<style scoped>
/* a phone shows the chosen program alone, with a button back to the list */
@media (width < 900px) {
  .picked :deep([role='tablist']) {
    display: none;
  }
}
</style>
