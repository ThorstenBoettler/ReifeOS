<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- One of a few choices, all visible (the modes in mockup 3); Reka UI's radio group. -->
<script setup lang="ts" generic="T extends string | number">
import { RadioGroupIndicator, RadioGroupItem, RadioGroupRoot } from 'reka-ui'

defineProps<{
  label: string
  /** `hint`: a second, quieter line, e.g. what the choice means. */
  options: { value: T; label: string; hint?: string }[]
  /** Side by side instead of one under the other. */
  row?: boolean
  disabled?: boolean
}>()
const model = defineModel<T>({ required: true })
</script>

<template>
  <RadioGroupRoot
    v-model="model"
    class="choices"
    :class="{ row }"
    :aria-label="label"
    :disabled="disabled"
  >
    <RadioGroupItem
      v-for="option in options"
      :key="option.value"
      :value="option.value"
      class="choice"
      :data-test="`choice-${option.value}`"
    >
      <span class="dot" aria-hidden="true"><RadioGroupIndicator class="in" /></span>
      <span>
        {{ option.label }}
        <span v-if="option.hint" class="hint">{{ option.hint }}</span>
      </span>
    </RadioGroupItem>
  </RadioGroupRoot>
</template>

<style scoped>
.choices {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 6px;
}

.choices.row {
  display: flex;
  flex-wrap: wrap;
}

.choice {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.choice[data-state='checked'] {
  border-color: var(--accent);
  background: var(--accent-soft);
  font-weight: 600;
}

.hint {
  display: block;
  font-weight: 450;
}

.choice:disabled {
  opacity: 0.6;
  cursor: default;
}

.dot {
  display: grid;
  flex: none;
  place-items: center;
  width: 18px;
  height: 18px;
  border: 1.5px solid var(--line-strong);
  border-radius: 50%;
}

.choice[data-state='checked'] .dot {
  border-color: var(--accent);
}

.in {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--accent);
}
</style>
