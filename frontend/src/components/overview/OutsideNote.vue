<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The outside sensor under the drawing, with how dry the air is outside against inside. -->
<script setup lang="ts">
import { Bluetooth, Thermometer } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

import { inside } from './control'

const props = defineProps<{ status: Status | null }>()
const { t } = useI18n()
const format = useFormat()

const outside = computed(() => props.status?.climate_external ?? null)
const comparison = computed(() => {
  const out = outside.value
  const ins = inside(props.status)
  if (!out || !ins) return ''
  const numbers = {
    outside: format.decimal(out.humidity_abs),
    inside: format.decimal(ins.humidity_abs),
  }
  if (numbers.outside === numbers.inside) return t('overview.outsideSame', numbers)
  return out.humidity_abs < ins.humidity_abs
    ? t('overview.outsideDrier', numbers)
    : t('overview.outsideWetter', numbers)
})
</script>

<template>
  <p v-if="outside" class="outside" data-test="outside">
    <component
      :is="typeof outside.battery_v === 'number' ? Bluetooth : Thermometer"
      aria-hidden="true"
    />
    <span>
      {{ t('overview.outside') }}
      <b
        >{{ format.temperature(outside.temperature) }} °C,
        {{ format.humidity(outside.humidity) }} %</b
      >.
      {{ comparison }}
    </span>
  </p>
</template>

<style scoped>
.outside {
  display: flex;
  gap: 10px;
  color: var(--ink-2);
  font-size: 13px;
}

.outside .lucide {
  margin-top: 1px;
  color: var(--ink-3);
}

.outside b {
  color: var(--ink);
  font-weight: 600;
}
</style>
