// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { makeI18n } from '@/i18n'
import { fakeApi, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'
import { FakePlot } from '@/testing/uplot'

import HistoryCharts from './HistoryCharts.vue'
import LineChart from './LineChart.vue'
import type { Measurements, Relays } from './useHistory'

const NOW = 1_766_400_000
const TS = [NOW - 180, NOW - 120, NOW - 60]
const none = TS.map(() => null)

function measurements(changes: Partial<Measurements> = {}): Measurements {
  return {
    start: NOW - 86_400,
    end: NOW,
    bucket_s: 60,
    ts: TS,
    temperature: [15.1, 15.3, 15.2],
    humidity: [79, 80, 81],
    temperature_ext: [19.5, 19.6, 19.7],
    humidity_ext: none,
    meat_1: none,
    meat_2: none,
    meat_3: none,
    meat_4: none,
    weight_1: [1772, 1771, 1770],
    weight_2: none,
    compressor_current: none,
    setpoint_temperature: [15, 15, 15],
    setpoint_humidity: [80, 80, 80],
    defrosting: [0, 0.5, 0],
    ...changes,
  }
}

const relays: Relays = {
  start: NOW - 86_400,
  end: NOW,
  bucket_s: 60,
  ts: TS,
  relays: { cooling: [1, 0.5, 0], heating: [0, 0, 0], uv: [0, 0.2, 0] },
}

let calls: Call[]
let sockets: typeof FakeSocket

function open(series = measurements(), props: Record<string, unknown> = {}) {
  ;({ calls } = fakeApi({
    'GET /api/history/measurements': [200, series],
    'GET /api/history/relays': [200, relays],
  }))
  return mount(HistoryCharts, {
    props: { kinds: ['temperature', 'humidity', 'weight', 'meat', 'relays'], scales: 1, ...props },
    global: { plugins: [makeI18n('de')] },
    attachTo: document.body,
  })
}

const loads = () => calls.filter((call) => call.path === '/api/history/measurements')

describe('history charts', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(NOW * 1000)
    sockets = fakeSocket()
  })

  afterEach(() => {
    vi.useRealTimers()
    document.body.innerHTML = ''
  })

  it('shows a chart per quantity with the newest values beside it', async () => {
    const wrapper = open()
    await flushPromises()
    expect(loads()).toHaveLength(1)
    expect(calls.map((call) => call.path)).toContain('/api/history/relays')

    const temperature = wrapper.get('[data-test=chart-temperature]')
    expect(temperature.text()).toContain('Temperatur')
    expect(temperature.text()).toContain('15,2')
    expect(temperature.text()).toContain('Soll 15,0 °C')
    expect(temperature.text()).toContain('Außen 19,7 °C')
    expect(wrapper.get('[data-test=chart-humidity]').text()).toContain('81')
    expect(wrapper.get('[data-test=chart-weight]').text()).toContain('Waage 1')
    // no probe in the cabinet and none measured
    expect(wrapper.find('[data-test=chart-meat]').exists()).toBe(false)

    const legend = wrapper.get('.legend').text()
    expect(legend).toContain('Sollwert')
    expect(legend).toContain('Außen')
    expect(legend).toContain('Abtauen')

    // the main relays always, others only when they switched: UV yes, light no
    const strips = wrapper.findAll('[data-test=chart-relays] li').map((item) => item.text())
    expect(strips).toEqual(['Kühlung', 'Heizung', 'Befeuchter', 'Umluft', 'Abluft', 'UV-Licht'])
  })

  it('draws setpoint, outside and inside, with the defrosting shaded', async () => {
    const wrapper = open()
    await flushPromises()
    const chart = wrapper.getComponent<typeof LineChart>(
      '[data-test=chart-temperature] .line-chart',
    )
    expect(chart.props('lines').map((line: { label: string }) => line.label)).toEqual([
      'Sollwert',
      'Außen',
      'Innen',
    ])
    expect(chart.props('shade')).toEqual([0, 0.5, 0])
    // weight: no shading
    const weight = wrapper.getComponent<typeof LineChart>('[data-test=chart-weight] .line-chart')
    expect(weight.props('shade')).toBeUndefined()
    // uPlot gets the times and a series per line
    const plot = FakePlot.all.find((made) => made.data.length === 4)
    expect(plot?.data[0]).toEqual(TS)
    expect(plot?.data[3]).toEqual([15.1, 15.3, 15.2])
  })

  it('loads another span and a zoomed window, and goes back', async () => {
    const wrapper = open()
    await flushPromises()
    expect(wrapper.get('[data-test=span-24h]').attributes('aria-pressed')).toBe('true')

    await wrapper.get('[data-test=span-30d]').trigger('click')
    await flushPromises()
    expect(loads().at(-1)?.query).toMatchObject({ start: String(NOW - 30 * 86_400) })
    expect(wrapper.get('[data-test=span-30d]').attributes('aria-pressed')).toBe('true')

    wrapper
      .getComponent<typeof LineChart>('[data-test=chart-temperature] .line-chart')
      .vm.$emit('zoom', NOW - 7200, NOW - 3600, true)
    await flushPromises()
    expect(loads().at(-1)?.query).toMatchObject({
      start: String(NOW - 7200),
      end: String(NOW - 3600),
    })
    expect(wrapper.get('[data-test=span-30d]').attributes('aria-pressed')).toBe('false')

    await wrapper.get('[data-test=reset]').trigger('click')
    await flushPromises()
    expect(loads().at(-1)?.query).toMatchObject({ end: String(NOW) })
    expect(wrapper.find('[data-test=reset]').exists()).toBe(false)
  })

  it('shows the values under the cursor', async () => {
    const wrapper = open()
    await flushPromises()
    wrapper
      .getComponent<typeof LineChart>('[data-test=chart-humidity] .line-chart')
      .vm.$emit('cursor', 0)
    await flushPromises()
    expect(wrapper.get('[data-test=chart-temperature]').text()).toContain('15,1')
    expect(wrapper.get('[data-test=chart-humidity]').text()).toContain('79')
    expect(wrapper.get('[data-test=window]').text()).not.toContain('bis')
  })

  it('shows the live values beside the charts while following now', async () => {
    // the stored values are means of a minute and come once a minute: the cabinet beside
    // the charts shows the newest reading, and so do they
    const wrapper = open()
    await flushPromises()
    sockets.last.open()
    sockets.last.send(
      'status',
      makeStatus({
        climate: { temperature: 15.64, humidity: 83.4, humidity_abs: 11, battery_v: null },
        weights: [1765, null],
      }),
    )
    await flushPromises()
    const temperature = wrapper.get('[data-test=chart-temperature]').text()
    expect(temperature).toContain('15,6')
    expect(temperature).toContain('Außen 18,4 °C')
    expect(wrapper.get('[data-test=chart-humidity]').text()).toContain('83')
    expect(wrapper.get('[data-test=chart-weight]').text()).toContain('1.765')

    // under the cursor, the chart's value
    wrapper
      .getComponent<typeof LineChart>('[data-test=chart-humidity] .line-chart')
      .vm.$emit('cursor', 2)
    await flushPromises()
    expect(wrapper.get('[data-test=chart-humidity]').text()).toContain('81')

    // zoomed into the past: the newest value of that window
    wrapper
      .getComponent<typeof LineChart>('[data-test=chart-humidity] .line-chart')
      .vm.$emit('cursor', null)
    wrapper
      .getComponent<typeof LineChart>('[data-test=chart-temperature] .line-chart')
      .vm.$emit('zoom', NOW - 7200, NOW - 3600, true)
    await flushPromises()
    expect(wrapper.get('[data-test=chart-temperature]').text()).toContain('15,2')
  })

  it('says so when there is nothing to show', async () => {
    const empty = { ts: [] as number[] }
    const wrapper = open(
      measurements({
        ...empty,
        temperature: [],
        humidity: [],
        temperature_ext: [],
        weight_1: [],
        setpoint_temperature: [],
        setpoint_humidity: [],
        defrosting: [],
      }),
      { scales: 0 },
    )
    await flushPromises()
    expect(wrapper.text()).toContain('keine Messwerte')
    expect(wrapper.find('[data-test=chart-weight]').exists()).toBe(false)
  })
})
