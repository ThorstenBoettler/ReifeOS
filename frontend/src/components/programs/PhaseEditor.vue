<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The values of one phase to change (the open row in mockup 2). An empty value keeps what
  the phase before set ("wie davor"); the duration is in days or hours.
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import NumberInput from '@/components/form/NumberInput.vue'

import type { Phase } from './phases'

const props = defineProps<{ phase: Phase; n: number }>()
const emit = defineEmits<{ change: [phase: Phase] }>()
const { t } = useI18n()

const id = computed(() => `phase-${props.n}`)
const same = computed(() => t('programs.same'))

function set<K extends keyof Phase>(key: K, value: Phase[K]): void {
  emit('change', { ...props.phase, [key]: value })
}

// duration: days when it is whole days, else hours
const unit = ref<'d' | 'h'>(props.phase.duration_hours % 24 === 0 ? 'd' : 'h')
const duration = computed({
  get: () => (unit.value === 'd' ? props.phase.duration_hours / 24 : props.phase.duration_hours),
  set: (value: number | null) => {
    if (value === null) return
    set('duration_hours', Math.max(1, Math.round(unit.value === 'd' ? value * 24 : value)))
  },
})

function setUnit(next: 'd' | 'h'): void {
  if (next === 'd' && props.phase.duration_hours % 24 !== 0)
    set('duration_hours', Math.max(24, Math.round(props.phase.duration_hours / 24) * 24))
  unit.value = next
}

type Seconds =
  'circulation_duration_s' | 'circulation_period_s' | 'exhaust_duration_s' | 'exhaust_period_s'

function minutes(key: Seconds): number | null {
  const value = props.phase[key]
  return value == null ? null : value / 60
}

function setMinutes(key: Seconds, value: number | null): void {
  set(key, value === null ? null : Math.round(value * 60))
}

function setMode(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  set('mode', value === '' ? null : Number(value))
}

const fans = [
  { name: 'circulation', on: 'circulation_duration_s', off: 'circulation_period_s' },
  { name: 'exhaust', on: 'exhaust_duration_s', off: 'exhaust_period_s' },
] as const
</script>

<template>
  <div class="editor" :data-test="`phase-editor-${n}`">
    <label class="wide">
      <span class="label">{{ t('programs.columns.comment') }}</span>
      <input
        :id="`${id}-comment`"
        class="input"
        :value="phase.comment ?? ''"
        :placeholder="t('program.phase', { n })"
        maxlength="2000"
        data-test="phase-comment"
        @input="set('comment', ($event.target as HTMLInputElement).value)"
      />
    </label>
    <div class="group">
      <span class="label">{{ t('programs.columns.duration_hours') }}</span>
      <div class="row">
        <NumberInput
          v-model="duration"
          :label="t('programs.columns.duration_hours')"
          :min="1"
          :max="unit === 'd' ? 4166 : 100000"
          class="short"
          data-test="phase-duration"
        />
        <select
          class="input unit"
          :value="unit"
          :aria-label="t('programs.unit')"
          @change="setUnit(($event.target as HTMLSelectElement).value as 'd' | 'h')"
        >
          <option value="d">{{ t('programs.days') }}</option>
          <option value="h">{{ t('programs.hoursUnit') }}</option>
        </select>
      </div>
    </div>
    <div class="group">
      <span class="label">{{ t('programs.columns.temperature') }}</span>
      <NumberInput
        :model-value="phase.temperature ?? null"
        :label="t('programs.columns.temperature')"
        :min="-11"
        :max="60"
        :step="0.1"
        :digits="1"
        unit="°C"
        nullable
        :placeholder="same"
        data-test="phase-temperature"
        @update:model-value="set('temperature', $event)"
      />
    </div>
    <div class="group">
      <span class="label">{{ t('programs.columns.humidity') }}</span>
      <NumberInput
        :model-value="phase.humidity ?? null"
        :label="t('programs.columns.humidity')"
        :min="0"
        :max="95"
        unit="%"
        nullable
        :placeholder="same"
        data-test="phase-humidity"
        @update:model-value="set('humidity', $event)"
      />
    </div>
    <template v-for="fan in fans" :key="fan.name">
      <div class="group">
        <span class="label">{{ t(`programs.fanOn.${fan.name}`) }}</span>
        <NumberInput
          :model-value="minutes(fan.on)"
          :label="t(`programs.fanOn.${fan.name}`)"
          :min="0"
          :max="1440"
          unit="min"
          nullable
          :placeholder="same"
          :data-test="`phase-${fan.on}`"
          @update:model-value="setMinutes(fan.on, $event)"
        />
      </div>
      <div class="group">
        <span class="label">{{ t(`programs.fanPause.${fan.name}`) }}</span>
        <NumberInput
          :model-value="minutes(fan.off)"
          :label="t(`programs.fanPause.${fan.name}`)"
          :min="0"
          :max="1440"
          unit="min"
          nullable
          :placeholder="same"
          :data-test="`phase-${fan.off}`"
          @update:model-value="setMinutes(fan.off, $event)"
        />
      </div>
    </template>
    <label class="group">
      <span class="label">{{ t('programs.columns.mode') }}</span>
      <select class="input" :value="phase.mode ?? ''" data-test="phase-mode" @change="setMode">
        <option value="">{{ same }}</option>
        <option v-for="mode in [0, 1, 2, 3, 4]" :key="mode" :value="mode">
          {{ t(`modesShort.${mode}`) }}
        </option>
      </select>
    </label>
  </div>
</template>

<style scoped>
.editor {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 170px), 1fr));
  gap: 12px 16px;
}

.wide {
  grid-column: 1 / -1;
}

.group,
.wide {
  display: grid;
  align-content: start;
  gap: 4px;
}

.row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.group > :deep(.number) {
  display: flex;
}

.group :deep(.box) {
  flex: 1;
}

.group :deep(.input) {
  width: 100%;
}

.row > .short {
  flex: 1;
  min-width: 4.5em;
}

.short :deep(.input) {
  padding-right: 10px;
}

.group .unit {
  flex: none;
  width: auto;
}
</style>
