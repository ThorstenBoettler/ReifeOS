<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- All chapters of the manual beside the text, on wide screens. -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import type { ChapterGroup } from './types'

defineProps<{
  groups: ChapterGroup[]
  /** The language of the manual, not always the one of the interface. */
  lang: string
}>()

const { t } = useI18n()
</script>

<template>
  <nav class="chapters" :aria-label="t('manual.chapters')">
    <RouterLink to="/manual" class="chapter" exact-active-class="active">{{
      t('manual.start')
    }}</RouterLink>
    <section v-for="group in groups" :key="group.title" :lang="lang">
      <h2>{{ group.title }}</h2>
      <ul>
        <li v-for="chapter in group.chapters" :key="chapter.slug">
          <RouterLink :to="`/manual/${chapter.slug}`" class="chapter" exact-active-class="active">{{
            chapter.title
          }}</RouterLink>
        </li>
      </ul>
    </section>
  </nav>
</template>

<style scoped>
.chapters {
  position: sticky;
  top: 20px;
  display: grid;
  gap: 14px;
  align-content: start;
  max-height: calc(100dvh - 40px);
  overflow-y: auto;
  font-size: 13.5px;
}

h2 {
  padding: 0 12px 4px;
  color: var(--ink-2);
  font-size: 12px;
  font-weight: 500;
}

.chapter {
  display: block;
  padding: 5px 12px;
  border-radius: var(--radius);
  color: var(--ink-2);
  text-decoration: none;
}

.chapter:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.chapter.active {
  background: var(--surface);
  color: var(--ink);
  font-weight: 600;
  box-shadow: inset 3px 0 0 var(--accent);
}
</style>
