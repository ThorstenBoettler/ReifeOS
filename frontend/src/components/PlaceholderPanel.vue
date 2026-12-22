<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- What a page will hold, which step of the plan fills it and which Pi-Ager page it replaces. -->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { findPage } from '@/navigation'

const props = defineProps<{ page: string }>()
const { t } = useI18n()
const found = computed(() => findPage(props.page))
</script>

<template>
  <section v-if="found" class="panel placeholder" data-test="placeholder">
    <span class="badge"><component :is="found.icon" aria-hidden="true" /></span>
    <h2>{{ t('placeholder.comes', { step: found.step }) }}</h2>
    <p>{{ t(`pages.${found.name}.about`) }}</p>
    <p class="hint">{{ t('placeholder.piAger', { page: t(`pages.${found.name}.piAger`) }) }}</p>
  </section>
</template>

<style scoped>
.placeholder {
  display: grid;
  justify-items: start;
  gap: 8px;
  max-width: 40rem;
  padding: 24px;
}

.badge {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin-bottom: 6px;
  border-radius: 12px;
  background: var(--accent-soft);
  color: var(--accent);
}

.badge .lucide {
  width: 22px;
  height: 22px;
}

h2 {
  font-size: 17px;
  font-weight: 650;
}

p {
  color: var(--ink);
  max-width: 34rem;
}

p.hint {
  color: var(--ink-2);
}
</style>
