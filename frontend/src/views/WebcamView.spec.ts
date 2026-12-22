// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, type Answer, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let created: ReturnType<typeof vi.fn>

const JPEG = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' })

function setup(camera: Handler | Answer = [200, JPEG]) {
  ;({ calls } = fakeApi({
    'GET /api/auth': [200, { password_set: true, logged_in: true }],
    'GET /api/camera': camera,
    'PUT /api/control/light': (_request, body): Answer => [200, body],
  }))
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
  let n = 0
  created = vi.fn(() => `blob:picture-${++n}`)
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.restoreAllMocks()
})

async function open(status = makeStatus()) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/webcam')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
  sockets.last.open()
  sockets.last.send('status', status)
  await flushPromises()
}

const cameraCalls = () => calls.filter((call) => call.path === '/api/camera').length

describe('the page "Webcam"', () => {
  it('shows a picture, takes a new one and saves it', async () => {
    setup()
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    await open()
    expect(app.get('[data-test=webcam-picture]').attributes('src')).toBe('blob:picture-1')
    expect(app.get('[data-test=webcam-taken]').text()).toMatch(/^aufgenommen /)

    await app.get('[data-test=webcam-take]').trigger('click')
    await flushPromises()
    expect(cameraCalls()).toBe(2)
    expect(app.get('[data-test=webcam-picture]').attributes('src')).toBe('blob:picture-2')

    await app.get('[data-test=webcam-save]').trigger('click')
    expect(click).toHaveBeenCalledOnce()
    expect(created).toHaveBeenLastCalledWith(expect.any(Blob))
  })

  it('takes a new picture every 30 seconds if asked to', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    setup()
    await open()
    expect(cameraCalls()).toBe(1)
    await app.get('[data-test=webcam-auto]').trigger('click')
    await vi.advanceTimersByTimeAsync(30_000)
    await flushPromises()
    expect(cameraCalls()).toBe(2)
    await app.get('[data-test=webcam-auto]').trigger('click')
    await vi.advanceTimersByTimeAsync(60_000)
    expect(cameraCalls()).toBe(2)
  })

  it('says when there is no webcam, and why a picture failed', async () => {
    setup([503, { detail: 'Es ist keine Webcam eingerichtet.' }])
    await open()
    expect(app.get('[data-test=webcam-none]').text()).toContain('keine Webcam eingerichtet')
    expect(app.get('[data-test=webcam-none] a').attributes('href')).toBe('/settings/hardware')
    expect(app.find('[data-test=webcam-take]').exists()).toBe(false)
    app.unmount()

    setup([502, { detail: 'Die Webcam liefert kein Bild: Gerät belegt' }])
    await open()
    expect(app.get('[role=alert]').text()).toBe('Die Webcam liefert kein Bild: Gerät belegt')
  })

  it('switches the light on by hand and back to the timer', async () => {
    setup()
    await open(makeStatus({ manual_light: false }))
    expect(app.get('[data-test=light-state]').text()).toBe('Aus.')
    expect(app.get('[data-test=light-toggle]').text()).toBe('Licht an')
    await app.get('[data-test=light-toggle]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ method: 'PUT', body: { on: true } })

    const status = makeStatus({ manual_light: true })
    sockets.last.send('status', { ...status, relays: { ...status.relays, light: true } })
    await flushPromises()
    expect(app.get('[data-test=light-state]').text()).toBe('Von Hand eingeschaltet.')
    expect(app.get('[data-test=light-toggle]').text()).toBe('Zurück zur Zeitsteuerung')
    await app.get('[data-test=light-toggle]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ method: 'PUT', body: { on: false } })
  })
})
