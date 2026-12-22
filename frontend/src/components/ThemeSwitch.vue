<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Light, dark or as the device: three buttons in a row, with names only where there is room. -->
<script setup lang="ts">
import { Moon, SunMedium, SunMoon } from '@lucide/vue'
import { RadioGroupItem, RadioGroupRoot } from 'reka-ui'
import { useI18n } from 'vue-i18n'

import { isTheme, useThemeStore, type Theme } from '@/stores/theme'

defineProps<{ labelled?: boolean }>()

const theme = useThemeStore()
const { t } = useI18n()
const OPTIONS = [
  { value: 'light', icon: SunMedium },
  { value: 'dark', icon: Moon },
  { value: 'system', icon: SunMoon },
] as const satisfies readonly { value: Theme; icon: unknown }[]

function choose(value: unknown): void {
  if (isTheme(value)) theme.choose(value)
}
</script>

<template>
  <RadioGroupRoot
    :model-value="theme.choice"
    orientation="horizontal"
    class="switch"
    :class="{ labelled }"
    :aria-label="t('theme.label')"
    @update:model-value="choose"
  >
    <RadioGroupItem
      v-for="option in OPTIONS"
      :key="option.value"
      :value="option.value"
      class="option"
      :aria-label="labelled ? undefined : t(`theme.${option.value}`)"
      :title="labelled ? undefined : t(`theme.${option.value}`)"
    >
      <component :is="option.icon" aria-hidden="true" />
      <span v-if="labelled">{{ t(`theme.${option.value}`) }}</span>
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
  gap: 7px;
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

.option .lucide {
  width: 16px;
  height: 16px;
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
