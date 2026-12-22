<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The newest lines of the service's log (the journal, read by the system helper), for
  looking into a problem without SSH. Pi-Ager showed its pi-ager.log for this.
-->
<script setup lang="ts">
import { Download, RefreshCw } from '@lucide/vue'
import { nextTick, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'

import { save, stamp } from './download'

type Unit = 'reifeos' | 'helper'

const { t } = useI18n()
const describeError = useErrorText()

const unit = ref<Unit>('reifeos')
const count = ref(200)
const warnings = ref(false)
const lines = ref<string[] | null>(null)
const truncated = ref(false)
const loading = ref(false)
const problem = ref<string | null>(null)
const view = useTemplateRef<HTMLPreElement>('view')

const COUNTS = [100, 200, 500] as const

async function load(): Promise<void> {
  loading.value = true
  try {
    const answer = unwrap(
      await api.GET('/api/system/log', {
        params: { query: { unit: unit.value, lines: count.value, warnings: warnings.value } },
      }),
    )
    lines.value = answer.lines
    truncated.value = answer.truncated
    problem.value = null
    // the newest line is at the bottom, as in a terminal
    await nextTick()
    if (view.value) view.value.scrollTop = view.value.scrollHeight
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    loading.value = false
  }
}
onMounted(load)
watch([unit, count, warnings], () => void load())

function download(): void {
  const text = (lines.value ?? []).join('\n') + '\n'
  save(new Blob([text], { type: 'text/plain' }), `reifeos-protokoll-${unit.value}-${stamp()}.txt`)
}
</script>

<template>
  <section class="panel log" aria-labelledby="log-title">
    <div class="panel-h">
      <h2 id="log-title">{{ t('events.log.title') }}</h2>
      <button
        type="button"
        class="btn sm ghost reload"
        :disabled="loading"
        data-test="log-reload"
        @click="load"
      >
        <RefreshCw aria-hidden="true" />
        <span class="visually-hidden">{{ t('events.log.reload') }}</span>
      </button>
    </div>
    <p class="hint about">{{ t('events.log.about') }}</p>
    <div class="tools">
      <label>
        <span class="label">{{ t('events.log.unit') }}</span>
        <select v-model="unit" class="input" data-test="log-unit">
          <option value="reifeos">{{ t('events.log.units.reifeos') }}</option>
          <option value="helper">{{ t('events.log.units.helper') }}</option>
        </select>
      </label>
      <label>
        <span class="label">{{ t('events.log.lines') }}</span>
        <select v-model.number="count" class="input" data-test="log-lines">
          <option v-for="n in COUNTS" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <label class="warnings">
        <ToggleSwitch v-model="warnings" data-test="log-warnings" />
        {{ t('events.log.warnings') }}
      </label>
      <button
        type="button"
        class="btn sm save"
        :disabled="!lines?.length"
        data-test="log-download"
        @click="download"
      >
        <Download aria-hidden="true" />
        {{ t('events.log.download') }}
      </button>
    </div>
    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <p v-if="truncated" class="hint more">{{ t('events.log.truncated') }}</p>
    <p v-if="lines && !lines.length" class="empty">{{ t('events.log.empty') }}</p>
    <!-- one block per line: a long line wraps indented, so the next one still stands out -->
    <pre v-if="lines?.length" ref="view" class="lines" tabindex="0" data-test="log-lines-text"><span
      v-for="(line, n) in lines" :key="n" class="line">{{ line }}</span></pre>
  </section>
</template>

<style scoped>
.log {
  padding-bottom: 16px;
}

.reload {
  margin-left: auto;
}

.about,
.problem,
.empty,
.more {
  margin: 8px 20px 0;
}

.empty {
  color: var(--ink-2);
}

.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px 16px;
  padding: 14px 20px 0;
}

.tools label:not(.warnings) {
  display: grid;
  gap: 6px;
  min-width: 9rem;
}

.warnings {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 42px;
  font-size: 13px;
  color: var(--ink-2);
}

.save {
  margin-left: auto;
  align-self: center;
}

.lines {
  max-height: min(60vh, 34rem);
  margin: 14px 20px 0;
  padding: 12px 14px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-2);
  color: var(--ink);
  font:
    12px/1.55 ui-monospace,
    SFMono-Regular,
    Menlo,
    Consolas,
    monospace;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.line {
  display: block;
  padding-left: 2ch;
  text-indent: -2ch;
}
</style>
