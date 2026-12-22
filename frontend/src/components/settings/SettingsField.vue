<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- One setting of the page "Regelung": its label, its control and a hint (see fields.ts). -->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { setValueAt, valueAt } from '@/composables/useDraft'

import { labelKey, type Field, type Values } from './fields'
import OffsetTable from './OffsetTable.vue'

const props = defineProps<{ field: Field; values: Values }>()
const i18n = useI18n()
const { t } = i18n

const id = computed(() => `setting-${props.field.path.replaceAll('.', '-')}`)
const label = computed(() => t(labelKey(props.field)))
const hint = computed(() => (props.field.hint ? t(`settings.hints.${props.field.path}`) : ''))
const wide = computed(() => props.field.kind === 'choice' || props.field.kind === 'table')

const value = computed({
  get: () => valueAt(props.values, props.field.path),
  set: (next) => setValueAt(props.values, props.field.path, next),
})

const number = computed({
  get: () => (typeof value.value === 'number' ? value.value : null),
  set: (next: number | null) => {
    if (next !== null) value.value = next
  },
})

const minutes = computed({
  get: () => (typeof value.value === 'number' ? value.value / 60 : null),
  set: (next: number | null) => {
    if (next !== null) value.value = Math.round(next * 60)
  },
})

const flag = computed({
  get: () => value.value === true,
  set: (next: boolean) => (value.value = next),
})

const choice = computed({
  get: () => value.value as number,
  set: (next: number) => (value.value = next),
})

function optionLabel(option: number): string {
  const key = `settings.options.${props.field.path}.${option}`
  return i18n.te(key) ? t(key) : t(`modes.${option}`)
}

const options = computed(() =>
  props.field.kind === 'choice'
    ? props.field.options.map((option) => ({ value: option, label: optionLabel(option) }))
    : [],
)

const time = computed({
  get: () => {
    const timer = value.value as { switch_on_hour: number; switch_on_minute: number } | undefined
    if (!timer) return ''
    const pad = (n: number) => String(n).padStart(2, '0')
    return `${pad(timer.switch_on_hour)}:${pad(timer.switch_on_minute)}`
  },
  set: (next: string) => {
    const [hour, minute] = next.split(':').map(Number)
    if (hour === undefined || minute === undefined || Number.isNaN(hour + minute)) return
    setValueAt(props.values, `${props.field.path}.switch_on_hour`, hour)
    setValueAt(props.values, `${props.field.path}.switch_on_minute`, minute)
  },
})

const rows = computed({
  get: () => value.value as Record<string, number>[],
  set: (next) => (value.value = next),
})
</script>

<template>
  <div class="field" :class="{ wide }" :data-test="`field-${field.path}`">
    <div class="text">
      <label v-if="field.kind === 'time' || field.kind === 'switch'" class="name" :for="id">
        {{ label }}
      </label>
      <span v-else :id="`${id}-label`" class="name">{{ label }}</span>
      <p v-if="hint" class="hint">{{ hint }}</p>
    </div>
    <div class="control">
      <NumberInput
        v-if="field.kind === 'number'"
        :id="id"
        v-model="number"
        :label="label"
        :min="field.min"
        :max="field.max"
        :step="field.step ?? 1"
        :digits="field.digits ?? 0"
        :unit="field.unit"
        :steppers="field.steppers"
      />
      <NumberInput
        v-else-if="field.kind === 'minutes'"
        :id="id"
        v-model="minutes"
        :label="label"
        :min="0"
        :max="field.max ?? 1440"
        unit="min"
      />
      <ToggleSwitch v-else-if="field.kind === 'switch'" :id="id" v-model="flag" />
      <ChoiceGroup
        v-else-if="field.kind === 'choice'"
        v-model="choice"
        :label="label"
        :options="options"
        :row="field.row"
      />
      <input
        v-else-if="field.kind === 'time'"
        :id="id"
        v-model.lazy="time"
        class="input time"
        type="time"
        required
      />
      <OffsetTable
        v-else-if="field.kind === 'table'"
        v-model="rows"
        :label="label"
        :first="field.first"
        :columns="field.columns"
        :path="field.path"
      />
    </div>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px 20px;
  padding: 14px 0;
  border-top: 1px solid var(--line);
}

.field:first-child {
  border-top: 0;
}

.field.wide {
  grid-template-columns: minmax(0, 1fr);
}

.name {
  font-weight: 550;
}

.hint {
  margin-top: 2px;
  font-size: 13.5px;
}

.time {
  width: 8em;
}

@media (width < 560px) {
  .field:has(.steppers) {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
