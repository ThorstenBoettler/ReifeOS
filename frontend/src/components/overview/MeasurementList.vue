<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Scales and meat probes as a list: on the phone all of them, beside the drawing only
  those it has no place for (probes 2 to 4), with light and UV, which it shows as lamps.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

import { relay, type RelayKey } from './relays'

const props = defineProps<{
  status: Status | null
  besideDrawing?: boolean
  /** Scales shown elsewhere: those with a target weight, in a card of their own. */
  withoutScales?: number[]
}>()
const { t } = useI18n()
const format = useFormat()
const missing = () => t('overview.noValue')

const scales = computed(() =>
  props.besideDrawing
    ? []
    : (props.status?.weights ?? [])
        .map((grams, index) => ({
          n: index + 1,
          key: `scale-${index + 1}`,
          name: t('overview.scale', { n: index + 1 }),
          value: grams === null ? missing() : `${format.grams(grams)} g`,
        }))
        .filter((scale) => !props.withoutScales?.includes(scale.n)),
)
const probes = computed(() =>
  (props.status?.meat ?? [])
    .map((celsius, index) => ({
      key: `probe-${index + 1}`,
      name: t('overview.probe', { n: index + 1 }),
      value: celsius === null ? missing() : `${format.temperature(celsius)} °C`,
    }))
    .slice(props.besideDrawing ? 1 : 0),
)
const lamps = computed(() =>
  props.besideDrawing
    ? (['light', 'uv', 'dehumidifier'] as RelayKey[]).map((key) => ({
        key,
        icon: relay(key).icon,
        on: Boolean(props.status?.relays[key]),
      }))
    : [],
)
const rows = computed(() => [...scales.value, ...probes.value])
</script>

<template>
  <section v-if="rows.length || lamps.length" class="list" :class="{ beside: besideDrawing }">
    <h2 v-if="!besideDrawing" class="heading">{{ t('overview.measurementsTitle') }}</h2>
    <dl v-if="rows.length" :class="{ panel: !besideDrawing }">
      <div v-for="row in rows" :key="row.key" class="row" :data-test="row.key">
        <dt>{{ row.name }}</dt>
        <dd>{{ row.value }}</dd>
      </div>
    </dl>
    <ul v-if="lamps.length" class="chips">
      <li v-for="lamp in lamps" :key="lamp.key" class="chip" :class="{ on: lamp.on }">
        <component :is="lamp.icon" aria-hidden="true" />
        {{ t(`relays.${lamp.key}`) }} {{ lamp.on ? t('relays.on') : t('relays.off') }}
      </li>
    </ul>
  </section>
</template>

<style scoped>
.heading {
  padding: 0 4px 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-2);
}

dl {
  display: grid;
}

dl.panel {
  border-radius: 18px;
}

.row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
}

.row + .row {
  border-top: 1px solid var(--line);
}

dt {
  color: var(--ink-2);
}

dd {
  font-size: 15px;
  font-weight: 650;
}

.beside dl {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.beside .row {
  padding: 5px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface);
}

.beside .row + .row {
  border-top: 1px solid var(--line-strong);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.beside dl + .chips {
  margin-top: 8px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 11px 0 9px;
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  background: var(--surface);
  color: var(--ink-2);
  font-size: 12.5px;
  font-weight: 600;
}

.chip .lucide {
  width: 15px;
  height: 15px;
}

.chip.on {
  border-color: var(--ink);
  background: var(--ink);
  color: var(--on-ink);
}
</style>
