<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  "Sollwerte ändern" (mockups 1 and 3): mode, temperature and humidity in one dialog, on
  the phone as a sheet from the bottom. Each value says what it was before. While a
  program runs, the dialog says when it sets the values again and offers to save them in
  its current phase as well.
-->
<script setup lang="ts">
import { Check, Info, Minus, Plus, SlidersHorizontal, X } from '@lucide/vue'
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
  DialogTrigger,
  NumberFieldDecrement,
  NumberFieldIncrement,
  NumberFieldInput,
  NumberFieldRoot,
} from 'reka-ui'
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useProgramHint } from '@/components/settings/programHint'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useLiveStore } from '@/stores/live'

defineProps<{
  /** A small button, as in the control bar on the phone. */
  compact?: boolean
}>()
const live = useLiveStore()
const { t, locale } = useI18n()
const format = useFormat()
const describeError = useErrorText()
const program = useProgramHint(computed(() => live.status))

const open = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)
const inPhase = ref(false)
const before = reactive({ mode: 0, temperature: 0, humidity: 0 })
const values = reactive({ mode: 0, temperature: 0, humidity: 0 })

const setpoints = computed(() => live.status?.setpoints ?? null)
const modes = computed(() =>
  [0, 1, 2, 3, 4].map((mode) => ({ value: mode, label: t(`modesShort.${mode}`) })),
)
const changed = computed(
  () =>
    values.mode !== before.mode ||
    values.temperature !== before.temperature ||
    values.humidity !== before.humidity,
)

function start(next: boolean): void {
  open.value = next
  if (!next || !setpoints.value) return
  const { mode, temperature, humidity } = setpoints.value
  Object.assign(before, { mode, temperature, humidity })
  Object.assign(values, { mode, temperature, humidity })
  problem.value = null
  inPhase.value = false
}

function was(name: 'temperature' | 'humidity'): string {
  if (values[name] === before[name]) return t('setpoints.unchanged')
  const value =
    name === 'temperature'
      ? format.temperature(before.temperature)
      : format.humidity(before.humidity)
  return t('setpoints.before', { value })
}

async function apply(): Promise<void> {
  const climate: Record<string, number> = {}
  if (values.mode !== before.mode) climate.mode = values.mode
  if (values.temperature !== before.temperature) climate.setpoint_temperature = values.temperature
  if (values.humidity !== before.humidity) climate.setpoint_humidity = values.humidity
  if (!Object.keys(climate).length) {
    open.value = false
    return
  }
  busy.value = true
  problem.value = null
  try {
    unwrap(
      await api.PATCH('/api/settings', {
        body: { climate, program_phase: inPhase.value && program.run.value !== null },
      }),
    )
    open.value = false
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}

const numberFormat = computed<Intl.NumberFormatOptions>(() => ({
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
}))
</script>

<template>
  <DialogRoot :open="open" @update:open="start">
    <DialogTrigger
      v-if="setpoints"
      class="btn primary"
      :class="{ sm: compact }"
      data-test="change-setpoints"
    >
      <SlidersHorizontal aria-hidden="true" />
      {{ t('setpoints.open') }}
    </DialogTrigger>
    <DialogPortal>
      <DialogOverlay class="dialog-overlay" />
      <DialogContent class="dialog panel sheet" data-test="setpoint-dialog">
        <div class="head">
          <DialogTitle class="title">{{ t('setpoints.title') }}</DialogTitle>
          <DialogClose class="close" :aria-label="t('overview.cancel')">
            <X aria-hidden="true" />
          </DialogClose>
        </div>
        <DialogDescription class="visually-hidden">{{ t('setpoints.about') }}</DialogDescription>

        <p class="label">{{ t('settings.fields.climate.mode') }}</p>
        <ChoiceGroup
          v-model="values.mode"
          class="modes"
          :label="t('settings.fields.climate.mode')"
          :options="modes"
        />

        <p class="label">{{ t('overview.temperature') }}</p>
        <NumberFieldRoot
          v-model="values.temperature"
          class="big"
          :class="{ moved: values.temperature !== before.temperature }"
          :min="-11"
          :max="70"
          :step="0.1"
          :step-snapping="false"
          :format-options="numberFormat"
          :locale="locale"
        >
          <NumberFieldDecrement
            class="step"
            :aria-label="t('form.less', { label: t('overview.temperature') })"
          >
            <Minus aria-hidden="true" />
          </NumberFieldDecrement>
          <span class="value">
            <NumberFieldInput
              class="number"
              :aria-label="t('overview.temperature')"
              data-test="temperature-input"
            />
            <span class="unit">°C</span>
            <span class="was">{{ was('temperature') }}</span>
          </span>
          <NumberFieldIncrement
            class="step"
            :aria-label="t('form.more', { label: t('overview.temperature') })"
          >
            <Plus aria-hidden="true" />
          </NumberFieldIncrement>
        </NumberFieldRoot>

        <p class="label">{{ t('overview.humidity') }}</p>
        <NumberFieldRoot
          v-model="values.humidity"
          class="big"
          :class="{ moved: values.humidity !== before.humidity }"
          :min="0"
          :max="95"
          :step="1"
          :locale="locale"
        >
          <NumberFieldDecrement
            class="step"
            :aria-label="t('form.less', { label: t('overview.humidity') })"
          >
            <Minus aria-hidden="true" />
          </NumberFieldDecrement>
          <span class="value">
            <NumberFieldInput
              class="number"
              :aria-label="t('overview.humidity')"
              data-test="humidity-input"
            />
            <span class="unit">%</span>
            <span class="was">{{ was('humidity') }}</span>
          </span>
          <NumberFieldIncrement
            class="step"
            :aria-label="t('form.more', { label: t('overview.humidity') })"
          >
            <Plus aria-hidden="true" />
          </NumberFieldIncrement>
        </NumberFieldRoot>

        <template v-if="program.run.value && changed">
          <p class="note" data-test="program-hint">
            <Info aria-hidden="true" />
            {{ program.hint.value }}
          </p>
          <label class="also">
            <ToggleSwitch v-model="inPhase" data-test="in-phase" />
            {{ program.phaseLabel.value }}
          </label>
        </template>

        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <div class="buttons">
          <DialogClose class="btn">{{ t('overview.cancel') }}</DialogClose>
          <button
            type="button"
            class="btn primary"
            :disabled="busy"
            data-test="apply-setpoints"
            @click="apply"
          >
            <Check aria-hidden="true" />
            {{ t('setpoints.apply') }}
          </button>
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.sheet {
  display: grid;
  gap: 8px;
  width: min(94vw, 460px);
  max-height: 92vh;
  overflow-y: auto;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.title {
  margin: 0;
}

.close {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 50%;
  background: var(--surface-2);
  color: var(--ink-2);
  cursor: pointer;
}

.label {
  margin-top: 8px;
}

.modes :deep(.choice) {
  min-height: 38px;
}

.big {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px;
  border: 1px solid var(--line-strong);
  border-radius: 12px;
  background: var(--surface-2);
}

.big.moved {
  border-color: var(--temp);
  box-shadow: 0 0 0 1px var(--temp);
}

.step {
  display: grid;
  flex: none;
  place-items: center;
  width: 46px;
  height: 44px;
  border: 0;
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink);
  cursor: pointer;
}

.step:disabled {
  opacity: 0.45;
}

.value {
  display: flex;
  flex: 1;
  align-items: baseline;
  justify-content: center;
  gap: 4px;
  min-width: 0;
}

.number {
  width: 3.6ch;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: 32px;
  font-stretch: 75%;
  text-align: right;
}

.number:focus-visible {
  outline: none;
}

.big:has(.number:focus-visible) {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent);
}

.unit {
  color: var(--ink-2);
  font-size: 15px;
}

.was {
  margin-left: 8px;
  color: var(--ink-3);
  font-size: 13px;
}

.moved .was {
  color: var(--temp);
}

.note {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  color: var(--ink-2);
  font-size: 13.5px;
}

.note .lucide {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
}

.also {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  font-weight: 550;
}

.buttons .btn.primary {
  flex: 1;
}

/* The phone: a sheet from the bottom (mockup 3) */
@media (width < 560px) {
  .sheet {
    top: auto;
    bottom: 0;
    left: 0;
    width: 100%;
    padding: 18px 16px max(16px, env(safe-area-inset-bottom));
    border-radius: 18px 18px 0 0;
    transform: none;
  }

  .buttons .btn {
    height: 46px;
  }
}
</style>
