<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The history as in mockup 1: a chart per quantity, the relays below, one time window for
  all of them. The span (1 hour to 30 days) is chosen above; a marked stretch, or two
  fingers on the phone, zooms in, and the zoomed window loads in finer detail.
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { relay, type RelayKey } from '@/components/overview/relays'
import { useFormat } from '@/composables/useFormat'

import LineChart, { type Line } from './LineChart.vue'
import RelayStrips from './RelayStrips.vue'
import {
  hasValues,
  lastValue,
  liveValue,
  SPANS,
  useHistory,
  withGaps,
  type Measurements,
} from './useHistory'

export type Kind = 'temperature' | 'humidity' | 'relays' | 'weight' | 'meat'

const props = withDefaults(
  defineProps<{
    kinds: Kind[]
    /** Smaller, for the overview. */
    compact?: boolean
    /** The heading "Verlauf"; not on the history page, which has it as its title. */
    heading?: boolean
    /** Relays always shown; others only when they switched in the window. */
    mainRelays?: RelayKey[]
    /** How many scales and probes the cabinet has (from the status). */
    scales?: number
    probes?: number
  }>(),
  {
    compact: false,
    heading: true,
    mainRelays: () => ['cooling', 'heating', 'humidifier', 'circulation_fan', 'exhaust_fan'],
    scales: 0,
    probes: 0,
  },
)

const ALL_RELAYS: RelayKey[] = [
  'cooling',
  'heating',
  'humidifier',
  'dehumidifier',
  'circulation_fan',
  'exhaust_fan',
  'light',
  'uv',
]
/** Below this width the values move above the chart (see the container query below). */
const NARROW_PX = 560
const PROBE_DASHES = [undefined, [6, 3], [2, 3], [8, 3, 2, 3]]

const { t } = useI18n()
const format = useFormat()
const history = useHistory()
const root = ref<HTMLElement>()
const cursor = ref<number | null>(null)
const sync = `history-${Math.random().toString(36).slice(2)}`

const m = computed(() => {
  const series = history.measurements.value
  return series ? withGaps(series) : null
})
const x = computed(() => m.value?.ts ?? [])
const bucket = computed(() => m.value?.bucket_s ?? 60)
const height = computed(() => (props.compact ? 128 : 170))

type Column = keyof Omit<Measurements, 'start' | 'end' | 'bucket_s' | 'ts'>
const column = (name: Column) => m.value?.[name] ?? []

/** The value under the cursor; else, following now, the live one (as in the cabinet beside). */
function shown(name: Column): number | null {
  const values = column(name)
  if (cursor.value !== null) return values[cursor.value] ?? null
  if (history.following.value) {
    const now = liveValue(name, history.status.value)
    if (now !== undefined) return now
  }
  return lastValue(values)
}

function climateLines(inside: Column, outside: Column, setpoint: Column, color: string): Line[] {
  const lines: Line[] = []
  if (hasValues(column(setpoint)))
    lines.push({
      label: t('history.setpoint'),
      values: column(setpoint),
      color: '--ink-2',
      width: 1.3,
      dash: [5, 4],
    })
  if (hasValues(column(outside)))
    lines.push({
      label: t('history.outside'),
      values: column(outside),
      color: '--ink-3',
      width: 1.25,
    })
  lines.push({ label: t('history.inside'), values: column(inside), color, width: 2 })
  return lines
}

const weights = computed(() =>
  ([1, 2] as const)
    .filter((n) => n <= props.scales || hasValues(column(`weight_${n}`)))
    .map((n) => ({ n, column: `weight_${n}` as Column })),
)
const probes = computed(() =>
  ([1, 2, 3, 4] as const)
    .filter((n) => n <= props.probes || hasValues(column(`meat_${n}`)))
    .map((n) => ({ n, column: `meat_${n}` as Column })),
)

const rows = computed(() => {
  const found = []
  for (const kind of props.kinds) {
    if (kind === 'temperature')
      found.push({
        kind,
        title: t('history.temperature'),
        color: '--temp',
        digits: 1,
        unit: '°C',
        lines: climateLines('temperature', 'temperature_ext', 'setpoint_temperature', '--temp'),
        main: 'temperature' as Column,
        setpoint: 'setpoint_temperature' as Column,
        outside: 'temperature_ext' as Column,
        floor: [0, 30] as [number, number],
      })
    if (kind === 'humidity')
      found.push({
        kind,
        title: t('history.humidity'),
        color: '--hum',
        digits: 0,
        unit: '%',
        lines: climateLines('humidity', 'humidity_ext', 'setpoint_humidity', '--hum'),
        main: 'humidity' as Column,
        setpoint: 'setpoint_humidity' as Column,
        outside: 'humidity_ext' as Column,
        floor: [0, 100] as [number, number],
      })
    if (kind === 'weight' && weights.value.length)
      found.push({
        kind,
        title: t('history.weight'),
        color: '--weight',
        digits: 0,
        unit: 'g',
        lines: weights.value.map(({ n, column: name }): Line => ({
          label: t('overview.scale', { n }),
          values: column(name),
          color: '--weight',
          dash: n === 2 ? [6, 3] : undefined,
        })),
        parts: weights.value.map(({ n, column: name }) => ({
          name: t('overview.scale', { n }),
          column: name,
        })),
        floor: [0, 1000] as [number, number],
      })
    if (kind === 'meat' && probes.value.length)
      found.push({
        kind,
        title: t('history.meat'),
        color: '--accent',
        digits: 1,
        unit: '°C',
        lines: probes.value.map(({ n, column: name }): Line => ({
          label: t('overview.probe', { n }),
          values: column(name),
          color: '--accent',
          dash: PROBE_DASHES[n - 1],
        })),
        parts: probes.value.map(({ n, column: name }) => ({
          name: t('overview.probe', { n }),
          column: name,
        })),
        floor: [0, 30] as [number, number],
      })
  }
  return found
})

const relayRows = computed(() => {
  const series = history.relays.value?.relays ?? {}
  return ALL_RELAYS.filter(
    (key) => props.mainRelays.includes(key) || (series[key] ?? []).some((share) => share > 0),
  ).map((key) => ({ key, values: series[key] ?? [], icon: relay(key).icon }))
})
const showRelays = computed(() => props.kinds.includes('relays'))
/** The lowest chart carries the time labels. */
const lastKind = computed(() => (showRelays.value ? 'relays' : rows.value.at(-1)?.kind))

const defrosting = computed(() => column('defrosting'))
const anyDefrost = computed(() => defrosting.value.some((share) => (share ?? 0) > 0))
const anySetpoint = computed(
  () => hasValues(column('setpoint_temperature')) || hasValues(column('setpoint_humidity')),
)
const anyOutside = computed(
  () => hasValues(column('temperature_ext')) || hasValues(column('humidity_ext')),
)
const empty = computed(() => m.value !== null && x.value.length === 0)

const value = (number: number | null, digits: number) =>
  number === null
    ? t('overview.noValue')
    : digits === 0
      ? format.humidity(number)
      : format.temperature(number)

const windowText = computed(() => {
  if (cursor.value !== null && x.value[cursor.value] !== undefined)
    return format.moment(x.value[cursor.value]!)
  const [from, to] = history.window.value
  return t('history.window', { from: format.dayTime(from), to: format.dayTime(to) })
})

function onCursor(index: number | null): void {
  cursor.value = index
}

onMounted(() => {
  // about one value per pixel of the charts
  // (on a narrow screen the values sit above the chart, which then has the whole width)
  const width = root.value?.clientWidth ?? 600
  const side = width < NARROW_PX ? 0 : props.compact ? 170 : 190
  history.points.value = Math.max(width - side, 100)
  void history.load()
})
</script>

<template>
  <section ref="root" class="history" :class="{ compact }" data-test="history">
    <header class="head">
      <h2 :class="{ 'visually-hidden': !heading }">{{ t('history.title') }}</h2>
      <ul class="legend">
        <li v-if="anySetpoint">
          <i class="dash" aria-hidden="true"></i>{{ t('history.setpoint') }}
        </li>
        <li v-if="anyOutside"><i class="thin" aria-hidden="true"></i>{{ t('history.outside') }}</li>
        <li v-if="anyDefrost"><i class="box" aria-hidden="true"></i>{{ t('history.defrost') }}</li>
      </ul>
      <div class="seg" role="group" :aria-label="t('history.span')">
        <button
          v-for="span in SPANS"
          :key="span.key"
          type="button"
          :aria-pressed="history.following.value && history.span.value === span.seconds"
          :class="{ on: history.following.value && history.span.value === span.seconds }"
          :data-test="`span-${span.key}`"
          @click="history.setSpan(span.seconds)"
        >
          {{ t(`history.spans.${span.key}`) }}
        </button>
      </div>
    </header>

    <p class="when">
      <span data-test="window">{{ windowText }}</span>
      <button
        v-if="!history.following.value"
        type="button"
        class="btn sm"
        data-test="reset"
        @click="history.reset()"
      >
        {{ t('history.reset') }}
      </button>
      <span v-else class="hint">{{ t('history.hint') }}</span>
    </p>

    <p v-if="history.problem.value" class="problem" role="alert">{{ history.problem.value }}</p>
    <p v-else-if="empty" class="hint none">{{ t('history.none') }}</p>

    <template v-if="m">
      <div v-for="row in rows" :key="row.kind" class="row" :data-test="`chart-${row.kind}`">
        <div class="side">
          <p class="k"><i :style="{ background: `var(${row.color})` }"></i>{{ row.title }}</p>
          <template v-if="'main' in row && row.main">
            <p class="v">
              {{ value(shown(row.main), row.digits) }}<span>{{ row.unit }}</span>
            </p>
            <p v-if="shown(row.setpoint) !== null" class="s">
              {{
                t('overview.setpoint', {
                  value: `${value(shown(row.setpoint), row.digits)} ${row.unit}`,
                })
              }}
            </p>
            <p v-if="shown(row.outside) !== null" class="s">
              {{
                t('history.outsideValue', {
                  value: `${value(shown(row.outside), row.digits)} ${row.unit}`,
                })
              }}
            </p>
          </template>
          <dl v-else-if="'parts' in row && row.parts" class="parts">
            <div v-for="part in row.parts" :key="part.name">
              <dt>{{ part.name }}</dt>
              <dd>{{ value(shown(part.column), row.digits) }} {{ row.unit }}</dd>
            </div>
          </dl>
        </div>
        <LineChart
          :x="x"
          :lines="row.lines"
          :window="history.window.value"
          :digits="row.digits"
          :height="height"
          :bucket="bucket"
          :shade="row.kind === 'temperature' || row.kind === 'humidity' ? defrosting : undefined"
          :shade-label="t('history.defrost')"
          :time-labels="lastKind === row.kind"
          :sync="sync"
          :floor="row.floor"
          @zoom="history.setZoom"
          @reset="history.reset()"
          @cursor="onCursor"
        />
      </div>
    </template>

    <div v-if="showRelays && history.relays.value" class="row relays" data-test="chart-relays">
      <ul class="labels">
        <li v-for="row in relayRows" :key="row.key">
          <component :is="row.icon" aria-hidden="true" :title="t(`relays.${row.key}`)" />
          <span class="name">{{ t(`relays.${row.key}`) }}</span>
        </li>
      </ul>
      <RelayStrips
        :x="history.relays.value.ts"
        :rows="relayRows"
        :bucket="history.relays.value.bucket_s"
        :window="history.window.value"
        :sync="sync"
        time-labels
        @zoom="history.setZoom"
        @reset="history.reset()"
      />
    </div>
  </section>
</template>

<style scoped>
.history {
  display: grid;
  gap: 6px;
  padding: 16px 22px 14px;
  container-type: inline-size;
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
}

h2 {
  font-size: 16px;
  font-weight: 650;
}

.legend {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 4px 16px;
  color: var(--ink-2);
  font-size: 12.5px;
}

.legend li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.legend .dash {
  width: 18px;
  border-top: 1.5px dashed var(--ink-2);
}

.legend .thin {
  width: 18px;
  border-top: 1.25px solid var(--ink-3);
}

.legend .box {
  width: 16px;
  height: 10px;
  border: 1px solid var(--line);
  border-radius: 2px;
  background: var(--surface-2);
}

.seg {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface);
}

.seg button {
  padding: 4px 11px;
  border: 0;
  border-radius: 6px;
  background: none;
  color: var(--ink-2);
  font: inherit;
  font-size: 12.5px;
  font-weight: 550;
  cursor: pointer;
}

.seg button.on {
  background: var(--ink);
  color: var(--on-ink);
}

.when {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  min-height: 30px;
  color: var(--ink-2);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

.when .hint {
  color: var(--ink-3);
}

.none {
  padding: 24px 0;
}

.row {
  display: grid;
  grid-template-columns: 128px minmax(0, 1fr);
  align-items: start;
  margin-top: 6px;
}

.side {
  padding-top: 6px;
}

.k {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--ink-2);
  font-size: 13px;
}

.k i {
  width: 14px;
  height: 3px;
  border-radius: 2px;
}

.v {
  margin-top: 4px;
  font-size: 30px;
  font-stretch: 75%;
  font-weight: 450;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.v span {
  margin-left: 2px;
  color: var(--ink-2);
  font-size: 15px;
  font-stretch: 95%;
}

.s {
  color: var(--ink-2);
  font-size: 12.5px;
}

.parts {
  display: grid;
  gap: 2px;
  margin-top: 6px;
  font-size: 12.5px;
}

.parts dt {
  color: var(--ink-2);
}

.parts dd {
  font-size: 16px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.relays {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}

.labels {
  display: grid;
  color: var(--ink-2);
  font-size: 12.5px;
}

.labels li {
  display: flex;
  align-items: center;
  gap: 7px;
  height: 22px;
  overflow: hidden;
  white-space: nowrap;
}

.labels .lucide {
  flex: none;
  width: 14px;
  height: 14px;
  color: var(--ink-3);
}

.compact .v {
  font-size: 26px;
}

/* narrow (phone): the values above their chart */
@container (width < 560px) {
  .history {
    padding: 14px 12px 12px;
  }

  .row {
    grid-template-columns: 1fr;
  }

  .side {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 12px;
    padding: 0 4px 2px;
  }

  .v {
    font-size: 22px;
  }

  .parts {
    display: flex;
    gap: 12px;
  }

  /* the relays only with their icon, so that all charts start at the same place */
  .relays {
    grid-template-columns: 22px minmax(0, 1fr);
  }

  .row:not(.relays) .line-chart {
    margin-left: 22px;
  }

  .labels .name {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
}
</style>
