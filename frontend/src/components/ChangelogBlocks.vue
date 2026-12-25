<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The little Markdown of the changelog as read by components/changelog.ts: on the page
  "Was ist neu" and in the notes of a new version (box "Update" on the page "System").
-->
<script setup lang="ts">
import { versionHeading, type Block, type Span } from '@/components/changelog'
import { useFormat } from '@/composables/useFormat'

defineProps<{ blocks: Block[] }>()

const format = useFormat()

function key(spans: Span[], index: number): string {
  return `${index}-${spans.map((span) => span.text).join('')}`
}
</script>

<template>
  <template v-for="(block, index) in blocks" :key="index">
    <h2 v-if="block.kind === 'version' || block.kind === 'title'" class="version">
      {{ versionHeading(block.text, format.date) }}
    </h2>
    <h3 v-else-if="block.kind === 'section'" class="section">{{ block.text }}</h3>
    <p v-else-if="block.kind === 'paragraph'" class="paragraph">
      <template v-for="(span, n) in block.spans" :key="n">
        <code v-if="span.code">{{ span.text }}</code>
        <strong v-else-if="span.bold">{{ span.text }}</strong>
        <template v-else>{{ span.text }}</template>
      </template>
    </p>
    <ul v-else-if="block.kind === 'list'" class="list">
      <li v-for="(item, n) in block.items" :key="key(item, n)">
        <template v-for="(span, m) in item" :key="m">
          <code v-if="span.code">{{ span.text }}</code>
          <strong v-else-if="span.bold">{{ span.text }}</strong>
          <template v-else>{{ span.text }}</template>
        </template>
      </li>
    </ul>
  </template>
</template>

<style scoped>
.version {
  margin: 18px 0 6px;
  font-size: 18px;
  font-weight: 650;
}

.section {
  margin: 16px 0 4px;
  font-size: 15px;
  font-weight: 650;
}

.section:first-child {
  margin-top: 0;
}

.paragraph {
  margin: 6px 0;
}

.list {
  display: grid;
  gap: 4px;
  margin: 4px 0;
  padding-left: 1.2em;
  list-style: disc;
}

code {
  padding: 0 4px;
  border-radius: 4px;
  background: var(--surface-2);
  font-size: 0.92em;
}
</style>
