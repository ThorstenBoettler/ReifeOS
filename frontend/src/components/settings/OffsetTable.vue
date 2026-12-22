<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  A table of offsets by setpoint (Pi-Ager's control parameters): a row applies from its
  setpoint temperature up to the next one. Rows can be added and removed; one must stay.
-->
<script setup lang="ts">
import { Plus, Trash2 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import NumberInput from '@/components/form/NumberInput.vue'

import type { Column } from './fields'

type Row = Record<string, number>

const props = defineProps<{ label: string; first: Column; columns: Column[]; path: string }>()
const rows = defineModel<Row[]>({ required: true })
const { t } = useI18n()

const all = computed(() => [props.first, ...props.columns])
const ascending = computed(() =>
  rows.value.every(
    (row, i) => i === 0 || row[props.first.key]! > rows.value[i - 1]![props.first.key]!,
  ),
)

function header(column: Column): string {
  const name = t(`settings.columns.${column.key}`)
  return column.unit ? `${name} (${column.unit})` : name
}

function set(index: number, key: string, value: number | null): void {
  if (value === null) return
  rows.value = rows.value.map((row, i) => (i === index ? { ...row, [key]: value } : row))
}

function add(): void {
  const last = rows.value.at(-1)
  if (!last) return
  const key = props.first.key
  rows.value = [...rows.value, { ...last, [key]: Math.min(last[key]! + 4, props.first.max ?? 70) }]
}

function remove(index: number): void {
  if (rows.value.length > 1) rows.value = rows.value.filter((_, i) => i !== index)
}
</script>

<template>
  <div class="offsets">
    <table :aria-label="label">
      <thead>
        <tr>
          <th v-for="column in all" :key="column.key" scope="col">{{ header(column) }}</th>
          <th scope="col">
            <span class="visually-hidden">{{ t('settings.removeRow') }}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, index) in rows" :key="index">
          <td v-for="column in all" :key="column.key">
            <NumberInput
              class="cell"
              :model-value="row[column.key] ?? null"
              :label="`${header(column)}, ${t('settings.row', { n: index + 1 })}`"
              :min="column.min"
              :max="column.max"
              :step="column.step ?? 1"
              :digits="column.digits ?? 0"
              @update:model-value="set(index, column.key, $event)"
            />
          </td>
          <td>
            <button
              type="button"
              class="btn ghost sm icon"
              :disabled="rows.length < 2"
              :aria-label="t('settings.removeRowN', { n: index + 1 })"
              @click="remove(index)"
            >
              <Trash2 aria-hidden="true" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="!ascending" class="problem" role="alert">{{ t('settings.ascending') }}</p>
    <button type="button" class="btn ghost sm" :data-test="`add-${path}`" @click="add">
      <Plus aria-hidden="true" />
      {{ t('settings.addRow') }}
    </button>
  </div>
</template>

<style scoped>
.offsets {
  display: grid;
  justify-items: start;
  gap: 8px;
  overflow-x: auto;
}

table {
  border-collapse: collapse;
}

th {
  padding: 0 6px 4px 0;
  color: var(--ink-2);
  font-size: 12.5px;
  font-weight: 550;
  text-align: right;
  vertical-align: bottom;
}

td {
  padding: 2px 6px 2px 0;
}

.cell :deep(.input) {
  width: 5.2em;
  padding-right: 10px;
}

.icon {
  padding: 6px;
}
</style>
