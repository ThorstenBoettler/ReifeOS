<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The history as in mockup 1: a chart per quantity, the relays below, one time window for
  all of them. The span (1 hour to 30 days) is chosen above; a marked stretch, or two
  fingers on the phone, zooms in, and the zoomed window loads in finer detail. Beside each
  chart its measurements, each with its colour and a tick to hide its line.
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { relay, type RelayKey } from '@/components/overview/relays'
import { useFormat } from '@/composables/useFormat'
import { useHiddenSeries } from '@/stores/hiddenSeries'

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
/** Room beside the charts: the values (see .row) and the y axis. */
const SIDE_PX = { compact: 192, page: 212 }

const { t } = useI18n()
const format = useFormat()
const history = useHistory()
const hiddenSeries = useHiddenSeries()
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

/** One measurement of a chart: a line, and an entry beside the chart to hide it. */
interface Series {
  column: Column
  name: string
  color: string
  width: number
}

interface Row {
  kind: Kind
  title: string
  digits: number
  unit: string
  /** The measurement shown large. */
  main?: Column
  series: Series[]
  floor: [number, number]
}

/** Setpoint and outside sensor: only where there are values, stored or live. */
const OPTIONAL: Column[] = [
  'setpoint_temperature',
  'temperature_ext',
  'setpoint_humidity',
  'humidity_ext',
]
// joined to a text, which stays the same while only the values change: the live status comes
// every few seconds and must not draw the charts again
const optional = computed(() =>
  OPTIONAL.filter(
    (name) =>
      hasValues(column(name)) ||
      (history.following.value && typeof liveValue(name, history.status.value) === 'number'),
  ).join(),
)

function climateSeries(
  inside: Column,
  outside: Column,
  setpoint: Column,
  colors: [string, string],
): Series[] {
  const all: Series[] = [
    { column: inside, name: t('history.inside'), color: colors[0], width: 2 },
    { column: outside, name: t('history.outside'), color: colors[1], width: 1.5 },
    { column: setpoint, name: t('history.setpoint'), color: '--ink', width: 1.5 },
  ]
  const there = optional.value.split(',')
  return all.filter(({ column: name }) => name === inside || there.includes(name))
}

const weights = computed(() =>
  ([1, 2] as const)
    .filter((n) => n <= props.scales || hasValues(column(`weight_${n}`)))
    .map((n): Series => ({
      column: `weight_${n}`,
      name: t('overview.scale', { n }),
      color: n === 1 ? '--weight' : '--weight-2',
      width: 2,
    })),
)
const probes = computed(() =>
  ([1, 2, 3, 4] as const)
    .filter((n) => n <= props.probes || hasValues(column(`meat_${n}`)))
    .map((n): Series => ({
      column: `meat_${n}`,
      name: t('overview.probe', { n }),
      color: `--probe-${n}`,
      width: 2,
    })),
)

const rows = computed(() => {
  const found: Row[] = []
  for (const kind of props.kinds) {
    if (kind === 'temperature')
      found.push({
        kind,
        title: t('history.temperature'),
        digits: 1,
        unit: '°C',
        main: 'temperature',
        series: climateSeries('temperature', 'temperature_ext', 'setpoint_temperature', [
          '--temp',
          '--temp-outside',
        ]),
        floor: [0, 30],
      })
    if (kind === 'humidity')
      found.push({
        kind,
        title: t('history.humidity'),
        digits: 0,
        unit: '%',
        main: 'humidity',
        series: climateSeries('humidity', 'humidity_ext', 'setpoint_humidity', [
          '--hum',
          '--hum-outside',
        ]),
        floor: [0, 100],
      })
    if (kind === 'weight' && weights.value.length)
      found.push({
        kind,
        title: t('history.weight'),
        digits: 0,
        unit: 'g',
        series: weights.value,
        floor: [0, 1000],
      })
    if (kind === 'meat' && probes.value.length)
      found.push({
        kind,
        title: t('history.meat'),
        digits: 1,
        unit: '°C',
        series: probes.value,
        floor: [0, 30],
      })
  }
  return found.map((row) => ({
    ...row,
    // the first of the list is drawn last, on top of the others
    lines: [...row.series].reverse().map((one): Line => ({
      label: one.name,
      values: column(one.column),
      color: one.color,
      width: one.width,
      hidden: hiddenSeries.hidden.has(one.column),
    })),
    empty: row.series.every((one) => hiddenSeries.hidden.has(one.column)),
  }))
})

const relayRows = computed(() => {
  const series = history.relays.value?.relays ?? {}
  return ALL_RELAYS.filter(
    (key) => props.mainRelays.includes(key) || (series[key] ?? []).some((share) => share > 0),
  ).map((key) => ({ key, values: series[key] ?? [], icon: relay(key).icon }))
})
const showRelays = computed(() => props.kinds.includes('relays'))
/** The lowest chart carries the time labels. */
const lastKind = computed(() =>
  showRelays.value ? 'relays' : rows.value.filter((row) => !row.empty).at(-1)?.kind,
)

const defrosting = computed(() => column('defrosting'))
const anyDefrost = computed(() => defrosting.value.some((share) => (share ?? 0) > 0))
const empty = computed(() => m.value !== null && x.value.length === 0)

const value = (number: number | null, digits: number) =>
  number === null
    ? t('overview.noValue')
    : digits === 0
      ? format.humidity(number)
      : format.temperature(number)

const valueWithUnit = (number: number | null, digits: number, unit: string) =>
  number === null ? value(number, digits) : `${value(number, digits)} ${unit}`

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
  const side = width < NARROW_PX ? 0 : props.compact ? SIDE_PX.compact : SIDE_PX.page
  history.points.value = Math.max(width - side, 100)
  void history.load()
})
</script>

<template>
  <section ref="root" class="history" :class="{ compact }" data-test="history">
    <header class="head">
      <h2 :class="{ 'visually-hidden': !heading }">{{ t('history.title') }}</h2>
      <ul class="legend">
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
          <p class="k">{{ row.title }}</p>
          <p v-if="row.main" class="v">
            {{ value(shown(row.main), row.digits) }}<span>{{ row.unit }}</span>
          </p>
          <ul class="series" :aria-label="t('history.lines', { title: row.title })">
            <li v-for="one in row.series" :key="one.column">
              <label
                :class="{ off: hiddenSeries.hidden.has(one.column) }"
                :style="{ '--line-color': `var(${one.color})` }"
              >
                <input
                  type="checkbox"
                  :checked="!hiddenSeries.hidden.has(one.column)"
                  :data-test="`line-${one.column}`"
                  @change="hiddenSeries.toggle(one.column)"
                />
                <span class="name">{{ one.name }}</span>
                <span v-if="one.column !== row.main" class="number">
                  {{ valueWithUnit(shown(one.column), row.digits, row.unit) }}
                </span>
              </label>
            </li>
          </ul>
        </div>
        <p v-if="row.empty" class="hint all-hidden">{{ t('history.allHidden') }}</p>
        <LineChart
          v-else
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
  grid-template-columns: 150px minmax(0, 1fr);
  align-items: start;
  margin-top: 6px;
}

.side {
  padding-top: 6px;
}

.k {
  color: var(--ink-2);
  font-size: 13px;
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

.series {
  display: grid;
  margin-top: 4px;
}

.series label {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 24px;
  padding-right: 12px;
  color: var(--ink-2);
  font-size: 12.5px;
  cursor: pointer;
}

.series label:hover .name {
  color: var(--ink);
}

/* the tick box is the key to the colour of the line */
.series input {
  flex: none;
  display: grid;
  place-content: center;
  width: 15px;
  height: 15px;
  margin: 0;
  border: 1.5px solid var(--line-color);
  border-radius: 4px;
  background: var(--line-color);
  appearance: none;
  cursor: pointer;
}

.series input:checked::before {
  width: 9px;
  height: 9px;
  background: var(--surface);
  clip-path: polygon(14% 44%, 0 62%, 40% 100%, 100% 18%, 84% 4%, 38% 68%);
  content: '';
}

.series .off input {
  background: none;
}

.series .number {
  margin-left: auto;
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.series .off .name,
.series .off .number {
  color: var(--ink-3);
}

.all-hidden {
  align-self: center;
  color: var(--ink-3);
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

  /* large enough for a finger, as many beside each other as fit */
  .series {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    width: 100%;
    margin: 2px 0 4px;
  }

  .series label {
    gap: 6px;
    min-height: 36px;
    padding: 0 9px 0 8px;
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    font-size: 13px;
  }

  .series .off {
    border-color: var(--line);
  }

  .all-hidden {
    padding: 2px 4px 8px;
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
