<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Waagen": each connected scale with its weight, the target weight and when it
  will be reached (else the loss since the running program began), tare and Pi-Ager's
  scale wizard.
-->
<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ScaleCard from '@/components/scales/ScaleCard.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useLive } from '@/stores/live'
import { useWeightGoals } from '@/stores/weightGoals'

type Calibrations = components['schemas']['CalibrationsOut']

const { t } = useI18n()
const describeError = useErrorText()
const live = useLive()
const goals = useWeightGoals()

const calibrations = ref<Calibrations | null>(null)
const problem = ref<string | null>(null)
/** Per scale: grams in the first hour of the running program. */
const starts = ref<({ grams: number; at: number } | null)[]>([])

async function load(): Promise<void> {
  try {
    calibrations.value = unwrap(await api.GET('/api/calibrations'))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(load)

const scales = computed(() => calibrations.value?.scales.filter((scale) => scale.present) ?? [])
const weights = computed(() => live.status?.weights ?? [])
const started = computed(() => {
  const run = live.status?.program
  return run?.running ? run.started_at : null
})

/** The first weight of each scale in the program's first hour, for the loss. */
async function loadStarts(at: number | null): Promise<void> {
  starts.value = []
  if (at === null) return
  try {
    const series = unwrap(
      await api.GET('/api/history/measurements', {
        params: { query: { start: Math.floor(at), end: Math.floor(at) + 3600, points: 10 } },
      }),
    )
    starts.value = [series.weight_1, series.weight_2].map((values) => {
      const index = values.findIndex((value) => value !== null)
      const grams = index >= 0 ? values[index] : null
      return grams !== null && grams !== undefined ? { grams, at: series.ts[index] ?? at } : null
    })
  } catch {
    // without history there is just no loss to show
  }
}
watch(started, (at) => void loadStarts(at), { immediate: true })
</script>

<template>
  <div class="page">
    <p v-if="problem" class="problem panel" role="alert">
      {{ problem }}
      <button type="button" class="btn sm" @click="load">{{ t('form.retry') }}</button>
    </p>
    <p v-if="calibrations && !scales.length" class="panel empty">{{ t('scales.none') }}</p>
    <ScaleCard
      v-for="scale in scales"
      :key="scale.number"
      :scale="scale"
      :weight="weights[scale.number - 1] ?? null"
      :start="starts[scale.number - 1] ?? null"
      :goal="goals.of(scale.number)"
      @changed="load"
    />
  </div>
</template>

<style scoped>
.page {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr));
  align-items: start;
  gap: 18px;
  max-width: 60rem;
}

.problem.panel,
.empty {
  grid-column: 1 / -1;
  margin: 0;
  padding: 14px 20px;
}

.problem.panel {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
