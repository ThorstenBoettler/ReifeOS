// SPDX-License-Identifier: GPL-3.0-only
/**
 * The data of the charts: measurements and relays from the service (step 3.2), already
 * averaged there to about one value per pixel. A zoomed window loads again in finer
 * detail; following "now", a new measurement loads the newest values.
 */
import { computed, ref, shallowRef, watch } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { useErrorText } from '@/composables/useErrorText'
import { useLive, type Status } from '@/stores/live'

import { clampWindow } from './chart'

export type Measurements = components['schemas']['MeasurementSeries']
export type Relays = components['schemas']['RelaySeries']

export const SPANS = [
  { key: '1h', seconds: 3_600 },
  { key: '24h', seconds: 86_400 },
  { key: '7d', seconds: 7 * 86_400 },
  { key: '30d', seconds: 30 * 86_400 },
] as const

/** How far back a window may go: a year. */
const EARLIEST_S = 365 * 86_400
/** Wait so long after the last zoom step before loading the finer values. */
const ZOOM_LOAD_DELAY_MS = 300
/** Following now, load again at most this often, or once per stretch of the chart. */
const LIVE_RELOAD_S = 30
const MIN_POINTS = 60
const MAX_POINTS = 1000

export function useHistory(initialSpan = 86_400) {
  const live = useLive()
  const describe = useErrorText()

  const span = ref(initialSpan)
  /** A window the user zoomed or moved to; ``null`` follows now. */
  const zoom = ref<[number, number] | null>(null)
  /** Values per series: about one per pixel of the chart. */
  const points = ref(500)
  const measurements = shallowRef<Measurements | null>(null)
  const relays = shallowRef<Relays | null>(null)
  const loading = ref(false)
  const problem = ref<string | null>(null)
  /** Changes with every load, also when the window stays: the chart follows. */
  const loadedAt = ref(0)

  const now = () => Date.now() / 1000 + live.clockOffset
  const following = computed(() => zoom.value === null)

  /** What the charts show: the zoomed window, or the span up to the newest load. */
  const window = computed<[number, number]>(() => {
    if (zoom.value) return zoom.value
    const end = measurements.value?.end ?? Math.ceil(now())
    return [end - span.value, end]
  })

  let controller: AbortController | null = null
  let timer: ReturnType<typeof setTimeout> | undefined

  async function load(): Promise<void> {
    clearTimeout(timer)
    controller?.abort()
    const current = new AbortController()
    controller = current
    const end = Math.ceil(zoom.value?.[1] ?? now())
    const start = Math.floor(zoom.value?.[0] ?? end - span.value)
    const query = {
      start,
      end,
      points: Math.round(Math.min(Math.max(points.value, MIN_POINTS), MAX_POINTS)),
    }
    loading.value = true
    try {
      const [values, switched] = await Promise.all([
        api.GET('/api/history/measurements', { params: { query }, signal: current.signal }),
        api.GET('/api/history/relays', { params: { query }, signal: current.signal }),
      ])
      if (controller !== current) return
      measurements.value = unwrap(values)
      relays.value = unwrap(switched)
      problem.value = null
      loadedAt.value = Date.now()
    } catch (error) {
      if (controller !== current || current.signal.aborted) return
      problem.value = describe(error)
    } finally {
      if (controller === current) loading.value = false
    }
  }

  /** A new window from the chart; `done` once the mouse or the fingers let go. */
  function setZoom(start: number, end: number, done: boolean): void {
    const latest = now()
    zoom.value = clampWindow(start, end, latest, latest - EARLIEST_S)
    clearTimeout(timer)
    timer = setTimeout(() => void load(), done ? 0 : ZOOM_LOAD_DELAY_MS)
  }

  function reset(): void {
    if (zoom.value === null) return
    zoom.value = null
    void load()
  }

  function setSpan(seconds: number): void {
    span.value = seconds
    zoom.value = null
    void load()
  }

  // following now: the newest values with the next stored measurement
  watch(
    () => live.measurement,
    () => {
      if (!following.value || loading.value) return
      const every = Math.max(LIVE_RELOAD_S, measurements.value?.bucket_s ?? 0)
      if (Date.now() - loadedAt.value >= every * 1000) void load()
    },
  )

  return {
    /** The live status, for the newest values beside the charts. */
    status: computed(() => live.status),
    span,
    zoom,
    points,
    measurements,
    relays,
    loading,
    problem,
    loadedAt,
    following,
    window,
    load,
    setZoom,
    reset,
    setSpan,
  }
}

/**
 * The newest value of a series from the live status, as the overview shows it right now;
 * `undefined` for a series the status does not have. The stored values come every minute
 * and the charts show means of them, so the last point can be minutes old.
 */
export function liveValue(name: string, status: Status | null): number | null | undefined {
  if (!status) return undefined
  const numbered = /^(meat|weight)_(\d)$/.exec(name)
  if (numbered) {
    const values = numbered[1] === 'meat' ? status.meat : status.weights
    return values[Number(numbered[2]) - 1] ?? null
  }
  switch (name) {
    case 'temperature':
      return status.climate?.temperature ?? null
    case 'humidity':
      return status.climate?.humidity ?? null
    case 'temperature_ext':
      return status.climate_external?.temperature ?? null
    case 'humidity_ext':
      return status.climate_external?.humidity ?? null
    case 'setpoint_temperature':
      return status.setpoints?.temperature ?? null
    case 'setpoint_humidity':
      return status.setpoints?.humidity ?? null
    default:
      return undefined
  }
}

/** Whether a series has any value at all. */
export function hasValues(values: readonly (number | null)[] | undefined): boolean {
  return Boolean(values?.some((value) => value !== null))
}

/** The last value of a series that is not missing. */
export function lastValue(values: readonly (number | null)[] | undefined): number | null {
  if (!values) return null
  for (let i = values.length - 1; i >= 0; i--) {
    const value = values[i]
    if (value !== null && value !== undefined) return value
  }
  return null
}

/** A pause longer than this (or than 2.5 stretches) breaks the lines. */
const GAP_S = 300

/**
 * The measurements with an empty row wherever the Pi stored nothing for a while (switched
 * off, a sensor away), so that the charts break the line there instead of bridging it.
 */
export function withGaps(series: Measurements): Measurements {
  const limit = Math.max(GAP_S, 2.5 * series.bucket_s)
  const gaps: number[] = []
  for (let i = 1; i < series.ts.length; i++) {
    if (series.ts[i]! - series.ts[i - 1]! > limit) gaps.push(i)
  }
  if (gaps.length === 0) return series
  const copy = { ...series } as Record<string, unknown>
  for (const [name, values] of Object.entries(series)) {
    if (!Array.isArray(values)) continue
    const out: (number | null)[] = []
    let from = 0
    for (const at of gaps) {
      out.push(...values.slice(from, at))
      out.push(name === 'ts' ? series.ts[at - 1]! + series.bucket_s : null)
      from = at
    }
    out.push(...values.slice(from))
    copy[name] = out
  }
  return copy as Measurements
}
