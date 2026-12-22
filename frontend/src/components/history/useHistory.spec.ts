// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

import { makeI18n } from '@/i18n'
import { fakeApi, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

import { useHistory, withGaps, type Measurements } from './useHistory'

const NOW = 1_766_400_000

function series(ts: number[], bucket = 60): Measurements {
  const none = ts.map(() => null)
  return {
    start: ts[0] ?? NOW - 86_400,
    end: NOW,
    bucket_s: bucket,
    ts,
    temperature: ts.map((_, i) => 15 + i),
    humidity: ts.map(() => 80),
    temperature_ext: none,
    humidity_ext: none,
    meat_1: none,
    meat_2: none,
    meat_3: none,
    meat_4: none,
    weight_1: none,
    weight_2: none,
    compressor_current: none,
    setpoint_temperature: ts.map(() => 15),
    setpoint_humidity: ts.map(() => 80),
    defrosting: ts.map(() => 0),
  }
}

let calls: Call[]
let sockets: typeof FakeSocket

function setup() {
  let history!: ReturnType<typeof useHistory>
  const Host = defineComponent({
    setup() {
      history = useHistory()
      return () => h('div')
    },
  })
  mount(Host, { global: { plugins: [makeI18n('de')] } })
  return history
}

const queries = () =>
  calls.filter((call) => call.path === '/api/history/measurements').map((call) => call.query)

describe('history data', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.setSystemTime(NOW * 1000)
    sockets = fakeSocket()
    ;({ calls } = fakeApi({
      'GET /api/history/measurements': [200, series([NOW - 120, NOW - 60])],
      'GET /api/history/relays': [
        200,
        { start: NOW - 86_400, end: NOW, bucket_s: 173, ts: [], relays: {} },
      ],
    }))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('loads the last 24 hours, one value per pixel', async () => {
    const history = setup()
    history.points.value = 640
    await history.load()
    expect(queries()).toEqual([{ start: String(NOW - 86_400), end: String(NOW), points: '640' }])
    expect(history.window.value).toEqual([NOW - 86_400, NOW])
    expect(history.following.value).toBe(true)

    history.setSpan(30 * 86_400)
    await flushPromises()
    expect(queries()[1]).toMatchObject({ start: String(NOW - 30 * 86_400) })
  })

  it('loads a zoomed window in finer detail once the fingers let go', async () => {
    const history = setup()
    await history.load()
    history.setZoom(NOW - 7200, NOW - 3600, false)
    history.setZoom(NOW - 7000, NOW - 3500, false)
    expect(history.window.value).toEqual([NOW - 7000, NOW - 3500])
    expect(queries()).toHaveLength(1)
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(queries()[1]).toMatchObject({ start: String(NOW - 7000), end: String(NOW - 3500) })
    expect(history.following.value).toBe(false)

    history.reset()
    await flushPromises()
    expect(history.following.value).toBe(true)
    // back to now (the clock moved on by the waiting time)
    expect(Number(queries()[2]?.end)).toBeGreaterThanOrEqual(NOW)
  })

  it('follows now: a new measurement loads again, once per stretch of the chart', async () => {
    const history = setup()
    await history.load()
    sockets.last.open()
    sockets.last.send('status', makeStatus({ time: NOW }))
    sockets.last.send('measurement', { ts: NOW, temperature: 15 })
    await flushPromises()
    expect(queries()).toHaveLength(1)

    // a stretch (bucket) of the loaded values is 60 seconds here
    vi.advanceTimersByTime(31_000)
    sockets.last.send('measurement', { ts: NOW + 31, temperature: 15 })
    await flushPromises()
    expect(queries()).toHaveLength(1)
    vi.advanceTimersByTime(30_000)
    sockets.last.send('measurement', { ts: NOW + 61, temperature: 15 })
    await flushPromises()
    expect(queries()).toHaveLength(2)

    // zoomed into the past, nothing moves
    history.setZoom(NOW - 7200, NOW - 3600, true)
    await flushPromises()
    vi.advanceTimersByTime(60_000)
    sockets.last.send('measurement', { ts: NOW + 91, temperature: 15 })
    await flushPromises()
    expect(queries()).toHaveLength(3)
  })

  it('breaks the lines where the Pi stored nothing', () => {
    const gappy = withGaps(series([0, 60, 120, 1000, 1060]))
    expect(gappy.ts).toEqual([0, 60, 120, 180, 1000, 1060])
    expect(gappy.temperature).toEqual([15, 16, 17, null, 18, 19])
    expect(gappy.bucket_s).toBe(60)
    const even = series([0, 60, 120])
    expect(withGaps(even)).toBe(even)
  })
})
