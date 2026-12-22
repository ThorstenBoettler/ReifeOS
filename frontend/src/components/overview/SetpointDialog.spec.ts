// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { makeI18n } from '@/i18n'
import { useLiveStore } from '@/stores/live'
import { fakeApi, type Call } from '@/testing/fakeApi'
import { makeStatus } from '@/testing/fakeSocket'
import { makeSettings } from '@/testing/settings'

import SetpointDialog from './SetpointDialog.vue'

let calls: Call[]
let app: VueWrapper

const RUN = {
  id: 4,
  program_id: 2,
  program_name: 'Salami Milano',
  phases: [
    { duration_hours: 48, temperature: 22, humidity: 92, mode: 2, comment: '' },
    { duration_hours: 168, temperature: 15, humidity: 80, mode: 3, comment: '' },
    { duration_hours: 240, temperature: 13, humidity: 75, mode: 3, comment: '' },
  ],
  start_phase: 1,
  start_hour: 1,
  started_at: 1_765_900_000,
  running: true,
  ended_at: null,
  end_reason: '',
  picked_up: true,
  phase: 2,
  hour: 10,
  phase_elapsed_s: 9 * 3600,
  phase_remaining_s: 159 * 3600,
  remaining_s: 399 * 3600,
}

async function open(status = makeStatus()) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useLiveStore().status = status
  app = mount(SetpointDialog, {
    attachTo: document.body,
    global: { plugins: [pinia, makeI18n('de')] },
  })
  await app.get('[data-test=change-setpoints]').trigger('click')
  await flushPromises()
}

const dialog = () => document.querySelector('[data-test=setpoint-dialog]') as HTMLElement
const text = () => (dialog().textContent ?? '').replace(/\s+/g, ' ')

async function type(test: string, value: string) {
  const input = dialog().querySelector(`[data-test=${test}]`) as HTMLInputElement
  input.value = value
  input.dispatchEvent(new Event('input'))
  input.dispatchEvent(new Event('blur'))
  await flushPromises()
}

async function apply() {
  ;(dialog().querySelector('[data-test=apply-setpoints]') as HTMLElement).click()
  await flushPromises()
}

describe('changing the setpoints', () => {
  beforeEach(() => {
    ;({ calls } = fakeApi({ 'PATCH /api/settings': [200, { ...makeSettings(), changed: 'x' }] }))
  })

  afterEach(() => {
    app.unmount()
    document.body.innerHTML = ''
  })

  it('sends only what changed', async () => {
    await open()
    expect(text()).toContain('Sollwerte ändern')
    expect(text()).not.toContain('vorher')
    await type('temperature-input', '15,5')
    expect(text()).toContain('vorher 15,0')
    expect(text()).toContain('unverändert')
    await apply()
    expect(calls).toEqual([
      {
        method: 'PATCH',
        path: '/api/settings',
        body: { climate: { setpoint_temperature: 15.5 }, program_phase: false },
      },
    ])
    expect(document.querySelector('[data-test=setpoint-dialog]')).toBeNull()
  })

  it('says when a running program sets them again, and can keep them', async () => {
    await open(makeStatus({ program: RUN }))
    expect(text()).not.toContain('Phasenwechsel')
    await type('humidity-input', '76')
    expect(text()).toContain('„Salami Milano“ stellt diese Werte beim nächsten Phasenwechsel am')
    expect(text()).toContain('Auch in Phase 2 von „Salami Milano“ speichern')
    ;(dialog().querySelector('[data-test=in-phase]') as HTMLElement).click()
    await flushPromises()
    await apply()
    expect(calls[0]!.body).toEqual({ climate: { setpoint_humidity: 76 }, program_phase: true })
  })

  it('shows why the service refused', async () => {
    fakeApi({ 'PATCH /api/settings': [422, { detail: 'Gesperrt' }] })
    await open()
    await type('temperature-input', '16')
    await apply()
    expect(dialog().querySelector('[role=alert]')!.textContent).toBe('Gesperrt')
  })
})
