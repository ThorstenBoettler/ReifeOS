<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The language of the interface, for this browser; each name in its own language. German and
  English change at once. For an uploaded one the page loads again: its texts, and those of
  the service on the page, come from there.
-->
<script setup lang="ts">
import { RadioGroupItem, RadioGroupRoot } from 'reka-ui'
import { useI18n } from 'vue-i18n'

import { isBuiltIn, storeLocale } from '@/i18n'
import { useLanguagesStore } from '@/stores/languages'

defineProps<{ labelled?: boolean }>()

const { t, locale } = useI18n()
const languages = useLanguagesStore()

function choose(value: unknown): void {
  const chosen = languages.all.find((language) => language.code === value)?.code
  if (!chosen || chosen === locale.value) return
  storeLocale(chosen)
  if (isBuiltIn(chosen) && isBuiltIn(locale.value)) locale.value = chosen
  else window.location.reload()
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
      v-for="{ code, name } in languages.all"
      :key="code"
      :value="code"
      class="option"
      :lang="code"
      :aria-label="name"
      :title="labelled ? undefined : name"
      :data-test="`language-${code}`"
    >
      {{ labelled ? name : code.toUpperCase() }}
    </RadioGroupItem>
  </RadioGroupRoot>
</template>

<style scoped>
.switch {
  display: inline-flex;
  flex-wrap: wrap;
  padding: 2px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
}

.option {
  display: inline-flex;
  flex: 1 0 auto;
  align-items: center;
  justify-content: center;
  min-width: 38px;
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
  display: flex;
  width: 100%;
}

.labelled .option {
  flex-basis: 7rem;
  height: 38px;
  font-size: 14px;
}
</style>
