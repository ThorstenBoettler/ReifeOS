<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The relays under the lines of the history (mockup 1): one row per relay, a block where
  it was on. The service says per stretch how much of it the relay was on; a stretch it
  was on only part of the time is drawn paler.
-->
<script setup lang="ts">
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useThemeStore } from '@/stores/theme'

import { themeColor, timeAxis, touchZoom, whileOnScreen, Y_AXIS_SIZE } from './chart'

const ROW_PX = 22
const BLOCK_PX = 12

const props = defineProps<{
  /** Start of each stretch, seconds. */
  x: number[]
  rows: { key: string; values: number[] }[]
  bucket: number
  window: [number, number]
  sync: string
  timeLabels?: boolean
}>()

const emit = defineEmits<{
  zoom: [start: number, end: number, done: boolean]
  reset: []
}>()

const { locale } = useI18n()
const theme = useThemeStore()
const box = ref<HTMLDivElement>()
let chart: uPlot | null = null
let stopTouch = () => {}
let resize: ResizeObserver | null = null
let screen: { request(): void; stop(): void } | null = null

const height = () => props.rows.length * ROW_PX + (props.timeLabels ? 24 : 0)

function draw(u: uPlot): void {
  const ctx = u.ctx
  const ratio = devicePixelRatio
  const { left, top, width } = u.bbox
  ctx.save()
  ctx.beginPath()
  ctx.rect(left, top, width, u.bbox.height)
  ctx.clip()
  props.rows.forEach((row, index) => {
    const middle = top + (index + 0.5) * ROW_PX * ratio
    ctx.fillStyle = themeColor('--line')
    ctx.fillRect(left, middle - 0.5 * ratio, width, ratio)
    ctx.fillStyle = themeColor('--ink')
    row.values.forEach((share, i) => {
      if (share <= 0) return
      const x0 = u.valToPos(props.x[i]!, 'x', true)
      const x1 = u.valToPos(props.x[i]! + props.bucket, 'x', true)
      ctx.globalAlpha = 0.25 + 0.75 * share
      ctx.fillRect(
        x0,
        middle - (BLOCK_PX / 2) * ratio,
        Math.max(x1 - x0, 1.5 * ratio),
        BLOCK_PX * ratio,
      )
    })
    ctx.globalAlpha = 1
  })
  ctx.restore()
}

function options(width: number): uPlot.Options {
  return {
    width,
    height: height(),
    padding: [0, 0, 0, 16],
    legend: { show: false },
    cursor: {
      sync: { key: props.sync },
      drag: { x: true, y: false, setScale: false },
      points: { show: false },
    },
    scales: { x: { time: true, auto: false }, y: { auto: false, range: [0, 1] } },
    axes: [
      { ...timeAxis(locale.value, Boolean(props.timeLabels)), grid: { show: false } },
      {
        scale: 'y',
        side: 1,
        size: Y_AXIS_SIZE,
        grid: { show: false },
        ticks: { show: false },
        values: () => [],
      },
    ],
    series: [{}],
    hooks: {
      draw: [draw],
      setSelect: [
        (u) => {
          if (u.select.width < 6) return
          const start = u.posToVal(u.select.left, 'x')
          const end = u.posToVal(u.select.left + u.select.width, 'x')
          u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false)
          emit('zoom', start, end, true)
        },
      ],
    },
  }
}

function showWindow(): void {
  chart?.setScale('x', { min: props.window[0], max: props.window[1] })
}

function build(): void {
  const element = box.value
  if (!element) return
  stopTouch()
  chart?.destroy()
  const made = new uPlot(options(element.clientWidth || 300), [props.x], element)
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
    if (chart && width && width !== chart.width) chart.setSize({ width, height: height() })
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

watch(() => props.rows.map((row) => row.key).join(), build)
watch(
  () => [props.x, props.rows],
  () => {
    chart?.setData([props.x], false)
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
  <div ref="box" class="relay-strips"></div>
</template>

<style scoped>
.relay-strips {
  min-width: 0;
}

.relay-strips :deep(.u-select) {
  background: color-mix(in srgb, var(--accent) 14%, transparent);
}

.relay-strips :deep(.u-cursor-x) {
  border-right: 1px dashed var(--ink-3);
}

.relay-strips :deep(.u-cursor-y) {
  display: none;
}
</style>
