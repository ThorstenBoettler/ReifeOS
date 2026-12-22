<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The phases of a program (mockup 2): one line each, the running one marked. A line opens
  for changes; the menu at its end moves, copies or removes it. On a narrow screen each
  phase is a card.
-->
<script setup lang="ts">
import { ChevronDown, ChevronUp, Copy, Ellipsis, Pencil, Plus, Trash2 } from '@lucide/vue'
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuPortal,
  DropdownMenuRoot,
  DropdownMenuTrigger,
} from 'reka-ui'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import PhaseEditor from './PhaseEditor.vue'
import { newPhase, usePhaseText, type Phase } from './phases'

defineProps<{
  /** The phase (from 0) the program is in while it runs. */
  current?: number | null
}>()
const phases = defineModel<Phase[]>({ required: true })
const { t } = useI18n()
const text = usePhaseText()
const open = ref<number | null>(null)

function toggle(index: number): void {
  open.value = open.value === index ? null : index
}

function change(index: number, phase: Phase): void {
  phases.value = phases.value.map((old, i) => (i === index ? phase : old))
}

function move(index: number, by: -1 | 1): void {
  const to = index + by
  if (to < 0 || to >= phases.value.length) return
  const next = [...phases.value]
  ;[next[index], next[to]] = [next[to]!, next[index]!]
  phases.value = next
  if (open.value === index) open.value = to
}

function copy(index: number): void {
  const next = [...phases.value]
  next.splice(index + 1, 0, { ...phases.value[index]! })
  phases.value = next
  open.value = index + 1
}

function remove(index: number): void {
  if (phases.value.length < 2) return
  phases.value = phases.value.filter((_, i) => i !== index)
  open.value = null
}

function add(): void {
  // the model takes the new list only on the next tick
  const next = [...phases.value, newPhase()]
  phases.value = next
  open.value = next.length - 1
}
</script>

<template>
  <div class="phases">
    <div class="head" aria-hidden="true">
      <span></span>
      <span>{{ t('programs.columns.comment') }}</span>
      <span>{{ t('programs.columns.duration_hours') }}</span>
      <span>{{ t('programs.columns.temperature') }}</span>
      <span>{{ t('programs.columns.humidity') }}</span>
      <span>{{ t('programs.columns.circulation') }}</span>
      <span>{{ t('programs.columns.exhaust') }}</span>
      <span>{{ t('programs.columns.mode') }}</span>
      <span></span>
    </div>
    <ol>
      <li
        v-for="(phase, index) in phases"
        :key="index"
        :class="{ now: index === current, open: open === index }"
        :data-test="`phase-${index + 1}`"
      >
        <div class="line">
          <span class="n" aria-hidden="true">{{ index + 1 }}</span>
          <button type="button" class="name" :aria-expanded="open === index" @click="toggle(index)">
            {{ text.name(phase, index) }}
            <span v-if="index === current" class="badge">{{ t('programs.running') }}</span>
          </button>
          <span class="v l"
            ><span class="visually-hidden">{{ t('programs.columns.duration_hours') }}: </span>
            {{ text.duration(phase.duration_hours) }}
          </span>
          <span class="v l"
            ><span class="visually-hidden">{{ t('programs.columns.temperature') }}: </span>
            {{ text.temperature(phase.temperature) }}
          </span>
          <span class="v r"
            ><span class="visually-hidden">{{ t('programs.columns.humidity') }}: </span>
            {{ text.humidity(phase.humidity) }}
          </span>
          <span class="v l"
            ><span class="visually-hidden">{{ t('programs.columns.circulation') }}: </span>
            {{ text.fan(phase.circulation_duration_s, phase.circulation_period_s) }}
          </span>
          <span class="v r"
            ><span class="visually-hidden">{{ t('programs.columns.exhaust') }}: </span>
            {{ text.fan(phase.exhaust_duration_s, phase.exhaust_period_s) }}
          </span>
          <span class="v r"
            ><span class="visually-hidden">{{ t('programs.columns.mode') }}: </span
            >{{ text.mode(phase.mode) }}</span
          >
          <span class="compact">
            <span>
              {{ text.duration(phase.duration_hours) }} ·
              {{ text.temperature(phase.temperature) }} · {{ text.humidity(phase.humidity) }} ·
              {{ text.mode(phase.mode) }}
            </span>
            <span>
              {{ t('programs.columns.circulation') }}
              {{ text.fan(phase.circulation_duration_s, phase.circulation_period_s) }}
            </span>
            <span>
              {{ t('programs.columns.exhaust') }}
              {{ text.fan(phase.exhaust_duration_s, phase.exhaust_period_s) }}
            </span>
          </span>
          <DropdownMenuRoot>
            <DropdownMenuTrigger
              class="btn ghost sm more"
              :aria-label="t('programs.phaseMenu', { n: index + 1 })"
            >
              <Ellipsis aria-hidden="true" />
            </DropdownMenuTrigger>
            <DropdownMenuPortal>
              <DropdownMenuContent class="menu panel" align="end" :side-offset="4">
                <DropdownMenuItem class="item" @select="toggle(index)">
                  <Pencil aria-hidden="true" />{{ t('programs.edit') }}
                </DropdownMenuItem>
                <DropdownMenuItem class="item" :disabled="index === 0" @select="move(index, -1)">
                  <ChevronUp aria-hidden="true" />{{ t('programs.up') }}
                </DropdownMenuItem>
                <DropdownMenuItem
                  class="item"
                  :disabled="index === phases.length - 1"
                  @select="move(index, 1)"
                >
                  <ChevronDown aria-hidden="true" />{{ t('programs.down') }}
                </DropdownMenuItem>
                <DropdownMenuItem class="item" @select="copy(index)">
                  <Copy aria-hidden="true" />{{ t('programs.copyPhase') }}
                </DropdownMenuItem>
                <DropdownMenuItem
                  class="item danger"
                  :disabled="phases.length < 2"
                  @select="remove(index)"
                >
                  <Trash2 aria-hidden="true" />{{ t('programs.removePhase') }}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenuPortal>
          </DropdownMenuRoot>
        </div>
        <PhaseEditor
          v-if="open === index"
          class="edit"
          :phase="phase"
          :n="index + 1"
          @change="change(index, $event)"
        />
      </li>
    </ol>
    <button type="button" class="btn ghost add" data-test="add-phase" @click="add">
      <Plus aria-hidden="true" />{{ t('programs.addPhase') }}
    </button>
  </div>
</template>

<style scoped>
.phases {
  container-type: inline-size;
}

.head,
.line {
  display: grid;
  grid-template-columns:
    28px minmax(110px, 1.3fr) minmax(70px, 0.7fr) minmax(70px, 0.7fr) minmax(60px, 0.6fr)
    minmax(110px, 1.2fr) minmax(110px, 1.2fr) minmax(130px, 1.4fr) 36px;
  align-items: center;
  gap: 10px;
}

.head {
  padding: 0 8px 8px;
  border-bottom: 1px solid var(--line);
  color: var(--ink-2);
  font-size: 12.5px;
  font-weight: 550;
}

ol {
  margin: 0;
  padding: 0;
  list-style: none;
}

li {
  border-bottom: 1px solid var(--line);
}

.line {
  min-height: 50px;
  padding: 6px 8px;
}

li.now {
  box-shadow: inset 3px 0 0 var(--accent);
}

li.open {
  background: var(--surface-2);
}

.n {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--ink-3);
  color: var(--surface);
  font-size: 12px;
  font-weight: 650;
}

.now .n {
  background: var(--accent);
}

.name {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--ink);
  font: inherit;
  font-weight: 550;
  text-align: left;
  cursor: pointer;
}

.badge {
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.v {
  color: var(--ink);
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.more {
  padding: 0 8px;
}

.edit {
  padding: 4px 12px 16px 46px;
}

.add {
  margin-top: 8px;
}

.menu {
  z-index: 30;
  min-width: 190px;
  padding: 6px;
  box-shadow: var(--shadow);
}

.item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  font-size: 14px;
  cursor: pointer;
  outline: none;
}

.item[data-highlighted] {
  background: var(--surface-2);
}

.item[data-disabled] {
  opacity: 0.45;
  cursor: default;
}

.item.danger {
  color: var(--danger);
}

.item .lucide {
  width: 16px;
  height: 16px;
}

.compact {
  display: none;
}

/* Narrow: one card per phase, the values in short lines */
@container (width < 760px) {
  .head,
  .v {
    display: none;
  }

  .line {
    grid-template-columns: 28px minmax(0, 1fr) 36px;
    gap: 2px 10px;
    padding: 10px 6px;
  }

  .more {
    grid-row: 1;
    grid-column: 3;
  }

  .compact {
    display: grid;
    grid-row: 2;
    grid-column: 2 / 4;
    gap: 2px;
    color: var(--ink-2);
    font-size: 13.5px;
  }

  .edit {
    padding: 4px 10px 14px;
  }
}
</style>
