// SPDX-License-Identifier: GPL-3.0-only
/** Target weights on the page "Waagen" and on the overview; the service does the maths. */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import type { WeightGoal } from '@/stores/weightGoals'
import { loggedInAs, fakeApi, type Answer, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

// drawing needs a canvas; the browser tests look at the chart (e2e/goals.spec.ts)
vi.mock('@/components/history/LineChart.vue', () => ({
  default: { props: ['x', 'lines'], template: '<div class="line-chart"></div>' },
}))

/** Noon in UTC: the same day in Berlin and on the build server. */
const noon = (day: string) => Date.parse(`${day}T12:00:00Z`) / 1000
const NOW = noon('2026-12-25')

const GOAL: WeightGoal = {
  number: 1,
  start_at: noon('2026-12-01'),
  start_g: 2000,
  target_g: 1300,
  state: 'forecast',
  weight_g: 1360,
  last_day_g: -12,
  expected_at: noon('2027-01-03'),
  earliest_at: noon('2027-01-01'),
  latest_at: noon('2027-01-07'),
  forecast_from: null,
  reached_at: null,
  changed_at: null,
  changed_from_g: null,
  changed_to_g: null,
  history: { ts: [noon('2026-12-01'), noon('2026-12-02'), NOW], grams: [2000, 1900, 1360] },
  forecast: { ts: [NOW, noon('2027-01-03')], grams: [1360, 1300] },
}
const WITHOUT_DATE = { expected_at: null, earliest_at: null, latest_at: null }
const NO_CURVE = { forecast: { ts: [], grams: [] } }

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let goals: WeightGoal[]
let start: { start_at: number | null; start_g: number | null }
let saving: Answer | null

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
  goals = []
  start = { start_at: noon('2026-12-01'), start_g: 1999.6 }
  saving = null
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/system': [200, { version: '0.19.0', hardware: 'simulator', started_at: 0 }],
    'GET /api/calibrations': [
      200,
      {
        humidity_offsets: { climate: 0 },
        meat_probes: [],
        scales: [1, 2].map((number) => ({
          number,
          reference_unit: 205,
          offset: 373.5,
          present: true,
        })),
      },
    ],
    'GET /api/weight-goals': () => [200, goals],
    'GET /api/weight-goals/1/start': () => [200, start],
    'PUT /api/weight-goals/1': () => {
      if (saving) return saving
      goals = [GOAL]
      return [200, goals]
    },
    'DELETE /api/weight-goals/1': () => {
      goals = []
      return [200, goals]
    },
  }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open(path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
  sockets.last.open()
  sockets.last.send('status', makeStatus({ time: NOW, weights: [1360, 845], program: null }))
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ').trim()
const card = (number = 1) => app.get(`[data-test=scale-${number}]`)
const outlook = () => plain(card().get('[data-test=goal-outlook]').text())
const sent = (method: string) => calls.filter((call) => call.method === method)
const field = (name: string) => document.getElementById(`goal-1-${name}`) as HTMLInputElement

async function type(name: string, value: string) {
  field(name).value = value
  field(name).dispatchEvent(new Event('input'))
  field(name).dispatchEvent(new Event('blur'))
  await flushPromises()
}

async function click(test: string) {
  ;(document.querySelector(`[data-test=${test}]`) as HTMLElement).click()
  await flushPromises()
}

describe('a target weight on the page "Waagen"', () => {
  it('is entered as a loss in percent, with the start from the history', async () => {
    await open('/scales')
    expect(plain(card().get('[data-test=goal-set-1]').text())).toBe('Zielgewicht eingeben')
    await click('goal-set-1')
    expect(field('start').value).toBe('2000')
    expect(plain(document.querySelector('[data-test=goal-since]')?.textContent)).toMatch(
      /^Hängt seit 1\. Dez\., \d\d:00, erkannt aus dem Gewichtsverlauf\.$/,
    )
    await type('percent', '35')
    expect(field('target').value).toBe('1300')

    await click('goal-dialog-1-confirm')
    expect(sent('PUT').map((call) => [call.path, call.body])).toEqual([
      ['/api/weight-goals/1', { start_at: noon('2026-12-01'), start_g: 2000, target_g: 1300 }],
    ])
    expect(document.querySelector('[data-test=goal-dialog-1]')).toBeNull()
    expect(outlook()).toBe('Ziel erreicht etwa am 3. Jan.')
    expect(plain(card().get('[data-test=goal-span]').text())).toBe(
      'Wahrscheinlich zwischen 1. Jan. und 7. Jan.',
    )
    expect(plain(card().get('[data-test=loss]').text())).toBe('32,0 % leichter')
    expect(plain(card().get('[data-test=last-day]').text())).toBe(
      'In den letzten 24 Stunden 12 g leichter',
    )
    expect(plain(card().get('[data-test=goal-target]').text())).toBe('Ziel 1.300 g (35 %)')
    expect(card(2).find('[data-test=goal-outlook]').exists()).toBe(false)
  })

  it('keeps what was typed last when the start is corrected', async () => {
    await open('/scales')
    await click('goal-set-1')
    await type('target', '1500')
    expect(field('percent').value).toBe('25')
    await type('start', '2500')
    expect([field('target').value, field('percent').value]).toEqual(['1500', '40'])
    await type('percent', '30')
    await type('start', '3000')
    expect([field('target').value, field('percent').value]).toEqual(['2100', '30'])
  })

  it('starts now if nothing hangs there yet', async () => {
    start = { start_at: null, start_g: null }
    await open('/scales')
    await click('goal-set-1')
    expect(field('start').value).toBe('')
    expect(plain(document.querySelector('[data-test=goal-since]')?.textContent)).toContain(
      'hängt gerade nichts',
    )
    await click('goal-dialog-1-confirm')
    expect(plain(document.body.textContent)).toContain('Bitte das Startgewicht eingeben.')
    await type('start', '1000')
    await click('goal-dialog-1-confirm')
    expect(plain(document.body.textContent)).toContain('Bitte das Zielgewicht oder den Verlust')
    await type('target', '1000')
    await click('goal-dialog-1-confirm')
    expect(plain(document.body.textContent)).toContain('muss kleiner sein als das Startgewicht')
    expect(sent('PUT')).toEqual([])
    await type('target', '700')
    await click('goal-dialog-1-confirm')
    const body = sent('PUT')[0]!.body as { start_at: number }
    expect(Math.abs(body.start_at - NOW)).toBeLessThan(5)
  })

  it('says why the service refuses', async () => {
    saving = [422, { detail: 'Das geht nicht.', detail_en: 'No.' }]
    await open('/scales')
    await click('goal-set-1')
    await type('percent', '35')
    await click('goal-dialog-1-confirm')
    expect(plain(document.querySelector('[data-test=goal-dialog-1]')?.textContent)).toContain(
      'Das geht nicht.',
    )
  })

  it('is removed again', async () => {
    goals = [GOAL]
    await open('/scales')
    expect(plain(card().get('[data-test=goal-set-1]').text())).toBe('Zielgewicht ändern')
    await click('goal-set-1')
    expect([field('start').value, field('target').value]).toEqual(['2000', '1300'])
    await click('goal-remove-1')
    expect(sent('DELETE').map((call) => call.path)).toEqual(['/api/weight-goals/1'])
    expect(card().find('[data-test=goal-outlook]').exists()).toBe(false)
  })

  it.each<[string, Partial<WeightGoal>, RegExp]>([
    [
      'too early',
      { state: 'early', forecast_from: noon('2026-12-27'), ...WITHOUT_DATE, ...NO_CURVE },
      /^Ein Datum gibt es ab 27\. Dez\., \d\d:00\./,
    ],
    ['hardly any loss', { state: 'slow', ...WITHOUT_DATE, ...NO_CURVE }, /Gewicht sinkt kaum/],
    [
      'reached',
      { state: 'reached', reached_at: noon('2026-12-24'), ...WITHOUT_DATE, ...NO_CURVE },
      /^Zielgewicht erreicht am 24\. Dez\.$/,
    ],
    ['any moment', { expected_at: NOW + 60 }, /^Ziel voraussichtlich heute erreicht$/],
    ['nothing there', { state: 'empty', ...WITHOUT_DATE, ...NO_CURVE }, /hängt nichts/],
    ['no values', { state: 'no_weight', ...WITHOUT_DATE, ...NO_CURVE }, /keine Werte/],
  ])('says so: %s', async (_name, changes, words) => {
    goals = [{ ...GOAL, ...changes }]
    await open('/scales')
    expect(outlook()).toMatch(words)
  })

  it('asks for a new target when another piece hangs there', async () => {
    goals = [
      {
        ...GOAL,
        state: 'changed',
        changed_at: noon('2026-12-24'),
        changed_from_g: 1360,
        changed_to_g: 2400,
        ...WITHOUT_DATE,
        ...NO_CURVE,
      },
    ]
    start = { start_at: noon('2026-12-24'), start_g: 2400 }
    await open('/scales')
    expect(outlook()).toContain('Am 24. Dez. sprang das Gewicht von 1.360 g auf 2.400 g.')
    expect(card().find('[data-test=loss]').exists()).toBe(false)
    expect(plain(card().get('[data-test=goal-set-1]').text())).toBe('Zielgewicht eingeben')
    await click('goal-set-1')
    expect([field('start').value, field('target').value]).toEqual(['2400', ''])
  })
})

describe('a target weight on the overview', () => {
  it('has a card of its own instead of a line in the list', async () => {
    goals = [GOAL]
    await open('/')
    // once beside the cabinet, once on the phone
    const cards = app.findAll('[data-test=goal-1]')
    expect(cards).toHaveLength(2)
    expect(plain(cards[0]!.text())).toContain('32,0 % leichter')
    expect(plain(cards[0]!.text())).toContain('Ziel erreicht etwa am 3. Jan.')
    expect(cards[0]!.attributes('href')).toBe('/scales')
    expect(app.find('.list [data-test=scale-1]').exists()).toBe(false)
    expect(app.find('.list [data-test=scale-2]').exists()).toBe(true)
  })

  it('shows none without a target, and follows a change by somebody else', async () => {
    await open('/')
    expect(app.find('[data-test=goal-1]').exists()).toBe(false)
    expect(app.find('.list [data-test=scale-1]').exists()).toBe(true)
    goals = [GOAL]
    sockets.last.send('event', { id: 7, kind: 'weight_goal_changed' })
    await flushPromises()
    expect(app.find('[data-test=goal-1]').exists()).toBe(true)
  })
})
