<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The text of a chapter. It comes from the repository, made into HTML by the build, and never
  from a user or the internet.
-->
<script setup lang="ts">
import { useRouter } from 'vue-router'

defineProps<{ html: string }>()

const router = useRouter()

/** Links to other chapters change the page like every link of the app, without loading it anew. */
function follow(event: MouseEvent) {
  const link = (event.target as Element).closest('a')
  const href = link?.getAttribute('href')
  if (!href || link?.target || event.button !== 0) return
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  void router.push(href.startsWith('#') ? { hash: href } : href)
}
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -->
  <div class="text" @click="follow" v-html="html" />
</template>

<style scoped>
.text {
  font-size: 15px;
  line-height: 1.6;
  overflow-wrap: break-word;
}

.text :deep(> * + *) {
  margin-top: 12px;
}

.text :deep(> h3) {
  margin-top: 30px;
  font-size: 18px;
  font-weight: 650;
  line-height: 1.3;
}

.text :deep(> h4) {
  margin-top: 22px;
  font-size: 15.5px;
  font-weight: 650;
}

.text :deep(ul),
.text :deep(ol) {
  display: grid;
  gap: 6px;
  padding-left: 1.4em;
}

.text :deep(ul) {
  list-style: disc;
}

.text :deep(ol) {
  list-style: decimal;
}

.text :deep(li > :is(ul, ol, p, pre, img, .table)) {
  margin-top: 6px;
}

.text :deep(li::marker) {
  color: var(--ink-2);
}

.text :deep(img) {
  display: block;
  max-width: 100%;
  height: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.text :deep(.table) {
  overflow-x: auto;
}

.text :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
  line-height: 1.5;
}

.text :deep(:is(th, td)) {
  padding: 8px 14px 8px 0;
  border-bottom: 1px solid var(--line);
  text-align: left;
  vertical-align: top;
}

.text :deep(:is(th, td).right) {
  text-align: right;
}

.text :deep(:is(th, td).center) {
  text-align: center;
}

.text :deep(th) {
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 600;
}

.text :deep(td:last-child) {
  padding-right: 0;
}

.text :deep(code) {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--surface-2);
  font-size: 0.92em;
}

.text :deep(pre) {
  overflow-x: auto;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-2);
  font-size: 13.5px;
  line-height: 1.5;
}

.text :deep(pre code) {
  padding: 0;
  background: none;
  font-size: inherit;
}

/* it opens in a window of its own */
.text :deep(a[target]::after) {
  content: ' ↗' / '';
}
</style>
