<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The page "Webcam": the picture from the cabinet now, and the timelapses of the curing. -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import PageTabs from '@/components/PageTabs.vue'
import TimelapsePanel from '@/components/timelapse/TimelapsePanel.vue'
import LivePanel from '@/components/webcam/LivePanel.vue'

const { t } = useI18n()
</script>

<template>
  <PageTabs
    class="page"
    :label="t('pages.webcam.title')"
    :tabs="[
      { value: 'live', title: t('webcam.tab') },
      { value: 'timelapse', title: t('timelapse.title') },
    ]"
  >
    <template #live><LivePanel /></template>
    <template #timelapse><TimelapsePanel /></template>
  </PageTabs>
</template>

<style scoped>
.page {
  max-width: 60rem;
}
</style>
