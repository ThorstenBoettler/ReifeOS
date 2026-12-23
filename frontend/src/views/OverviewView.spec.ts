// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper

/** Phases of 2 days, 1 week, 3 weeks and 12 hours, as a real program. */
const PHASES = [
  { duration_hours: 48, temperature: 22, humidity: 92, mode: 2, comment: 'Umrötung' },
  { duration_hours: 168, temperature: 16, humidity: 80, mode: 3, comment: 'Trocknen' },
  { duration_hours: 504, temperature: 14, humidity: 75, mode: 3, comment: '' },
  { duration_hours: 12, temperature: 12, humidity: 70, mode: 3, comment: 'Lagern' },
]

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

async function receive(changes: Parameters<typeof makeStatus>[0] = {}) {
  sockets.last.send('status', makeStatus(changes))
  await flushPromises()
}

const cabinet = () => app.get('.cabinet')
const text = (selector: string) => app.get(selector).text().replace(/\s+/g, ' ')

describe('overview', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
    sockets = fakeSocket()
    ;({ calls } = fakeApi({
      'GET /api/auth': loggedInAs('admin'),
      'GET /api/system': [200, { version: '0.3.0', hardware: 'simulator', started_at: 0 }],
      'PUT /api/control': (_request, body) => [200, body],
    }))
  })

  afterEach(() => {
    app.unmount()
  })

  it('shows the values at their place in the cabinet', async () => {
    await open()
    sockets.last.open()
    await receive()

    expect(cabinet().get('[data-test=temperature]').text()).toContain('15,2')
    expect(cabinet().get('[data-test=humidity]').text()).toContain('79')
    expect(cabinet().text()).toContain('Soll 15,0 °C')
    expect(cabinet().get('[data-test=relay-cooling]').classes()).toContain('on')
    expect(cabinet().get('[data-test=relay-heating]').classes()).not.toContain('on')
    expect(text('.cabinet [data-test=scale-1]')).toContain('1.360 g')
    expect(text('.cabinet [data-test=scale-2]')).toContain('845 g')
    expect(text('.cabinet [data-test=probe-1]')).toContain('12,8 °C')
    expect(cabinet().find('[data-test=light-on]').exists()).toBe(false)
    expect(text('[data-test=outside]')).toContain('18,4 °C, 56 %')
    expect(text('[data-test=outside]')).toContain('trockener')
  })

  it('follows every new status', async () => {
    await open()
    sockets.last.open()
    await receive()
    await receive({
      climate: { temperature: 16.04, humidity: 81.2, humidity_abs: 11, battery_v: null },
      relays: { cooling: false, heating: true, light: true },
      weights: [1302, null],
    })

    expect(cabinet().get('[data-test=temperature]').text()).toContain('16,0')
    expect(cabinet().get('[data-test=relay-heating]').classes()).toContain('on')
    expect(cabinet().get('[data-test=relay-cooling]').classes()).not.toContain('on')
    expect(cabinet().find('[data-test=light-on]').exists()).toBe(true)
    expect(text('.cabinet [data-test=scale-2]')).toContain('–')
    // the phone tiles say the same
    expect(app.get('[data-test=tile-heating]').classes()).toContain('on')
  })

  it('shows the newest reading like the charts, not the mean of 40 minutes', async () => {
    // seen on the test Pi: the cabinet said 64 %, the chart beside it 71 %
    await open()
    sockets.last.open()
    await receive({
      climate: { temperature: 22.54, humidity: 71.2, humidity_abs: 14.3, battery_v: null },
      climate_mean: { temperature: 22.31, humidity: 64.0, humidity_abs: 12.8, battery_v: null },
    })
    expect(cabinet().get('[data-test=temperature]').text()).toContain('22,5')
    expect(cabinet().get('[data-test=humidity]').text()).toContain('71')
  })

  it('stops the control only after asking', async () => {
    await open()
    sockets.last.open()
    await receive()
    const bar = app.get('.topbar')
    expect(bar.get('[data-test=control-state]').text()).toBe('Regelung läuft')
    expect(bar.get('[data-test=mode]').text()).toBe('Automatik + Befeuchten')

    await bar.get('[data-test=stop-control]').trigger('click')
    await flushPromises()
    const dialog = document.querySelector<HTMLElement>('[role=alertdialog]')
    expect(dialog?.textContent).toContain('Regelung anhalten?')
    expect(calls.some((call) => call.path === '/api/control')).toBe(false)

    const confirm = [...dialog!.querySelectorAll('button')].find((button) =>
      button.textContent?.includes('Anhalten'),
    )
    confirm!.click()
    await flushPromises()
    const control = () => calls.filter((call) => call.path === '/api/control')
    expect(control()).toEqual([{ method: 'PUT', path: '/api/control', body: { running: false } }])

    await receive({ running: false })
    expect(bar.get('[data-test=control-state]').text()).toBe('Angehalten')
    await bar.get('[data-test=start-control]').trigger('click')
    await flushPromises()
    expect(control().at(-1)?.body).toEqual({ running: true })
  })

  it('shows the day of the running program and the phases around it', async () => {
    await open()
    sockets.last.open()
    await receive({
      program: {
        id: 4,
        program_id: 2,
        program_name: 'Bresaola',
        phases: PHASES,
        start_phase: 1,
        start_hour: 1,
        started_at: 1_765_900_000,
        running: true,
        ended_at: null,
        end_reason: '',
        picked_up: true,
        phase: 3,
        hour: 49,
        phase_elapsed_s: 48 * 3600,
        phase_remaining_s: 456 * 3600,
        remaining_s: 468 * 3600,
      },
    })

    const program = text('[data-test=program]')
    expect(program).toContain('Bresaola')
    // 48 + 168 + 48 hours: day 12 of 31
    expect(program).toContain('Tag 12 von 31.')
    expect(program).toContain('Nächster Phasenwechsel am')
    expect(program).toContain('Trocknen')
    expect(program).toContain('Phase 3')
    expect(program).toContain('Tag 3 von 21')
    expect(program).toContain('Lagern')

    // on the phone: the current phase and all phases as one bar
    const card = text('[data-test=program-card]')
    expect(card).toContain('Bresaola Tag 12 von 31')
    expect(card).toContain('Phase 3, Tag 3 von 21')
    expect(app.findAll('[data-test=program-card] .segment')).toHaveLength(4)
    expect(app.get('[data-test=program-card] .now').attributes('style')).toContain('flex-grow: 504')
  })

  it('says what is wrong and when the values are old', async () => {
    await open()
    sockets.last.open()
    await receive({
      running: true,
      safe_state: ['climate_sensor_failed'],
      failed_sensors: ['climate', 'scale_2'],
      inputs: { switch_closed: true, battery_low: false, power_failed: true },
    })
    const notices = app.findAll('[data-test=notice]').map((notice) => notice.text())
    expect(notices).toEqual([
      'Der Klimasensor ist ausgefallen, alle Relais sind aus.',
      'Ausgefallen: Waage 2',
      'Stromausfall: Der Pi läuft über die USV.',
    ])
    expect(app.get('.topbar [data-test=control-state]').text()).toBe('Sicherer Zustand')

    sockets.last.drop()
    await flushPromises()
    expect(app.text()).toContain('Keine Verbindung zum Pi')
    expect(app.get('.topbar [data-test=control-state]').text()).toBe('Keine Verbindung')
    expect(app.get('.topbar').find('button').exists()).toBe(false)
  })
})
