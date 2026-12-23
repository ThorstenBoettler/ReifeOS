<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Two or more parts of one page, one at a time. Which one is in the address (`?tab=log`,
  nothing for the first), so that it can be linked. The content comes in a slot per tab.
  With only one part there is nothing to choose.
-->
<script setup lang="ts" generic="Tab extends string">
import { TabsContent, TabsIndicator, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const props = defineProps<{
  tabs: readonly { value: Tab; title: string }[]
  /** What the tabs are, for screen readers. */
  label: string
}>()
defineSlots<Record<Tab, () => unknown>>()

const route = useRoute()
const router = useRouter()

const tab = computed(
  () => props.tabs.find(({ value }) => value === route.query.tab)?.value ?? props.tabs[0]!.value,
)

function choose(value: string | number): void {
  void router.replace({ query: value === props.tabs[0]!.value ? {} : { tab: value } })
}
</script>

<template>
  <TabsRoot :model-value="tab" class="page" @update:model-value="choose">
    <TabsList v-if="tabs.length > 1" class="tabs" :aria-label="label">
      <TabsIndicator class="indicator" />
      <TabsTrigger
        v-for="{ value, title } in tabs"
        :key="value"
        :value="value"
        class="tab"
        :data-test="`tab-${value}`"
      >
        {{ title }}
      </TabsTrigger>
    </TabsList>
    <TabsContent v-for="{ value } in tabs" :key="value" :value="value">
      <slot :name="value" />
    </TabsContent>
  </TabsRoot>
</template>

<style scoped>
.page {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}

.tabs {
  position: relative;
  display: inline-flex;
  justify-self: start;
  padding: 2px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
}

.tab {
  position: relative;
  z-index: 1;
  height: 32px;
  padding: 0 14px;
  border: 0;
  background: none;
  color: var(--ink-2);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
}

.tab[data-state='active'] {
  color: var(--accent-ink);
  font-weight: 600;
}

.indicator {
  position: absolute;
  top: 2px;
  bottom: 2px;
  left: 0;
  width: var(--reka-tabs-indicator-size);
  translate: var(--reka-tabs-indicator-position) 0;
  border-radius: 6px;
  background: var(--accent);
  transition:
    width 0.2s,
    translate 0.2s;
}

@media (prefers-reduced-motion: reduce) {
  .indicator {
    transition: none;
  }
}
</style>
