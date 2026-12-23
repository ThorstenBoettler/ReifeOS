// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'
import { makeSettings } from '@/testing/settings'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let router: Router

const RUN = {
  id: 4,
  program_id: 2,
  program_name: 'Bresaola',
  phases: [
    { duration_hours: 48, temperature: 22, humidity: 92, mode: 2, comment: '' },
    { duration_hours: 168, temperature: 16, humidity: 80, mode: 3, comment: '' },
  ],
  start_phase: 1,
  start_hour: 1,
  started_at: 1_765_900_000,
  running: true,
  ended_at: null,
  end_reason: '',
  picked_up: true,
  phase: 1,
  hour: 3,
  phase_elapsed_s: 2 * 3600,
  phase_remaining_s: 46 * 3600,
  remaining_s: 214 * 3600,
}

function serve(patch: Handler = (_request, body) => [200, { ...saved(body), changed: 'x' }]) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/settings': [200, makeSettings()],
    'PATCH /api/settings': patch,
  }))
}

/** The settings after a PATCH, as the service answers it. */
function saved(body: unknown) {
  const settings = makeSettings()
  const change = body as { climate?: object; compressor_check?: object }
  const values = settings.values as Record<string, unknown>
  if (change.climate) values.climate = { ...settings.values.climate, ...change.climate }
  if (change.compressor_check)
    values.compressor_check = { active: true, threshold_a: 1, repeat_min: 15 }
  return settings
}

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push('/settings/control')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const field = (path: string) => app.get(`[data-test="field-${path}"]`)
/** The text with ordinary spaces (numbers and units are joined by no-break spaces). */
const plain = (text: string) => text.replace(/\s+/g, ' ')
const bar = () => plain(app.get('[data-test=unsaved]').text())
const patches = () => calls.filter((call) => call.method === 'PATCH')

async function type(path: string, value: string) {
  const input = field(path).get('input')
  await input.setValue(value)
  await input.trigger('blur')
  await flushPromises()
}

const raiseTemperature = () => type('climate.setpoint_temperature', '20,1')

describe('settings of the control', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
    sockets = fakeSocket()
  })

  afterEach(() => {
    app.unmount()
    document.body.innerHTML = ''
  })

  it('saves only what changed and says that it worked', async () => {
    serve()
    await open()
    expect(app.find('[data-test=unsaved]').exists()).toBe(false)
    await raiseTemperature()
    expect(bar()).toContain('Nicht gespeichert: Solltemperatur von 20,0 °C auf 20,1 °C')

    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    expect(patches()).toEqual([
      {
        method: 'PATCH',
        path: '/api/settings',
        body: { climate: { setpoint_temperature: 20.1 }, program_phase: false },
      },
    ])
    expect(plain(app.get('[data-test=unsaved] [role=status]').text())).toBe(
      'Gespeichert: Solltemperatur von 20,0 °C auf 20,1 °C.',
    )
  })

  it('shows why saving failed and keeps the changes', async () => {
    serve(() => [422, { detail: 'climate.setpoint_temperature: zu hoch' }])
    await open()
    await raiseTemperature()
    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    expect(app.get('[data-test=unsaved] [role=alert]').text()).toBe(
      'climate.setpoint_temperature: zu hoch',
    )
    expect(bar()).toContain('Nicht gespeichert: Solltemperatur')
  })

  it('discards changes', async () => {
    serve()
    await open()
    await raiseTemperature()
    await app.get('[data-test=unsaved] .btn:not(.primary)').trigger('click')
    expect(app.find('[data-test=unsaved]').exists()).toBe(false)
    expect(field('climate.setpoint_temperature').get('input').element.value).toBe('20,0')
  })

  it('offers to keep a setpoint in the running phase', async () => {
    serve()
    await open()
    sockets.last.send('status', makeStatus({ program: RUN }))
    await flushPromises()
    expect(app.get('[data-test=program-note]').text()).toContain(
      '„Bresaola“ läuft gerade in Phase 1.',
    )

    // a value the program does not set: no hint
    await type('climate.cooling_hysteresis', '2')
    expect(bar()).not.toContain('Phasenwechsel')

    await raiseTemperature()
    expect(bar()).toContain('„Bresaola“ stellt diese Werte beim nächsten Phasenwechsel am')
    expect(bar()).toContain('Auch in Phase 1 von „Bresaola“ speichern')
    await app.get('[data-test=in-phase]').trigger('click')
    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    expect(patches()[0]!.body).toEqual({
      climate: { cooling_hysteresis: 2, setpoint_temperature: 20.1 },
      program_phase: true,
    })
    expect(app.get('[data-test=unsaved] [role=status]').text()).toContain(
      'Auch in Phase 1 von „Bresaola“ gespeichert.',
    )
  })

  it('sets up a missing part with its defaults', async () => {
    serve()
    await open()
    expect(app.get('[data-test=section-compressorCheck]').text()).toContain(
      'Die Prüfung des Kompressors ist noch nicht eingerichtet.',
    )
    await app.get('[data-test=set-up-compressor_check]').trigger('click')
    await flushPromises()
    expect(patches()[0]!.body).toEqual({ compressor_check: {}, program_phase: false })
    expect(app.find('[data-test="field-compressor_check.active"]').exists()).toBe(true)
  })

  it('asks before leaving with unsaved changes', async () => {
    serve()
    await open()
    await raiseTemperature()
    void router.push('/history')
    await flushPromises()
    expect(document.body.textContent).toContain('Änderungen verwerfen?')
    const stay = [...document.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === 'Bleiben',
    )
    stay!.click()
    await new Promise((resolve) => setTimeout(resolve))
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/settings/control')
  })
})
