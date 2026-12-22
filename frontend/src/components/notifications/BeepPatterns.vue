<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The beep sequences of the buzzer (Pi-Ager's "Alarm"): how many beeps, how long each is
  on and off, and the pause after the sequence. Removing one also takes it from the events.
-->
<script setup lang="ts">
import { Plus, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import NumberInput from '@/components/form/NumberInput.vue'

import { addPattern, dropPattern, useDeliveryText, type BeepPattern, type Buzzer } from './events'

const props = defineProps<{ buzzer: Buzzer }>()
const { t } = useI18n()
const text = useDeliveryText()

const KEYS = ['repeat', 'on_s', 'off_s', 'pause_s'] as const
type Key = (typeof KEYS)[number]
const LIMITS: Record<Key, { min: number; max: number; digits: number; step: number }> = {
  repeat: { min: 1, max: 20, digits: 0, step: 1 },
  on_s: { min: 0.05, max: 10, digits: 1, step: 0.1 },
  off_s: { min: 0, max: 10, digits: 1, step: 0.1 },
  pause_s: { min: 0, max: 10, digits: 1, step: 0.1 },
}

const fresh = ref('')
const names = computed(() => Object.keys(props.buzzer.patterns))
const uses = (name: string) => Object.values(props.buzzer.events).filter((n) => n === name).length
const taken = computed(() => names.value.includes(fresh.value.trim()))

function value(pattern: BeepPattern, key: Key): number {
  return pattern[key] ?? (key === 'repeat' ? 3 : 0.5)
}

function set(name: string, key: Key, next: number | null): void {
  const pattern = props.buzzer.patterns[name]
  if (pattern && next !== null) pattern[key] = next
}

function add(): void {
  const name = fresh.value.trim()
  if (!name || taken.value) return
  addPattern(props.buzzer, name)
  fresh.value = ''
}
</script>

<template>
  <div class="patterns">
    <div v-for="name in names" :key="name" class="pattern" :data-test="`pattern-${name}`">
      <p class="name">
        {{ text.pattern(name) }}
        <span v-if="uses(name)" class="uses">{{ t('notifications.patternUses', uses(name)) }}</span>
      </p>
      <div class="values">
        <div v-for="key in KEYS" :key="key" class="value">
          <label class="label" :for="`pattern-${name}-${key}`">
            {{ t(`notifications.beep.${key}`) }}
          </label>
          <NumberInput
            :id="`pattern-${name}-${key}`"
            :model-value="value(buzzer.patterns[name]!, key)"
            :label="`${text.pattern(name)}: ${t(`notifications.beep.${key}`)}`"
            :min="LIMITS[key].min"
            :max="LIMITS[key].max"
            :digits="LIMITS[key].digits"
            :step="LIMITS[key].step"
            :unit="key === 'repeat' ? '' : 's'"
            @update:model-value="set(name, key, $event)"
          />
        </div>
      </div>
      <button
        type="button"
        class="btn sm ghost remove"
        :data-test="`remove-pattern-${name}`"
        @click="dropPattern(buzzer, name)"
      >
        <Trash2 aria-hidden="true" />
        <span class="visually-hidden">{{
          t('notifications.removePattern', { name: text.pattern(name) })
        }}</span>
      </button>
    </div>
    <form class="add" @submit.prevent="add">
      <label class="label" for="pattern-new">{{ t('notifications.newPattern') }}</label>
      <div class="add-row">
        <input
          id="pattern-new"
          v-model="fresh"
          class="input"
          maxlength="40"
          autocomplete="off"
          :aria-invalid="taken"
        />
        <button
          type="submit"
          class="btn sm"
          :disabled="!fresh.trim() || taken"
          data-test="add-pattern"
        >
          <Plus aria-hidden="true" />
          {{ t('notifications.addPattern') }}
        </button>
      </div>
      <p v-if="taken" class="hint" role="alert">{{ t('notifications.patternTaken') }}</p>
    </form>
  </div>
</template>

<style scoped>
.patterns {
  container-type: inline-size;
  display: grid;
  gap: 4px;
  padding: 0 20px 16px;
}

.pattern {
  display: grid;
  grid-template-columns: 9rem 1fr auto;
  align-items: end;
  gap: 8px 16px;
  padding: 12px 0;
  border-bottom: 1px solid var(--line);
}

.name {
  align-self: center;
  margin: 0;
  font-weight: 600;
}

.uses {
  display: block;
  color: var(--ink-3);
  font-size: 13px;
  font-weight: 500;
}

.values {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px 12px;
}

.value {
  display: grid;
  gap: 4px;
}

.add {
  display: grid;
  gap: 4px;
  padding-top: 12px;
}

.add-row {
  display: flex;
  gap: 8px;
  max-width: 26rem;
}

.add-row .input {
  flex: 1;
}

@container (width < 560px) {
  .pattern {
    grid-template-columns: 1fr auto;
  }

  .values {
    grid-column: 1 / -1;
    grid-row: 2;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
