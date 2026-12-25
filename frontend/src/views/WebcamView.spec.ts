// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Answer, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'
import type { Timelapse, Timelapses } from '@/components/timelapse/timelapse'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let created: ReturnType<typeof vi.fn>

const JPEG = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' })

function setup(
  camera: Handler | Answer = [200, JPEG],
  routes: Record<string, Handler | Answer> = {},
) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/camera': camera,
    'PUT /api/control/light': (_request, body): Answer => [200, body],
    ...routes,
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

async function open(status = makeStatus(), path = '/webcam') {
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

  it('says that the light is on for a picture of the timelapse', async () => {
    setup()
    const status = makeStatus({ camera_light: true })
    await open({ ...status, relays: { ...status.relays, light: true } })
    expect(app.get('[data-test=light-state]').text()).toBe('Für ein Bild der Timelapse kurz an.')
  })
})

const NOW = 1_766_400_000

function timelapse(changes: Partial<Timelapse> = {}): Timelapse {
  return {
    id: 3,
    name: 'Coppa',
    run_id: null,
    started_at: NOW - 10 * 86_400,
    ended_at: NOW - 86_400,
    pictures: 216,
    bytes: 4_320_000,
    first_at: NOW - 10 * 86_400,
    last_at: NOW - 86_400,
    last_number: 216,
    ...changes,
  }
}

function timelapses(changes: Partial<Timelapses> = {}): Timelapses {
  return {
    settings: { interval_min: 60, with_program: false },
    camera: true,
    recording: null,
    next_at: null,
    problem: null,
    problem_en: null,
    timelapses: [],
    free_bytes: 20_000_000_000,
    min_free_bytes: 1_000_000_000,
    ...changes,
  }
}

const running = timelapse({
  id: 4,
  name: 'Salami',
  ended_at: null,
  started_at: NOW - 3_600,
  pictures: 2,
  bytes: 40_000,
  last_at: NOW,
  last_number: 2,
})

describe('the tab "Timelapse"', () => {
  /** The service's answers; what a request changes is what the next one gets. */
  function service(first: Timelapses, routes: Record<string, Handler | Answer> = {}) {
    const state = { now: first }
    setup(undefined, {
      'GET /api/timelapses': (): Answer => [200, state.now],
      'PUT /api/timelapses/settings': (_request, body): Answer => {
        state.now = { ...state.now, settings: body as Timelapses['settings'] }
        return [200, state.now]
      },
      ...routes,
    })
    return state
  }
  const show = (status = makeStatus()) => open(status, '/webcam?tab=timelapse')
  const texts = (test: string) => app.findAll(`[data-test=${test}]`).map((found) => found.text())
  const inPage = (test: string) => document.querySelector<HTMLElement>(`[data-test=${test}]`)

  it('starts a recording, by default under the name of the day', async () => {
    service(timelapses(), {
      'POST /api/timelapses': [201, timelapses({ recording: running, timelapses: [running] })],
    })
    await show(makeStatus({ program: null }))
    expect(cameraCalls()).toBe(0)
    expect(texts('timelapses-none')).toHaveLength(1)
    const name = app.get('#timelapse-name')
    expect(name.attributes('placeholder')).toMatch(/^Reifung vom \d/)
    expect(app.text()).toContain('Läuft, bis du sie beendest.')

    await name.setValue('  Salami ')
    await app.get('[data-test=recording-start]').trigger('submit')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ method: 'POST', body: { name: 'Salami' } })
    expect(app.get('[data-test=recording]').text()).toContain('2 Bilder')
    expect(app.find('[data-test=recording-start]').exists()).toBe(false)
    expect(texts('timelapse')).toHaveLength(1)
  })

  it('ends with the program that runs, and is named after it', async () => {
    service(timelapses())
    const program = 'Salami Milano'
    await show(
      makeStatus({
        program: {
          id: 4,
          program_id: 2,
          program_name: program,
          phases: [{ duration_hours: 48, temperature: 22, humidity: 92, mode: 2, comment: '' }],
          start_phase: 1,
          start_hour: 1,
          started_at: NOW - 3_600,
          running: true,
          ended_at: null,
          end_reason: '',
          picked_up: true,
          phase: 1,
          hour: 2,
          phase_elapsed_s: 3_600,
          phase_remaining_s: 47 * 3_600,
          remaining_s: 47 * 3_600,
        },
      }),
    )
    expect(app.get('#timelapse-name').attributes('placeholder')).toBe(program)
    expect(app.text()).toContain(`Endet mit dem laufenden Reifeprogramm „${program}“.`)
  })

  it('stops only after asking', async () => {
    service(timelapses({ recording: running, timelapses: [running], next_at: NOW + 3_600 }), {
      'POST /api/timelapses/4/stop': [200, timelapses({ timelapses: [timelapse({ id: 4 })] })],
    })
    await show()
    expect(app.get('[data-test=recording]').text()).toContain('nächstes ')
    await app.get('[data-test=recording-stop]').trigger('click')
    expect(calls.some((call) => call.method === 'POST')).toBe(false)
    inPage('stop-recording-confirm')!.click()
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ path: '/api/timelapses/4/stop' })
    expect(app.find('[data-test=recording]').exists()).toBe(false)
  })

  it('says why there is no new picture', async () => {
    const problem = 'Die Webcam liefert kein Bild.'
    service(timelapses({ recording: running, timelapses: [running], problem }))
    await show()
    expect(app.get('[data-test=recording-problem]').text()).toBe(`Kein neues Bild: ${problem}`)
  })

  it('loads again when a picture was taken or a program started one', async () => {
    const state = service(timelapses({ recording: running, timelapses: [running] }))
    await show()
    const lists = () => calls.filter((call) => call.path === '/api/timelapses').length
    expect(lists()).toBe(1)
    sockets.last.send('status', makeStatus({ camera_light: true }))
    await flushPromises()
    expect(app.get('[data-test=recording]').text()).toContain('Nimmt gerade ein Bild auf …')
    expect(lists()).toBe(1)
    const more = { ...running, pictures: 3, last_number: 3 }
    state.now = timelapses({ recording: more, timelapses: [more] })
    sockets.last.send('status', makeStatus())
    await flushPromises()
    expect(lists()).toBe(2)
    expect(app.get('[data-test=recording]').text()).toContain('3 Bilder')
    expect(app.get('[data-test=recording] img').attributes('src')).toBe(
      '/api/timelapses/4/pictures/3',
    )
  })

  it('sets how often at once, with what that costs', async () => {
    service(timelapses({ timelapses: [timelapse()] }))
    await show()
    expect(texts('timelapse-estimate')[0]).toMatch(/672 Bilder, etwa 13,4\sMB .* 34 Sekunden/)
    expect(texts('timelapse-often')).toEqual([])
    await app.get('[data-test=timelapse-interval]').setValue('5')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({
      path: '/api/timelapses/settings',
      body: { interval_min: 5, with_program: false },
    })
    expect(texts('timelapse-often')[0]).toContain('288-mal am Tag')

    await app.get('[data-test=timelapse-program]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ body: { interval_min: 5, with_program: true } })
  })

  it('offers an interval that was set another way', async () => {
    service(timelapses({ settings: { interval_min: 45, with_program: false } }))
    await show()
    const select = app.get<HTMLSelectElement>('[data-test=timelapse-interval]')
    expect(select.element.selectedOptions[0]?.text.trim()).toBe('alle 45 Minuten')
  })

  it('deletes one after asking, but not the one that is recorded', async () => {
    service(timelapses({ recording: running, timelapses: [running, timelapse()] }), {
      'DELETE /api/timelapses/3': [200, timelapses({ recording: running, timelapses: [running] })],
    })
    await show()
    const [recorded, old] = app.findAll('[data-test=timelapse-delete]')
    expect(recorded!.attributes('disabled')).toBeDefined()
    await old!.trigger('click')
    expect(inPage('delete-timelapse')!.textContent).toMatch(/216 Bilder, 4,3\sMB/)
    inPage('delete-timelapse-confirm')!.click()
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ method: 'DELETE', path: '/api/timelapses/3' })
    expect(texts('timelapse')).toHaveLength(1)
  })

  it('leads to the hardware without a webcam, but still shows what there is', async () => {
    service(timelapses({ camera: false, timelapses: [timelapse()] }))
    await show()
    expect(app.get('[data-test=timelapse-none] a').attributes('href')).toBe('/settings/hardware')
    expect(app.find('[data-test=recording-start]').exists()).toBe(false)
    expect(texts('timelapse')).toHaveLength(1)
  })

  it('shows how it looks now, any other picture, and the whole film', async () => {
    const pictures = [1, 2, 3].map((number) => ({
      number,
      taken_at: NOW - 10 * 86_400 + (number - 1) * 43_200,
      bytes: 20_000,
    }))
    const drawn: number[] = []
    vi.stubGlobal('createImageBitmap', async (blob: Blob) => ({
      number: Number(await blob.text()),
      width: 640,
      height: 480,
      close: () => {},
    }))
    const context = new Proxy(
      {},
      {
        get: (_target, name) => {
          if (name === 'measureText') return () => ({ width: 100 })
          if (name !== 'drawImage') return () => {}
          return ({ number }: { number: number }) => drawn.push(number)
        },
        set: () => true,
      },
    )
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context as never)
    const picture = (number: number): Answer => [
      200,
      new Blob([String(number)], { type: 'image/jpeg' }),
    ]
    service(timelapses({ timelapses: [timelapse()] }), {
      'GET /api/timelapses/3/pictures': [200, pictures],
      'GET /api/timelapses/3/pictures/1': () => picture(1),
      'GET /api/timelapses/3/pictures/2': () => picture(2),
      'GET /api/timelapses/3/pictures/3': () => picture(3),
    })
    await show()
    await app.get('[data-test=timelapse-watch]').trigger('click')
    await vi.waitFor(() => expect(drawn).toEqual([3]))
    expect(inPage('where')!.textContent).toMatch(/^Tag 2, .*Bild 3 von 3$/)

    const slider = inPage('slider') as HTMLInputElement
    slider.value = '0'
    slider.dispatchEvent(new Event('input'))
    await vi.waitFor(() => expect(drawn).toEqual([3, 1]))
    expect(inPage('where')!.textContent).toMatch(/^Tag 1, .*Bild 1 von 3$/)

    inPage('play')!.click()
    await vi.waitFor(() => expect(drawn).toEqual([3, 1, 1, 2, 3]))
    await vi.waitFor(() => expect(inPage('play')!.getAttribute('aria-label')).toBe('Abspielen'))
    // happy-dom can't make videos, and the dialog says so
    expect(inPage('video-make')!.hasAttribute('disabled')).toBe(true)
    expect(inPage('timelapse-dialog')!.textContent).toContain('kann keine Videos erstellen')
  })
})
