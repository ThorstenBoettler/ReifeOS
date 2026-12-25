<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  One chart of the history (uPlot): solid lines over a fixed time window, told apart by
  their colour, and shaded defrosting. A hidden line leaves the y axis to the others.
  Zooms with a marked stretch (mouse) or two fingers; a double click shows the whole time
  span again.
-->
<script setup lang="ts">
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useThemeStore } from '@/stores/theme'

import {
  drawShade,
  lonelyPoints,
  themeColor,
  timeAxis,
  touchZoom,
  valueAxis,
  whileOnScreen,
} from './chart'

export interface Line {
  label: string
  values: (number | null)[]
  /** A colour of the theme, e.g. `--temp`. */
  color: string
  width?: number
  hidden?: boolean
}

const props = defineProps<{
  x: number[]
  lines: Line[]
  /** The time window shown, in seconds. */
  window: [number, number]
  digits: number
  height: number
  /** Share of each stretch spent defrosting, shaded behind the lines. */
  shade?: (number | null)[]
  shadeLabel?: string
  /** Width of a stretch (bucket) in seconds. */
  bucket: number
  /** Labels under the time axis (the lowest chart). */
  timeLabels?: boolean
  /** Charts with the same key show the cursor together. */
  sync: string
  /** Lower and upper end the y axis shows at least, e.g. [0, 100] for humidity. */
  floor?: [number, number]
  /** Room on the left, for a wide first time label. */
  left?: number
}>()

const emit = defineEmits<{
  zoom: [start: number, end: number, done: boolean]
  reset: []
  cursor: [index: number | null]
}>()

const { locale } = useI18n()
const theme = useThemeStore()
const box = ref<HTMLDivElement>()
let chart: uPlot | null = null
let stopTouch = () => {}
let resize: ResizeObserver | null = null
let screen: { request(): void; stop(): void } | null = null

function data(): uPlot.AlignedData {
  return [props.x, ...props.lines.map((line) => line.values)]
}

function yRange(_u: uPlot, min: number | null, max: number | null): uPlot.Range.MinMax {
  if (min === null || max === null) return props.floor ?? [0, 1]
  const pad = Math.max((max - min) * 0.12, 10 ** -props.digits * 5)
  return [min - pad, max + pad]
}

function options(width: number): uPlot.Options {
  return {
    width,
    height: props.height,
    // room below for the lowest value label, unless the time labels are there
    padding: [8, 0, props.timeLabels ? 0 : 8, props.left ?? 16],
    legend: { show: false },
    cursor: {
      sync: { key: props.sync },
      drag: { x: true, y: false, setScale: false },
      points: { size: 7, width: 2, stroke: () => themeColor('--surface') },
    },
    select: { show: true, left: 0, top: 0, width: 0, height: 0 },
    scales: { x: { time: true, auto: false }, y: { range: yRange } },
    axes: [
      timeAxis(locale.value, Boolean(props.timeLabels)),
      valueAxis(locale.value, props.digits),
    ],
    series: [
      {},
      ...props.lines.map((line): uPlot.Series => ({
        label: line.label,
        stroke: () => themeColor(line.color),
        width: line.width ?? 2,
        show: !line.hidden,
        spanGaps: false,
        // dots only where a value stands alone (see lonelyPoints)
        points: {
          show: false,
          size: 4,
          width: 0,
          fill: () => themeColor(line.color),
          filter: lonelyPoints,
        },
      })),
    ],
    hooks: {
      drawClear: [
        (u) => {
          if (props.shade) drawShade(u, props.x, props.shade, props.bucket, props.shadeLabel ?? '')
        },
      ],
      setSelect: [
        (u) => {
          if (u.select.width < 6) return
          const start = u.posToVal(u.select.left, 'x')
          const end = u.posToVal(u.select.left + u.select.width, 'x')
          u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false)
          emit('zoom', start, end, true)
        },
      ],
      setCursor: [(u) => emit('cursor', u.cursor.idx ?? null)],
    },
  }
}

function showWindow(): void {
  chart?.setScale('x', { min: props.window[0], max: props.window[1] })
}

/** A new chart, e.g. for other lines; the old one goes. */
function build(): void {
  const element = box.value
  if (!element) return
  stopTouch()
  chart?.destroy()
  const made = new uPlot(options(element.clientWidth || 300), data(), element)
  chart = made
  showWindow()
  made.over.addEventListener('dblclick', () => emit('reset'))
  stopTouch = touchZoom(made.over, {
    window: () => [...props.window],
    change: (start, end) => emit('zoom', start, end, false),
    done: () => emit('zoom', props.window[0], props.window[1], true),
  })
}

onMounted(() => {
  build()
  const element = box.value!
  resize = new ResizeObserver(() => {
    const width = element.clientWidth
    if (chart && width && width !== chart.width) chart.setSize({ width, height: props.height })
  })
  resize.observe(element)
  screen = whileOnScreen(element, showWindow)
})

onBeforeUnmount(() => {
  resize?.disconnect()
  screen?.stop()
  stopTouch()
  chart?.destroy()
  chart = null
})

// new lines (another set of series) need a new chart, new values only new data
watch(() => props.lines.map((line) => `${line.label}|${line.color}`).join(';'), build)
// switched on or off: uPlot fits the y axis to the lines that are left
watch(
  () => props.lines.map((line) => Boolean(line.hidden)),
  (hidden, before) =>
    hidden.forEach((off, index) => {
      if (off !== before[index]) chart?.setSeries(index + 1, { show: !off })
    }),
)
watch(
  () => [props.x, props.lines.map((line) => line.values), props.shade],
  () => {
    chart?.setData(data(), false)
    showWindow()
  },
)
// while zooming: only the charts on screen draw every step
watch(
  () => props.window,
  () => (screen ? screen.request() : showWindow()),
)
watch(
  () => theme.dark,
  () => chart?.redraw(false),
)
</script>

<template>
  <div ref="box" class="line-chart"></div>
</template>

<style scoped>
.line-chart {
  min-width: 0;
}

.line-chart :deep(.u-select) {
  background: color-mix(in srgb, var(--accent) 14%, transparent);
}

.line-chart :deep(.u-cursor-x) {
  border-right: 1px dashed var(--ink-3);
}

.line-chart :deep(.u-cursor-y) {
  display: none;
}
</style>
