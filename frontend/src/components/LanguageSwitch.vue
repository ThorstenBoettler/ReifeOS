<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Deutsch or English, for this browser; each name in its own language. -->
<script setup lang="ts">
import { RadioGroupItem, RadioGroupRoot } from 'reka-ui'
import { useI18n } from 'vue-i18n'

import { isLocale, storeLocale, type Locale } from '@/i18n'

defineProps<{ labelled?: boolean }>()

const { t, locale } = useI18n()
const OPTIONS = [
  { value: 'de', short: 'DE', name: 'Deutsch' },
  { value: 'en', short: 'EN', name: 'English' },
] as const satisfies readonly { value: Locale; short: string; name: string }[]

function choose(value: unknown): void {
  if (!isLocale(value)) return
  locale.value = value
  storeLocale(value)
}
</script>

<template>
  <RadioGroupRoot
    :model-value="locale"
    orientation="horizontal"
    class="switch"
    :class="{ labelled }"
    :aria-label="t('language.label')"
    data-test="language"
    @update:model-value="choose"
  >
    <RadioGroupItem
      v-for="option in OPTIONS"
      :key="option.value"
      :value="option.value"
      class="option"
      :lang="option.value"
      :aria-label="option.name"
      :title="labelled ? undefined : option.name"
      :data-test="`language-${option.value}`"
    >
      {{ labelled ? option.name : option.short }}
    </RadioGroupItem>
  </RadioGroupRoot>
</template>

<style scoped>
.switch {
  display: inline-grid;
  grid-auto-flow: column;
  grid-auto-columns: 1fr;
  padding: 2px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
}

.option {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  padding: 0 10px;
  border: 0;
  border-radius: 6px;
  background: none;
  color: var(--ink-2);
  font: inherit;
  font-size: 13px;
  font-weight: 550;
  cursor: pointer;
}

.option[data-state='checked'] {
  background: var(--ink);
  color: var(--on-ink);
}

.labelled {
  display: grid;
  width: 100%;
}

.labelled .option {
  height: 38px;
  font-size: 14px;
}
</style>
