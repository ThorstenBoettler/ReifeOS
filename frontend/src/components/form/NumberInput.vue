<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  A number in the user's language ("15,5"), with its unit after it and, if wanted, minus
  and plus to step it (mockup 3). Values outside min and max are pulled back in. An empty
  field keeps the last value (every setting needs one), unless the field is `nullable`:
  then it stands for "no value" and shows the placeholder.
-->
<script setup lang="ts">
import { Minus, Plus } from '@lucide/vue'
import {
  NumberFieldDecrement,
  NumberFieldIncrement,
  NumberFieldInput,
  NumberFieldRoot,
} from 'reka-ui'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    label: string
    id?: string
    min?: number
    max?: number
    step?: number
    /** Places after the decimal point. */
    digits?: number
    /** At most this many places (at least 2); typed values snap to `step`. */
    maxDigits?: number
    unit?: string
    steppers?: boolean
    disabled?: boolean
    nullable?: boolean
    placeholder?: string
  }>(),
  {
    id: undefined,
    min: undefined,
    max: undefined,
    step: 1,
    digits: 0,
    maxDigits: 2,
    unit: '',
    steppers: false,
    placeholder: undefined,
  },
)
const model = defineModel<number | null>({ required: true })
const { t, locale } = useI18n()

const formatOptions = computed<Intl.NumberFormatOptions>(() => ({
  minimumFractionDigits: props.digits,
  maximumFractionDigits: Math.max(props.digits, props.maxDigits),
  useGrouping: false,
}))

function update(value: number | undefined): void {
  if (value !== undefined && Number.isFinite(value)) model.value = value
  else if (props.nullable) model.value = null
}
</script>

<template>
  <NumberFieldRoot
    :id="id"
    class="number"
    :class="{ steppers }"
    :model-value="model ?? undefined"
    :min="min"
    :max="max"
    :step="step"
    :step-snapping="false"
    :format-options="formatOptions"
    :locale="locale"
    :disabled="disabled"
    @update:model-value="update"
  >
    <NumberFieldDecrement v-if="steppers" class="step" :aria-label="t('form.less', { label })">
      <Minus aria-hidden="true" />
    </NumberFieldDecrement>
    <span class="box">
      <NumberFieldInput class="input" :aria-label="label" :placeholder="placeholder" />
      <span v-if="unit" class="unit" aria-hidden="true">{{ unit }}</span>
    </span>
    <NumberFieldIncrement v-if="steppers" class="step" :aria-label="t('form.more', { label })">
      <Plus aria-hidden="true" />
    </NumberFieldIncrement>
  </NumberFieldRoot>
</template>

<style scoped>
.number {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.box {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.input {
  width: 7.5em;
  padding-right: 2.6em;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.unit {
  position: absolute;
  right: 10px;
  color: var(--ink-3);
  font-size: 14px;
  pointer-events: none;
}

.step {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink);
  cursor: pointer;
}

.step:disabled {
  opacity: 0.45;
  cursor: default;
}

.step:hover:not(:disabled) {
  background: var(--surface-2);
}
</style>
