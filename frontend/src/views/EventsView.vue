<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Ereignisse": the events of the cabinet, and the service's log for looking
  into problems. Pi-Ager's page "Logs" had both as files.
-->
<script setup lang="ts">
import { TabsContent, TabsIndicator, TabsList, TabsRoot, TabsTrigger } from 'reka-ui'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import EventList from '@/components/events/EventList.vue'
import LogPanel from '@/components/events/LogPanel.vue'
import { useLive } from '@/stores/live'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
// the live connection, for new events while the page is open
useLive()

const TABS = ['events', 'log'] as const
type Tab = (typeof TABS)[number]

/** In the address (`?tab=log`), so that the log can be linked and the back button works. */
const tab = computed<Tab>({
  get: () => (route.query.tab === 'log' ? 'log' : 'events'),
  set: (value) => void router.replace({ query: value === 'log' ? { tab: 'log' } : {} }),
})

function choose(value: string | number): void {
  if (TABS.includes(value as Tab)) tab.value = value as Tab
}
</script>

<template>
  <TabsRoot :model-value="tab" class="page" @update:model-value="choose">
    <TabsList class="tabs" :aria-label="t('pages.events.title')">
      <TabsIndicator class="indicator" />
      <TabsTrigger value="events" class="tab" data-test="tab-events">
        {{ t('events.title') }}
      </TabsTrigger>
      <TabsTrigger value="log" class="tab" data-test="tab-log">
        {{ t('events.log.title') }}
      </TabsTrigger>
    </TabsList>
    <TabsContent value="events">
      <EventList />
    </TabsContent>
    <TabsContent value="log">
      <LogPanel />
    </TabsContent>
  </TabsRoot>
</template>

<style scoped>
.page {
  display: grid;
  gap: 16px;
  max-width: 60rem;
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
