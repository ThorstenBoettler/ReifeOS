<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The weight since the piece hangs, the way it will probably go on, and the target. -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import LineChart, { type Line } from '@/components/history/LineChart.vue'
import { useFormat } from '@/composables/useFormat'
import type { WeightGoal } from '@/stores/weightGoals'

const props = defineProps<{ goal: WeightGoal }>()
const { t } = useI18n()
const format = useFormat()

/** Days without a weight (the Pi was off) break the line. */
const GAP_S = 86_400

const points = computed(() => {
  const { history, forecast } = props.goal
  const x: number[] = []
  const weight: (number | null)[] = []
  const ahead: (number | null)[] = []
  history.ts.forEach((ts, index) => {
    const before = history.ts[index - 1]
    if (before !== undefined && ts - before > GAP_S) {
      x.push(before + 1)
      weight.push(null)
      ahead.push(null)
    }
    x.push(ts)
    weight.push(history.grams[index]!)
    ahead.push(null)
  })
  // the forecast goes on where the weight ends
  if (forecast.ts.length && x.length) ahead[x.length - 1] = weight.at(-1)!
  forecast.ts.forEach((ts, index) => {
    if (ts <= (x.at(-1) ?? 0)) return
    x.push(ts)
    weight.push(null)
    ahead.push(forecast.grams[index]!)
  })
  return { x, weight, ahead }
})

const color = computed(() => (props.goal.number === 2 ? '--weight-2' : '--weight'))
const lines = computed<Line[]>(() => {
  const { x, weight, ahead } = points.value
  return [
    {
      label: t('goals.chart.target'),
      values: x.map(() => props.goal.target_g),
      color: '--ink',
      width: 1.5,
    },
    { label: t('goals.chart.forecast'), values: ahead, color: `${color.value}-ahead`, width: 3 },
    { label: t('goals.chart.weight'), values: weight, color: color.value },
  ]
})
const legend = computed(() =>
  [...lines.value]
    .reverse()
    .filter((line) => line.values.some((value) => value !== null))
    .map(({ label, color: name }) => ({ label, color: `var(${name})` })),
)
const span = computed<[number, number]>(() => {
  const { x } = points.value
  return [x[0] ?? 0, Math.max(x.at(-1) ?? 1, (x[0] ?? 0) + 3600)]
})

const cursor = ref<number | null>(null)
/** "3. Jan., 14:00: 1.310 g" under the mouse or the finger. */
const pointed = computed(() => {
  if (cursor.value === null) return null
  const { x, weight, ahead } = points.value
  const grams = weight[cursor.value] ?? ahead[cursor.value]
  const ts = x[cursor.value]
  if (grams === null || grams === undefined || ts === undefined) return null
  return t('goals.chart.at', { time: format.dayTime(ts), g: format.grams(grams) })
})
</script>

<template>
  <figure class="goal-chart" data-test="goal-chart">
    <figcaption>
      <span v-if="pointed">{{ pointed }}</span>
      <template v-else>
        <span v-for="one in legend" :key="one.label" class="key">
          <i :style="{ background: one.color }" aria-hidden="true"></i>{{ one.label }}
        </span>
      </template>
    </figcaption>
    <LineChart
      :x="points.x"
      :lines="lines"
      :window="span"
      :digits="0"
      :height="170"
      :left="24"
      :bucket="3600"
      :sync="`goal-${goal.number}`"
      time-labels
      @cursor="cursor = $event"
    />
  </figure>
</template>

<style scoped>
.goal-chart {
  min-width: 0;
  margin: 0;
}

figcaption {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 14px;
  min-height: 20px;
  color: var(--ink-2);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

.key {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.key i {
  width: 14px;
  height: 3px;
  border-radius: 2px;
}
</style>
