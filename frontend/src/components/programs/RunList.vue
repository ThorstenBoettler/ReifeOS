<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Every run of a curing program, newest first, each with its report as a PDF file. The Pi
  needs some seconds to make one, so the button says so, and only one is made at a time.
-->
<script setup lang="ts">
import { FileDown, LoaderCircle } from '@lucide/vue'
import { computed, onMounted, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { nameFrom, save } from '@/components/events/download'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import type { Locale } from '@/i18n'
import { useLive } from '@/stores/live'

type Run = components['schemas']['RunSummary']

const PAGE = 50
const HOUR_S = 3600

const { t, locale } = useI18n()
const format = useFormat()
const describeError = useErrorText()
const live = useLive()
const switchId = useId()

const runs = ref<Run[] | null>(null)
const more = ref(false)
const loading = ref(false)
const problem = ref<string | null>(null)

const switchings = ref(false)
/** The run whose report is being made. */
const making = ref<number | null>(null)
const made = ref<string | null>(null)
const failed = ref<{ id: number; text: string } | null>(null)

/** Counts the requests: an answer that a newer one has overtaken no longer counts. */
let newest = 0

async function load(before?: number): Promise<void> {
  const turn = ++newest
  loading.value = true
  try {
    const page = unwrap(
      await api.GET('/api/program-runs', {
        params: { query: { limit: PAGE, ...(before && { before }) } },
      }),
    )
    if (turn !== newest) return
    runs.value = before ? [...(runs.value ?? []), ...page] : page
    more.value = page.length === PAGE
    problem.value = null
  } catch (error) {
    if (turn === newest) problem.value = describeError(error)
  } finally {
    if (turn === newest) loading.value = false
  }
}
onMounted(() => void load())
// A program was started, went on to its next phase or ended while the list is open. Also with
// the first status: the list may be from before a start that this status already knows.
const current = computed(() => {
  if (!live.status) return null // not connected yet
  const run = live.status.program
  return run ? `${run.id} ${run.running} ${run.phase}` : ''
})
watch(current, () => void load())

function state(run: Run): string {
  return run.running ? 'running' : run.end_reason
}

function when(run: Run): string {
  const from = format.date(run.started_at)
  if (run.ended_at === null) return t('reports.since', { from })
  const to = format.date(run.ended_at)
  return to === from ? from : t('reports.span', { from, to })
}

/** "28 Tage", and how far it came unless it went through. */
function extent(run: Run): string {
  const parts = []
  if (run.ended_at !== null) {
    const hours = Math.round((run.ended_at - run.started_at) / HOUR_S)
    parts.push(
      hours < 48 ? t('program.hours', { n: hours }) : t('program.days', Math.round(hours / 24)),
    )
  }
  if (run.phase !== null && run.end_reason !== 'finished')
    parts.push(t('reports.reached', { n: run.phase, count: run.phases }))
  return parts.join(', ')
}

async function download(run: Run): Promise<void> {
  making.value = run.id
  made.value = failed.value = null
  try {
    const result = await api.GET('/api/program-runs/{run_id}/report', {
      params: {
        path: { run_id: run.id },
        query: { switchings: switchings.value, lang: locale.value as Locale },
      },
      parseAs: 'blob',
    })
    const pdf = unwrap<Blob>(result)
    save(pdf, nameFrom(result.response) ?? `${t('reports.file')} ${run.id}.pdf`)
    made.value = run.program_name
  } catch (error) {
    failed.value = { id: run.id, text: describeError(error) }
  } finally {
    making.value = null
  }
}
</script>

<template>
  <section class="panel runs" aria-labelledby="runs-title">
    <div class="panel-h">
      <h2 id="runs-title">{{ t('reports.title') }}</h2>
    </div>
    <p class="hint about">{{ t('reports.about') }}</p>
    <div class="option">
      <ToggleSwitch :id="switchId" v-model="switchings" data-test="report-switchings" />
      <label :for="switchId">
        {{ t('reports.switchings') }}
        <span class="hint">{{ t('reports.switchingsHint') }}</span>
      </label>
    </div>

    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <p v-if="runs && !runs.length" class="hint empty" data-test="runs-none">
      {{ t('reports.none') }}
    </p>
    <ul data-test="runs">
      <li v-for="run in runs" :key="run.id" class="run" data-test="run">
        <div class="text">
          <h3>
            {{ run.program_name }}
            <span class="badge" :class="state(run)">{{ t(`reports.states.${state(run)}`) }}</span>
          </h3>
          <p class="hint">{{ when(run) }}</p>
          <p v-if="extent(run)" class="hint">{{ extent(run) }}</p>
          <p v-if="failed?.id === run.id" class="problem" role="alert">{{ failed.text }}</p>
        </div>
        <button
          type="button"
          class="btn"
          :disabled="making !== null"
          :aria-label="
            making === run.id ? undefined : t('reports.downloadOf', { name: run.program_name })
          "
          data-test="run-report"
          @click="download(run)"
        >
          <template v-if="making === run.id">
            <LoaderCircle class="spin" aria-hidden="true" />{{ t('reports.making') }}
          </template>
          <template v-else><FileDown aria-hidden="true" />{{ t('reports.download') }}</template>
        </button>
      </li>
    </ul>
    <p v-if="more" class="older">
      <button
        type="button"
        class="btn sm"
        :disabled="loading"
        data-test="runs-older"
        @click="load(runs?.at(-1)?.id)"
      >
        {{ t('reports.older') }}
      </button>
    </p>
    <p class="visually-hidden" role="status">
      {{ made === null ? '' : t('reports.made', { name: made }) }}
    </p>
  </section>
</template>

<style scoped>
.runs {
  max-width: 60rem;
  padding-bottom: 8px;
}

.about {
  max-width: 44rem;
  margin: 4px 20px 0;
}

.option {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 20px;
}

.option label {
  display: grid;
  gap: 1px;
  padding-top: 2px;
  cursor: pointer;
}

.runs > .problem,
.empty {
  margin: 0 20px 12px;
}

ul {
  margin: 0;
  padding: 0;
  list-style: none;
}

.run {
  display: flex;
  align-items: center;
  gap: 12px 16px;
  padding: 12px 20px;
  border-top: 1px solid var(--line);
}

.text {
  flex: 1;
  min-width: 0;
}

h3 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 15px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.badge {
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--surface-2);
  color: var(--ink-2);
  font-size: 12px;
  font-weight: 600;
}

.badge.running {
  background: var(--accent-soft);
  color: var(--accent);
}

.run .btn {
  flex: none;
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    rotate: 360deg;
  }
}

@media (prefers-reduced-motion: reduce) {
  .spin {
    animation: none;
  }
}

.older {
  padding: 12px 20px 8px;
  border-top: 1px solid var(--line);
}
</style>
