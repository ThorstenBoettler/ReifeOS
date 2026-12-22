<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- All relays as tiles on the phone; a dark tile is on (mockup 3). -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import type { Status } from '@/stores/live'

import { RELAYS } from './relays'

defineProps<{ status: Status | null }>()
const { t } = useI18n()
</script>

<template>
  <section aria-labelledby="relays-title">
    <h2 id="relays-title" class="visually-hidden">{{ t('overview.relaysTitle') }}</h2>
    <ul class="tiles">
      <li
        v-for="entry in RELAYS"
        :key="entry.key"
        class="tile"
        :class="{ on: status?.relays[entry.key] }"
        :data-test="`tile-${entry.key}`"
      >
        <component :is="entry.icon" aria-hidden="true" />
        <span class="n">{{ t(`relays.${entry.key}`) }}</span>
        <span class="st">{{ status?.relays[entry.key] ? t('relays.on') : t('relays.off') }}</span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.tile {
  display: grid;
  padding: 10px 10px 9px;
  border-radius: 14px;
  background: var(--surface);
}

.tile .lucide {
  width: 18px;
  height: 18px;
  color: var(--ink-3);
}

.n {
  margin-top: 6px;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.st {
  font-size: 12px;
  color: var(--ink-2);
}

.tile.on {
  background: var(--ink);
  color: var(--on-ink);
}

.tile.on .lucide,
.tile.on .st {
  color: var(--on-ink);
  opacity: 0.85;
}
</style>
