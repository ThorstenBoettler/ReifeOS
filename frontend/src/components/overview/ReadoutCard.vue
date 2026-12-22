<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Temperature and humidity on the phone, where the cabinet drawing does not fit (mockup 3). -->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

import { inside } from './control'

const props = defineProps<{ status: Status | null; stale: boolean }>()
const { t } = useI18n()
const format = useFormat()

const climate = computed(() => inside(props.status))
const setpoints = computed(() => props.status?.setpoints ?? null)
</script>

<template>
  <section class="panel readout" :class="{ stale }">
    <div>
      <p class="k"><i class="temp" aria-hidden="true"></i>{{ t('overview.temperature') }}</p>
      <p class="v" data-test="temperature">
        {{ climate ? format.temperature(climate.temperature) : t('overview.noValue')
        }}<span>°C</span>
      </p>
      <p v-if="setpoints" class="s">
        {{ t('overview.setpoint', { value: `${format.temperature(setpoints.temperature)} °C` }) }}
      </p>
    </div>
    <div>
      <p class="k"><i class="hum" aria-hidden="true"></i>{{ t('overview.humidity') }}</p>
      <p class="v" data-test="humidity">
        {{ climate ? format.humidity(climate.humidity) : t('overview.noValue') }}<span>%</span>
      </p>
      <p v-if="setpoints" class="s">
        {{ t('overview.setpoint', { value: `${format.humidity(setpoints.humidity)} %` }) }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.readout {
  display: grid;
  grid-template-columns: 1fr 1fr;
  border-radius: 18px;
}

.readout > div {
  padding: 14px 16px 14px;
}

.readout > div + div {
  border-left: 1px solid var(--line);
}

.stale .v {
  opacity: 0.55;
}

.k {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--ink-2);
}

.k i {
  width: 12px;
  height: 3px;
  border-radius: 2px;
}

.temp {
  background: var(--temp);
}

.hum {
  background: var(--hum);
}

.v {
  margin-top: 6px;
  font-size: 52px;
  font-stretch: 70%;
  font-weight: 350;
  line-height: 1;
}

.v span {
  margin-left: 3px;
  font-size: 19px;
  font-stretch: 90%;
  color: var(--ink-2);
}

.s {
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--ink-2);
}
</style>
