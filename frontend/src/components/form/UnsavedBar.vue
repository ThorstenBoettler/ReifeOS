<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The bar for unsaved changes (mockup 2): it stays at the bottom of the screen while there
  are any, says what changed and saves or discards it. After saving it says whether that
  worked. A running program that sets the changed values again gets its hint here, with
  the switch to save them in its phase as well. Leaving the page with unsaved changes
  asks first.
-->
<script setup lang="ts">
import { Check, CircleAlert } from '@lucide/vue'
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
} from 'reka-ui'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

import type { Outcome } from './outcome'
import ToggleSwitch from './ToggleSwitch.vue'

const props = defineProps<{
  dirty: boolean
  summary: string
  busy?: boolean
  outcome?: Outcome | null
  /** The running program's hint; with `phaseLabel` it also offers to save in its phase. */
  programHint?: string
  phaseLabel?: string
}>()
const inPhase = defineModel<boolean>('inPhase', { default: false })
const emit = defineEmits<{ save: []; discard: [] }>()
const { t } = useI18n()

// leaving with unsaved changes
const leaving = ref(false)
let answer: ((leave: boolean) => void) | null = null

function ask(): true | Promise<boolean> {
  if (!props.dirty) return true
  leaving.value = true
  return new Promise<boolean>((resolve) => (answer = resolve))
}
onBeforeRouteLeave(ask)
// the same page with another query, e.g. another program
onBeforeRouteUpdate(ask)

function decide(leave: boolean): void {
  leaving.value = false
  answer?.(leave)
  answer = null
}

/** Closed without a button (Escape): stay. Later, so that a button's own choice wins. */
function closed(open: boolean): void {
  if (!open) setTimeout(() => decide(false))
}

function warn(event: BeforeUnloadEvent): void {
  if (props.dirty) event.preventDefault()
}
onMounted(() => window.addEventListener('beforeunload', warn))
onBeforeUnmount(() => window.removeEventListener('beforeunload', warn))
</script>

<template>
  <div
    v-if="dirty || outcome"
    class="unsaved panel"
    :class="{ ok: !dirty && outcome?.ok }"
    data-test="unsaved"
  >
    <template v-if="dirty">
      <p class="what">
        <span class="dot" aria-hidden="true"></span>
        <span>
          <strong>{{ t('form.unsaved') }}</strong> {{ summary }}
        </span>
      </p>
      <div v-if="programHint" class="program">
        <p class="hint">{{ programHint }}</p>
        <label v-if="phaseLabel" class="also">
          <ToggleSwitch v-model="inPhase" data-test="in-phase" />
          {{ phaseLabel }}
        </label>
      </div>
      <p v-if="outcome && !outcome.ok" class="problem" role="alert">
        <CircleAlert aria-hidden="true" />{{ outcome.text }}
      </p>
      <div class="buttons">
        <button type="button" class="btn" :disabled="busy" @click="emit('discard')">
          {{ t('form.discard') }}
        </button>
        <button
          type="button"
          class="btn primary"
          :disabled="busy"
          data-test="save"
          @click="emit('save')"
        >
          {{ busy ? t('form.saving') : t('form.save') }}
        </button>
      </div>
    </template>
    <p v-else-if="outcome" :role="outcome.ok ? 'status' : 'alert'" class="done">
      <Check v-if="outcome.ok" aria-hidden="true" />
      <CircleAlert v-else aria-hidden="true" />
      {{ outcome.text }}
    </p>
  </div>

  <AlertDialogRoot :open="leaving" @update:open="closed">
    <AlertDialogPortal>
      <AlertDialogOverlay class="dialog-overlay" />
      <AlertDialogContent class="dialog panel">
        <AlertDialogTitle class="title">{{ t('form.leaveTitle') }}</AlertDialogTitle>
        <AlertDialogDescription class="text">
          {{ t('form.leaveText', { summary }) }}
        </AlertDialogDescription>
        <div class="buttons">
          <AlertDialogCancel class="btn">
            {{ t('form.stay') }}
          </AlertDialogCancel>
          <AlertDialogAction class="btn primary" data-test="leave" @click="decide(true)">
            {{ t('form.leave') }}
          </AlertDialogAction>
        </div>
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>

<style scoped>
.unsaved {
  position: sticky;
  bottom: 16px;
  z-index: 4;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  margin-top: 16px;
  padding: 12px 16px;
  border: 1px solid var(--line-strong);
  box-shadow: var(--shadow);
}

.what {
  display: flex;
  flex: 1 1 280px;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.dot {
  flex: none;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--warn);
  transform: translateY(-1px);
}

.program {
  display: grid;
  flex-basis: 100%;
  gap: 8px;
  order: 3;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--surface-2);
}

.also {
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 550;
}

.problem {
  display: flex;
  flex-basis: 100%;
  align-items: flex-start;
  gap: 6px;
  order: 4;
}

.problem .lucide {
  flex: none;
  margin-top: 2px;
}

.buttons {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.done {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ok .done {
  color: var(--good);
}

@media (width < 900px) {
  .unsaved {
    bottom: calc(76px + env(safe-area-inset-bottom));
    gap: 10px;
    padding: 12px;
  }

  .buttons {
    order: 5;
    width: 100%;
  }

  .buttons .btn {
    flex: 1;
  }
}
</style>
