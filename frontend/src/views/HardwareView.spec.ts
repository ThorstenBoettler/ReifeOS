// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'
import { makeSettings } from '@/testing/settings'

let calls: Call[]
let app: VueWrapper
let sockets: typeof FakeSocket

const CALIBRATIONS = {
  humidity_offsets: { climate: 0, climate_external: 0 },
  meat_probes: [
    { channel: 1, type: 1, name: 'Fantast' },
    { channel: 2, type: null, name: null },
    { channel: 3, type: null, name: null },
    { channel: 4, type: null, name: null },
  ],
  scales: [],
}
const TYPES = [
  { number: 1, name: 'Fantast', kind: 'ntc' },
  { number: 2, name: 'MAVERICK', kind: 'ntc' },
  { number: 18, name: 'LEM-HO6P-AC', kind: 'current' },
  { number: 19, name: 'LEM-HO6P-DC', kind: 'current' },
]

function hardware(changes: Record<string, unknown> = {}) {
  return {
    settings: {
      backend: 'raspberry_pi',
      relays_active_low: true,
      sensor_type: 'sht3x',
      sensor_address: null,
      external_sensor: true,
      external_sensor_type: 'mithermometer',
      external_sensor_address: null,
      mithermometer: 'ATC_800BF3',
      meat_probes: 2,
      current_sensor: false,
      scales: 1,
      display: false,
      display_port: '/dev/serial0',
      camera: true,
      camera_width: 640,
      camera_height: 480,
      ...changes,
    },
    config_file: '/etc/reifeos/reifeos.toml',
    sensor_types: [{ value: 'sht3x', label: 'SHT3x', addresses: [0x44, 0x45] }],
  }
}

let started = 1_765_900_000
/** What the service runs as, for `GET /api/system`. */
let runs = { hardware: 'raspberry_pi', demo: false }

function serve(parts = hardware(), change: Handler = () => [202, { restarting: true, in_s: 1 }]) {
  started = 1_765_900_000
  runs = { hardware: 'raspberry_pi', demo: false }
  const settings = makeSettings()
  ;(settings.values as Record<string, unknown>).switch = { light: 'open', uv: 'open' }
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/calibrations': [200, CALIBRATIONS],
    'GET /api/calibrations/probe-types': [200, TYPES],
    'GET /api/settings': [200, settings],
    'GET /api/system/hardware': [200, parts],
    'GET /api/system': () => [200, { version: '0.4.6', ...runs, started_at: started }],
    'PUT /api/system/hardware': change,
    'PUT /api/system/demo': change,
    'GET /api/system/hardware/change': [
      200,
      { ok: true, message: 'ReifeOS läuft mit den neuen Komponenten.', keys: ['scales'], at: 1 },
    ],
    'GET /api/display/firmware': [503, { detail: 'Kein Display eingerichtet.' }],
    'PUT /api/calibrations/humidity/climate': [200, CALIBRATIONS],
    'PUT /api/calibrations/probes/2': [200, CALIBRATIONS],
    'PUT /api/calibrations/probes/4': [200, CALIBRATIONS],
    'PATCH /api/settings': [200, { ...settings, changed: 'x' }],
  }))
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
})

afterEach(() => {
  vi.useRealTimers()
  app.unmount()
  document.body.innerHTML = ''
})

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/settings/hardware')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const plain = (text: string) => text.replace(/\s+/g, ' ')
const options = (channel: number) =>
  app
    .get(`[data-test=probe-${channel}] select`)
    .findAll('option')
    .map((o) => o.text())

describe('the page "Hardware"', () => {
  it('shows the parts of the configuration', async () => {
    serve()
    await open()
    const parts = app
      .get('[data-test=parts]')
      .findAll('dt, dd')
      .map((cell) => cell.text())
    expect(parts.slice(0, 6)).toEqual([
      'Betrieb',
      'Raspberry Pi mit echter Hardware',
      'Klimasensor',
      'SHT3x (0x44)',
      'Außensensor',
      'MiThermometer ATC_800BF3',
    ])
    expect(parts).toContain('ja, 640 × 480')
    expect(plain(app.text())).toContain('Steht in /etc/reifeos/reifeos.toml auf dem Pi.')
  })

  it.each([
    [{}, 'Kein Display eingebaut.'],
    [{ backend: 'simulator', display: true }, 'Im Simulator ist das Display nur nachgebildet.'],
    [{ demo: true, display: true }, 'Im Simulator ist das Display nur nachgebildet.'],
  ])('says why there is no display to ask (%o)', async (changes, text) => {
    serve(hardware(changes))
    await open()
    expect(app.get('[data-test=no-display]').text()).toContain(text)
  })

  it('offers the probe types only on the inputs the service reads', async () => {
    serve()
    await open()
    expect(app.find('[data-test=probe-3]').exists()).toBe(false)
    expect(options(2)).toEqual(['kein Fühler', 'Fantast', 'MAVERICK'])

    serve(hardware({ meat_probes: 0 }))
    app.unmount()
    await open()
    expect(app.get('[data-test=no-probes]').text()).toContain('keine Fleischfühler')
  })

  it('shows the current sensor in its own panel, not with the meat probes', async () => {
    serve()
    await open()
    expect(app.find('[data-test=current-sensor]').exists()).toBe(false)

    serve(hardware({ meat_probes: 1, current_sensor: true }))
    app.unmount()
    await open()
    expect(app.find('[data-test=probe-1]').exists()).toBe(true)
    expect(app.find('[data-test=probe-4]').exists()).toBe(false)
    const panel = app.get('[data-test=current-sensor]')
    expect(panel.get('h2').text()).toBe('Stromsensor am Kompressor')
    expect(panel.findAll('option').map((o) => o.text())).toEqual(['LEM-HO6P-AC', 'LEM-HO6P-DC'])
    // no type stored: the one the service measures with then
    const select = panel.get('select')
    expect((select.element as HTMLSelectElement).value).toBe('18')
    expect(app.find('[data-test=unsaved]').exists()).toBe(false)

    sockets.last.open()
    sockets.last.send('status', makeStatus({ compressor_current: 1.38 }))
    await flushPromises()
    expect(panel.text()).toContain('misst gerade 1,4 A')

    await select.setValue('19')
    const bar = app.get('[data-test=unsaved]')
    expect(plain(bar.text())).toContain('Nicht gespeichert: Stromsensor am Kompressor: LEM-HO6P-DC')
    await bar.get('button.primary').trigger('click')
    await flushPromises()
    const writes = calls.filter((call) => call.method !== 'GET')
    expect(writes.map((call) => [call.method, call.path, call.body])).toEqual([
      ['PUT', '/api/calibrations/probes/4', { type: 19 }],
    ])
  })

  it('saves the correction, a probe type and the switch one after the other', async () => {
    serve()
    await open()
    const offset = app.get('[data-test=offset-climate] input')
    await offset.setValue('-2,5')
    await offset.trigger('blur')
    await app.get('[data-test=probe-2] select').setValue('2')
    await app.get('[data-test=switch-light] [role=radio][value=none]').trigger('click')
    await flushPromises()
    const bar = app.get('[data-test=unsaved]')
    expect(plain(bar.text())).toContain(
      'Nicht gespeichert: Klimasensor von 0 % auf -2,5 %, Eingang 2: MAVERICK und Licht: nichts',
    )
    await bar.get('button.primary').trigger('click')
    await flushPromises()
    const writes = calls.filter((call) => call.method !== 'GET')
    expect(writes.map((call) => [call.method, call.path, call.body])).toEqual([
      ['PUT', '/api/calibrations/humidity/climate', { humidity_offset: -2.5 }],
      ['PUT', '/api/calibrations/probes/2', { type: 2 }],
      ['PATCH', '/api/settings', { switch: { light: 'none', uv: 'open' }, program_phase: false }],
    ])
  })

  it('sets when a silent MiThermometer is reported', async () => {
    serve()
    await open()
    const field = app.get('[data-test=mithermometer] input')
    expect((field.element as HTMLInputElement).value).toBe('2')
    await field.setValue('30')
    await field.trigger('blur')
    await flushPromises()
    const bar = app.get('[data-test=unsaved]')
    expect(plain(bar.text())).toContain('Nicht gespeichert: Ausfall melden nach 30 statt 2 min')
    await bar.get('button.primary').trigger('click')
    await flushPromises()
    const writes = calls.filter((call) => call.method !== 'GET')
    expect(writes.map((call) => [call.method, call.path, call.body])).toEqual([
      ['PATCH', '/api/settings', { mithermometer: { warn_after_min: 30 }, program_phase: false }],
    ])
  })

  it.each([
    { external_sensor: false },
    { external_sensor_type: 'sht3x', mithermometer: 'ATC_800BF3' },
  ])('has no Bluetooth panel without the MiThermometer (%o)', async (changes) => {
    serve(hardware(changes))
    await open()
    expect(app.find('[data-test=offset-climate]').exists()).toBe(true)
    expect(app.find('[data-test=mithermometer]').exists()).toBe(false)
  })

  it('changes the parts and waits until ReifeOS runs again', async () => {
    serve()
    await open()
    await app.get('[data-test=parts-edit]').trigger('click')
    await flushPromises()
    const dialog = () => document.querySelector('[data-test=parts-dialog]') as HTMLElement
    const select = async (id: string, value: string) => {
      const element = document.getElementById(id) as HTMLSelectElement
      element.value = value
      element.dispatchEvent(new Event('change'))
      await flushPromises()
    }
    // input 4 carries the current sensor: at most three probes then
    expect(document.querySelectorAll('#parts-probes option')).toHaveLength(5)
    ;(document.getElementById('parts-current') as HTMLElement).click()
    await flushPromises()
    expect(document.querySelectorAll('#parts-probes option')).toHaveLength(4)
    ;(document.getElementById('parts-current') as HTMLElement).click()
    await flushPromises()

    await select('parts-probes', '3')
    await select('parts-scales', '2')
    await select('parts-sensor-address', '69')
    ;(document.getElementById('parts-display') as HTMLElement).click()
    await flushPromises()
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    ;(dialog().querySelector('[data-test=parts-dialog-confirm]') as HTMLElement).click()
    await flushPromises()
    const put = calls.find((call) => call.method === 'PUT')
    expect(put?.body).toEqual({
      sensor_type: 'sht3x',
      sensor_address: 0x45,
      external_sensor: true,
      external_sensor_type: 'mithermometer',
      external_sensor_address: null,
      mithermometer: 'ATC_800BF3',
      meat_probes: 3,
      current_sensor: false,
      scales: 2,
      display: true,
      camera: true,
    })
    expect(dialog()).toBeNull()
    expect(app.get('[data-test=parts-restarting]').text()).toContain('ReifeOS startet neu')
    expect((app.get('[data-test=parts-edit]').element as HTMLButtonElement).disabled).toBe(true)

    // the old service still answers, then the new one
    await vi.advanceTimersByTimeAsync(2000)
    expect(app.find('[data-test=parts-restarting]').exists()).toBe(true)
    started += 40
    const loads = calls.filter((call) => call.path === '/api/system/hardware').length
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(app.find('[data-test=parts-restarting]').exists()).toBe(false)
    expect(app.get('[data-test=parts]').element.parentElement?.textContent).toContain(
      'ReifeOS läuft mit den neuen Komponenten.',
    )
    // and the page loaded anew
    expect(calls.filter((call) => call.path === '/api/system/hardware').length).toBe(loads + 1)
  })

  it('shows why the parts did not change', async () => {
    serve(hardware(), () => [
      409,
      { detail: 'Im Browser geht das nur, wenn ReifeOS mit /etc/reifeos/reifeos.toml läuft.' },
    ])
    await open()
    await app.get('[data-test=parts-edit]').trigger('click')
    await flushPromises()
    const dialog = document.querySelector('[data-test=parts-dialog]') as HTMLElement
    ;(dialog.querySelector('[data-test=parts-dialog-confirm]') as HTMLElement).click()
    await flushPromises()
    expect(dialog.querySelector('[role=alert]')?.textContent).toContain('Im Browser geht das nur')
    expect(app.find('[data-test=parts-restarting]').exists()).toBe(false)
  })

  it('switches the demo mode on, after a warning, and loads everything anew', async () => {
    const reload = vi.spyOn(window.location, 'reload').mockImplementation(() => {})
    serve()
    await open()
    expect(app.find('[data-test=demo-banner]').exists()).toBe(false)
    const panel = app.get('[data-test=demo]')
    expect(panel.get('[data-test=demo-state]').text()).toBe('aus')
    expect(panel.text()).toContain('sind alle Geräte im Schrank aus')

    await panel.get('[data-test=demo-switch]').trigger('click')
    await flushPromises()
    const dialog = () => document.querySelector('[data-test=demo-dialog]') as HTMLElement
    expect(dialog().textContent).toContain('Kühlung, Heizung, Befeuchtung und Lüfter')
    expect(calls.some((call) => call.method === 'PUT')).toBe(false)

    vi.useFakeTimers({ toFake: ['setTimeout'] })
    ;(dialog().querySelector('[data-test=demo-dialog-confirm]') as HTMLElement).click()
    await flushPromises()
    const put = calls.find((call) => call.method === 'PUT')
    expect([put?.path, put?.body]).toEqual(['/api/system/demo', { enabled: true }])
    expect(dialog()).toBeNull()
    expect(panel.find('[data-test=demo-restarting]').exists()).toBe(true)
    expect((panel.get('[data-test=demo-switch]').element as HTMLButtonElement).disabled).toBe(true)

    started += 40
    runs = { hardware: 'simulator', demo: true }
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(reload).toHaveBeenCalledTimes(1)
    expect(app.get('[data-test=demo-banner]').text()).toContain('Alle Werte sind simuliert.')
  })

  it('stays as it was and says why if the service does not start that way', async () => {
    const reload = vi.spyOn(window.location, 'reload').mockImplementation(() => {})
    serve(hardware({ backend: 'simulator' }))
    runs = { hardware: 'simulator', demo: false }
    await open()
    const panel = app.get('[data-test=demo]')
    expect(panel.get('[data-test=demo-state]').text()).toBe('Simulator')
    expect(panel.get('[data-test=demo-switch]').text()).toBe('Auf echte Hardware umschalten')
    await panel.get('[data-test=demo-switch]').trigger('click')
    await flushPromises()
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    ;(document.querySelector('[data-test=demo-dialog-confirm]') as HTMLElement).click()
    await flushPromises()
    expect(calls.find((call) => call.method === 'PUT')?.body).toEqual({ enabled: false })
    started += 40
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(panel.find('[data-test=demo-restarting]').exists()).toBe(false)
    expect(panel.find('.outcome-line').exists()).toBe(true)
    expect(reload).not.toHaveBeenCalled()
  })

  it('leaves the parts of the real cabinet alone in the demo mode', async () => {
    serve(hardware({ demo: true }))
    runs = { hardware: 'simulator', demo: true }
    await open()
    expect(app.get('[data-test=hardware-name]').text()).toBe('Demo-Modus')
    expect(app.get('[data-test=parts] dd').text()).toBe('Demo-Modus')
    expect((app.get('[data-test=parts-edit]').element as HTMLButtonElement).disabled).toBe(true)
    expect(app.get('[data-test=parts-demo]').text()).toContain('sobald der Demo-Modus aus ist')
    expect(app.get('[data-test=demo-switch]').text()).toBe('Demo-Modus ausschalten')
    // it is right here, so the banner does not link to it
    expect(app.get('[data-test=demo-banner]').find('a').exists()).toBe(false)
  })
})
