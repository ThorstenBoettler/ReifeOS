<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The running curing program beside the drawing: the day, four phases, the next change. -->
<script setup lang="ts">
import { toRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import type { Status } from '@/stores/live'

import { useProgram } from './program'

const props = defineProps<{ status: Status | null }>()
const { t } = useI18n()
const auth = useAuthStore()
const { run, shown, summary } = useProgram(toRef(props, 'status'))
</script>

<template>
  <section class="panel program" aria-labelledby="program-title" data-test="program">
    <template v-if="run">
      <div class="top">
        <div>
          <h2 id="program-title">{{ run.program_name }}</h2>
          <p class="hint" data-test="program-summary">{{ summary }}</p>
        </div>
        <RouterLink to="/programs" class="btn sm">{{ t('program.open') }}</RouterLink>
      </div>

      <ol class="phases" :aria-label="t('program.phases')">
        <li v-for="phase in shown" :key="phase.index" :class="phase.state">
          <span class="bar" aria-hidden="true">
            <i :style="{ width: `${phase.share * 100}%` }"></i>
          </span>
          <p class="name">
            <span class="n">{{ phase.n }}</span>
            {{ phase.name }}
          </p>
          <p class="detail">
            <b v-if="phase.state === 'now'">{{ phase.where }}</b>
            <template v-else>{{ phase.where }}</template>
            <template v-if="phase.climate">, {{ phase.climate }}</template>
          </p>
        </li>
      </ol>
    </template>

    <div v-else class="top">
      <div>
        <h2 id="program-title">{{ t('program.title') }}</h2>
        <p class="hint">{{ t('program.none') }}</p>
      </div>
      <RouterLink to="/programs" class="btn sm">{{
        t(auth.mayOperate ? 'program.choose' : 'program.all')
      }}</RouterLink>
    </div>
  </section>
</template>

<style scoped>
.program {
  padding: 18px 22px;
  container-type: inline-size;
}

.top {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px 14px;
}

.top > div {
  flex: 1 1 260px;
}

.top .btn {
  flex: none;
}

h2 {
  font-size: 19px;
  font-weight: 650;
  line-height: 1.2;
}

.hint {
  margin-top: 2px;
}

.bar {
  display: block;
  height: 6px;
  margin-bottom: 10px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--line);
}

.bar i {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--ink-3);
}

.now .bar i {
  background: var(--accent);
}

.phases {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 18px;
  margin-top: 16px;
}

.name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 600;
}

.n {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 19px;
  height: 19px;
  border: 1.5px solid var(--line-strong);
  border-radius: 50%;
  color: var(--ink-2);
  font-size: 11px;
  font-weight: 700;
}

.done .n {
  border-color: var(--ink-3);
  background: var(--ink-3);
  color: var(--surface);
}

.now .n {
  border-color: var(--accent);
  background: var(--accent);
  color: var(--accent-ink);
}

.detail {
  margin-top: 2px;
  padding-left: 25px;
  color: var(--ink-2);
  font-size: 12.5px;
}

.detail b {
  color: var(--accent);
  font-weight: 600;
}

/* narrow: only the current phase */
@container (width < 520px) {
  .phases {
    grid-template-columns: 1fr;
  }

  .phases li:not(.now) {
    display: none;
  }
}
</style>
