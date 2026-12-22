<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The history page: every chart, from one hour to 30 days, with zoom (step 4.4). -->
<script setup lang="ts">
import HistoryCharts from '@/components/history/HistoryCharts.vue'
import { useLive } from '@/stores/live'

const live = useLive()
</script>

<template>
  <HistoryCharts
    class="panel"
    :heading="false"
    :kinds="['temperature', 'humidity', 'relays', 'weight', 'meat']"
    :main-relays="['cooling', 'heating', 'humidifier', 'circulation_fan', 'exhaust_fan']"
    :scales="live.status?.weights.length ?? 0"
    :probes="live.status?.meat.length ?? 0"
  />
</template>
