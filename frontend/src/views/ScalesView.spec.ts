// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper

const STARTED = 1_765_900_000
const RUN = {
  id: 4,
  program_id: 2,
  program_name: 'Salami',
  phases: [{ duration_hours: 48, temperature: 22, humidity: 92, mode: 2, comment: '' }],
  start_phase: 1,
  start_hour: 1,
  started_at: STARTED,
  running: true,
  ended_at: null,
  end_reason: '',
  picked_up: true,
  phase: 1,
  hour: 3,
  phase_elapsed_s: 2 * 3600,
  phase_remaining_s: 46 * 3600,
  remaining_s: 46 * 3600,
}
const CALIBRATIONS = {
  humidity_offsets: { climate: 0 },
  meat_probes: [],
  scales: [
    { number: 1, reference_unit: 205, offset: 373.5, present: true },
    { number: 2, reference_unit: null, offset: null, present: false },
  ],
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
  ;({ calls } = fakeApi({
    'GET /api/auth': [200, { password_set: true, logged_in: true }],
    'GET /api/calibrations': [200, CALIBRATIONS],
    'GET /api/history/measurements': [
      200,
      { ts: [STARTED, STARTED + 360], weight_1: [null, 1500], weight_2: [null, null] },
    ],
    'POST /api/calibrations/scales/1/tare': [200, CALIBRATIONS],
    'POST /api/calibrations/scales/1/calibrate': [200, CALIBRATIONS],
  }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/scales')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
  sockets.last.open()
  sockets.last.send('status', makeStatus({ weights: [1360, null], program: RUN }))
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ')
const posts = () =>
  calls.filter((call) => call.method === 'POST').map((call) => [call.path, call.body])
const inDialog = (test: string) => document.querySelector(`[data-test=${test}]`) as HTMLElement

async function click(element: Element | null) {
  ;(element as HTMLElement).click()
  await flushPromises()
}

describe('the page "Waagen"', () => {
  it('shows each connected scale with the loss since the program began', async () => {
    await open()
    expect(app.find('[data-test=scale-2]').exists()).toBe(false)
    const card = app.get('[data-test=scale-1]')
    expect(plain(card.get('[data-test=weight]').text())).toContain('1.360')
    expect(plain(card.get('[data-test=loss]').text())).toContain('9,3 % weniger seit Programmstart')
    const history = calls.find((call) => call.path === '/api/history/measurements')
    expect(history?.query).toEqual({
      start: String(STARTED),
      end: String(STARTED + 3600),
      points: '10',
    })
  })

  it('tares after asking', async () => {
    await open()
    await app.get('[data-test=tare-1]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([])
    await click(inDialog('tare-dialog-1-confirm'))
    expect(posts()).toEqual([['/api/calibrations/scales/1/tare', undefined]])
    expect(plain(app.get('[data-test=scale-1]').text())).toContain('Tariert')
  })

  it('calibrates in three steps', async () => {
    await open()
    await app.get('[data-test=calibrate-1]').trigger('click')
    await flushPromises()
    await click(inDialog('wizard-1-next'))
    const grams = document.getElementById('wizard-1-grams') as HTMLInputElement
    grams.value = '500'
    grams.dispatchEvent(new Event('input'))
    grams.dispatchEvent(new Event('blur'))
    await flushPromises()
    await click(inDialog('wizard-1-next'))
    await click(inDialog('wizard-1-next'))
    expect(posts()).toEqual([
      ['/api/calibrations/scales/1/tare', undefined],
      ['/api/calibrations/scales/1/calibrate', { weight_g: 500 }],
      ['/api/calibrations/scales/1/tare', undefined],
    ])
    expect(plain(inDialog('wizard-1').textContent)).toContain('Fertig')
  })
})
