// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import type { components } from '@/api/schema'
import { makeI18n, type Locale } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Answer, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

type Run = components['schemas']['RunSummary']

const DAY = 86_400
const START = 1_796_115_600 // 2026-12-01 10:00 in Berlin

function run(id: number, values: Partial<Run> = {}): Run {
  return {
    id,
    program_id: 1,
    program_name: `Salami ${id}`,
    started_at: START,
    running: false,
    ended_at: START + 28 * DAY + 3600,
    end_reason: 'finished',
    phase: 28,
    phases: 28,
    ...values,
  }
}

const RUNS = [
  run(3, { running: true, ended_at: null, end_reason: '', phase: 2 }),
  run(2, { end_reason: 'stopped', ended_at: START + 7200, phase: 1 }),
  run(1),
]

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let router: Router
let saved: { name: string; url: string }[]

function serve(routes: Record<string, Answer | Handler> = {}) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/programs': [200, []],
    'GET /api/program-runs': [200, RUNS],
    ...routes,
  }))
}

async function open(path = '/programs?tab=reports', language: Locale = 'de') {
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n(language)] },
  })
  await flushPromises()
}

const plain = (text: string) => text.replace(/\s+/g, ' ')
const rows = () => app.findAll('[data-test=run]')
const buttons = () => app.findAll('[data-test=run-report]')
const asked = (path: string) => calls.filter((call) => call.path === path)

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
  saved = []
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ name: this.download, url: this.href })
  })
  serve()
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

describe('curing reports', () => {
  it('has a tab beside the programs, in the address', async () => {
    await open('/programs')
    expect(app.find('[data-test=runs]').exists()).toBe(false)
    await app.get('[data-test=tab-reports]').trigger('mousedown')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ tab: 'reports' })
    expect(rows()).toHaveLength(3)
    await app.get('[data-test=tab-programs]').trigger('mousedown')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('lists every run with its state, times and how far it came', async () => {
    await open()
    const [going, stopped, finished] = rows().map((row) => plain(row.text()))
    expect(going).toContain('Salami 3 läuft')
    expect(going).toContain('seit 01.12.2026')
    expect(going).toContain('Phase 2 von 28')
    expect(stopped).toContain('angehalten01.12.20262 Std., Phase 1 von 28')
    expect(finished).toContain('Salami 1 fertig')
    expect(finished).toContain('01.12.2026 bis 29.12.2026')
    expect(finished).toContain('28 Tage')
    expect(finished).not.toContain('Phase')
  })

  it('saves the report under the name the service gives it', async () => {
    let answer: (value: Answer) => void = () => {}
    serve({
      'GET /api/program-runs/1/report': () => new Promise<Answer>((resolve) => (answer = resolve)),
    })
    await open()
    await buttons()[2]!.trigger('click')
    await flushPromises()
    // it takes the Pi some seconds: no second one meanwhile
    expect(buttons()[2]!.text()).toBe('Wird erstellt …')
    expect(buttons().every((button) => button.attributes('disabled') !== undefined)).toBe(true)

    const headers = {
      'content-type': 'application/pdf',
      'content-disposition':
        'attachment; filename="x.pdf"; filename*=UTF-8\'\'Reifeprotokoll%20S%C3%BClze%202026-12-01.pdf',
    }
    answer([200, new Response('%PDF', { headers })])
    await flushPromises()
    expect(saved).toHaveLength(1)
    expect(saved[0]!.name).toBe('Reifeprotokoll Sülze 2026-12-01.pdf')
    expect(saved[0]!.url).toMatch(/^blob:/)
    expect(app.get('.runs [role=status]').text()).toBe('Das Protokoll von „Salami 1“ ist fertig.')
    expect(buttons()[2]!.text()).toBe('PDF')
    expect(asked('/api/program-runs/1/report')[0]!.query).toEqual({
      switchings: 'false',
      lang: 'de',
    })
  })

  it('appends every switching when asked to', async () => {
    serve({
      'GET /api/program-runs/3/report': [200, new Blob(['%PDF'], { type: 'application/pdf' })],
    })
    await open()
    await app.get('[data-test=report-switchings]').trigger('click')
    await buttons()[0]!.trigger('click')
    await flushPromises()
    expect(asked('/api/program-runs/3/report')[0]!.query).toEqual({
      switchings: 'true',
      lang: 'de',
    })
    expect(saved[0]!.name).toBe('Reifeprotokoll 3.pdf')
  })

  it('asks for the report in the language of the page', async () => {
    serve({
      'GET /api/program-runs/3/report': [200, new Blob(['%PDF'], { type: 'application/pdf' })],
    })
    await open('/programs?tab=reports', 'en')
    await buttons()[0]!.trigger('click')
    await flushPromises()
    expect(asked('/api/program-runs/3/report')[0]!.query).toEqual({
      switchings: 'false',
      lang: 'en',
    })
    expect(saved[0]!.name).toBe('Curing report 3.pdf')
  })

  it('says beside the run why there is no report', async () => {
    serve({ 'GET /api/program-runs/2/report': [404, { detail: 'Gibt es nicht.' }] })
    await open()
    await buttons()[1]!.trigger('click')
    await flushPromises()
    expect(rows()[1]!.get('[role=alert]').text()).toBe('Gibt es nicht.')
    expect(rows()[2]!.find('[role=alert]').exists()).toBe(false)
    expect(saved).toEqual([])
    expect(buttons()[1]!.attributes('disabled')).toBeUndefined()
  })

  it('loads older runs on request', async () => {
    const page = Array.from({ length: 50 }, (_, i) => run(80 - i))
    serve({
      'GET /api/program-runs': (request): Answer => {
        const before = new URL(request.url).searchParams.get('before')
        return [200, before === '31' ? [run(30)] : page]
      },
    })
    await open()
    await app.get('[data-test=runs-older]').trigger('click')
    await flushPromises()
    expect(rows()).toHaveLength(51)
    expect(app.find('[data-test=runs-older]').exists()).toBe(false)
  })

  it('follows the program that runs', async () => {
    await open()
    const times: number[] = []
    const program = { id: 3, running: true, phase: 1 }
    for (const next of [null, null, program, { ...program, phase: 2 }, { ...program, phase: 2 }]) {
      sockets.last.send('status', makeStatus({ program: next } as never))
      await flushPromises()
      times.push(asked('/api/program-runs').length)
    }
    // once more with the first status: what happened before it, nobody else tells
    expect(times).toEqual([2, 2, 3, 4, 4])
  })

  it('shows a program that started before the first status came', async () => {
    let runs = [run(1)]
    serve({ 'GET /api/program-runs': (): Answer => [200, runs] })
    await open()
    expect(rows()).toHaveLength(1)
    runs = [RUNS[0]!, run(1)]
    const program = { id: 3, running: true, phase: 2 }
    sockets.last.send('status', makeStatus({ program } as never))
    await flushPromises()
    expect(plain(rows()[0]!.text())).toContain('Salami 3 läuft')
  })

  it('keeps the newest list when an older answer comes late', async () => {
    const answers: ((value: Answer) => void)[] = []
    serve({
      'GET /api/program-runs': () => new Promise<Answer>((resolve) => answers.push(resolve)),
    })
    await open()
    sockets.last.send('status', makeStatus())
    await flushPromises()
    answers[1]!([200, RUNS])
    await flushPromises()
    answers[0]!([200, [run(1)]])
    await flushPromises()
    expect(rows()).toHaveLength(3)
  })

  it('explains the empty list', async () => {
    serve({ 'GET /api/program-runs': [200, []] })
    await open()
    expect(app.get('[data-test=runs-none]').text()).toContain(
      'Noch ist kein Reifeprogramm gelaufen',
    )
  })
})
