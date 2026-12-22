<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- "Was ist neu": the changelog of the repository, bundled with the interface (Pi-Ager: Changelog). -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import changelog from '../../../CHANGELOG.md?raw'
import { parseChangelog, type Span } from '@/components/changelog'

const { t } = useI18n()
// the title and the words before the first version are for readers of the file
const all = parseChangelog(changelog)
const blocks = all.slice(
  Math.max(
    0,
    all.findIndex((block) => block.kind === 'version'),
  ),
)

function key(spans: Span[], index: number): string {
  return `${index}-${spans.map((span) => span.text).join('')}`
}
</script>

<template>
  <article class="panel changelog" data-test="changelog">
    <p class="hint">{{ t('changelog.note') }}</p>
    <template v-for="(block, index) in blocks" :key="index">
      <h2 v-if="block.kind === 'version'">{{ block.text }}</h2>
      <h3 v-else-if="block.kind === 'section'">{{ block.text }}</h3>
      <p v-else-if="block.kind === 'paragraph'">
        <template v-for="(span, n) in block.spans" :key="n">
          <code v-if="span.code">{{ span.text }}</code>
          <strong v-else-if="span.bold">{{ span.text }}</strong>
          <template v-else>{{ span.text }}</template>
        </template>
      </p>
      <ul v-else-if="block.kind === 'list'">
        <li v-for="(item, n) in block.items" :key="key(item, n)">
          <template v-for="(span, m) in item" :key="m">
            <code v-if="span.code">{{ span.text }}</code>
            <strong v-else-if="span.bold">{{ span.text }}</strong>
            <template v-else>{{ span.text }}</template>
          </template>
        </li>
      </ul>
    </template>
  </article>
</template>

<style scoped>
.changelog {
  max-width: 48rem;
  padding: 18px 24px 22px;
  line-height: 1.55;
}

h2 {
  margin: 18px 0 6px;
  font-size: 18px;
  font-weight: 650;
}

h3 {
  margin: 16px 0 4px;
  font-size: 15px;
  font-weight: 650;
}

p {
  margin: 6px 0;
}

ul {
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
