<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The running program on the phone (mockup 3): name, day, current phase, all phases as a bar. -->
<script setup lang="ts">
import { computed, toRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type { Status } from '@/stores/live'

import { useProgram } from './program'

const props = defineProps<{ status: Status | null }>()
const { t } = useI18n()
const { run, steps, current, day } = useProgram(toRef(props, 'status'))

/** "Phase 3 Trocknen," or, without a name, "Phase 3," */
const label = computed(() => {
  const step = current.value
  if (!step) return ''
  return step.named
    ? `${t('program.phaseNamed', { n: step.n, name: step.name })},`
    : `${step.name},`
})
</script>

<template>
  <RouterLink to="/programs" class="panel card" data-test="program-card">
    <template v-if="run">
      <span class="top">
        <b class="name">{{ run.program_name }}</b>
        {{ ' ' }}
        <span class="day">{{ day }}</span>
      </span>
      <span v-if="current" class="phase"
        >{{ label }} <em>{{ current.where }}</em></span
      >
      <span class="bar" aria-hidden="true">
        <span
          v-for="step in steps"
          :key="step.index"
          class="segment"
          :class="step.state"
          :style="{ flexGrow: step.hours }"
        >
          <i :style="{ width: `${step.share * 100}%` }"></i>
        </span>
      </span>
    </template>
    <template v-else>
      <b class="name">{{ t('program.title') }}</b>
      <span class="phase">{{ t('program.none') }}</span>
    </template>
  </RouterLink>
</template>

<style scoped>
.card {
  display: grid;
  gap: 4px;
  padding: 14px 16px 16px;
  border-radius: 18px;
  color: inherit;
  text-decoration: none;
}

.top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.name {
  overflow: hidden;
  font-size: 16px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.day {
  flex: none;
  color: var(--ink-2);
  font-size: 13px;
}

.phase {
  color: var(--ink-2);
  font-size: 13.5px;
}

.phase em {
  color: var(--accent);
  font-style: normal;
  font-weight: 600;
}

.bar {
  display: flex;
  gap: 3px;
  margin-top: 10px;
}

.segment {
  flex-basis: 0;
  min-width: 3px;
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--line);
}

.segment i {
  display: block;
  height: 100%;
  background: var(--ink-3);
}

.segment.now i {
  background: var(--accent);
}
</style>
