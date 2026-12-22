<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- What needs attention now: no connection, safe state, failed sensors, power failure. -->
<script setup lang="ts">
import { TriangleAlert, WifiOff } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { LiveState, Status } from '@/stores/live'

const props = defineProps<{ status: Status | null; connection: LiveState }>()
const i18n = useI18n()
const t = i18n.t

/** The translation of a known name, else the name as the service sends it. */
function named(key: string, fallback: string): string {
  return i18n.te(key) ? t(key) : fallback
}

const offline = computed(() => props.status !== null && props.connection !== 'open')
const notices = computed(() => {
  const status = props.status
  if (!status) return []
  const found: string[] = []
  for (const reason of status.safe_state) found.push(named(`overview.reasons.${reason}`, reason))
  const failed = status.failed_sensors
    .filter((sensor) => !(sensor === 'climate' && status.safe_state.length > 0))
    .map((sensor) => named(`overview.sensors.${sensor}`, sensor))
  if (failed.length) found.push(t('overview.sensorFailed', { sensors: failed.join(', ') }))
  if (status.inputs?.power_failed) found.push(t('overview.powerFailed'))
  if (status.inputs?.battery_low) found.push(t('overview.batteryLow'))
  return found
})
</script>

<template>
  <div v-if="offline || notices.length" class="notices" role="status">
    <p v-if="offline" class="notice">
      <WifiOff aria-hidden="true" />
      {{ t('overview.offline') }}
    </p>
    <p v-for="notice in notices" :key="notice" class="notice" data-test="notice">
      <TriangleAlert aria-hidden="true" />
      {{ notice }}
    </p>
  </div>
</template>

<style scoped>
.notices {
  display: grid;
  gap: 8px;
}

.notice {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--crit) 45%, var(--line));
  border-radius: 10px;
  background: color-mix(in srgb, var(--crit) 10%, var(--surface));
  color: var(--ink);
  font-weight: 550;
}

.notice .lucide {
  color: var(--danger);
}
</style>
