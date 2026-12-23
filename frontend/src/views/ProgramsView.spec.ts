// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Answer, type Call, type Handler } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let router: Router

const phase = (duration_hours: number, temperature: number | null, humidity: number | null) => ({
  duration_hours,
  mode: 3,
  temperature,
  humidity,
  circulation_duration_s: 600,
  circulation_period_s: 1800,
  exhaust_duration_s: null,
  exhaust_period_s: null,
  comment: '',
})

const PROGRAMS = [
  {
    id: 1,
    name: 'Salami Milano',
    description: 'Kaliber 60',
    phases: [{ ...phase(48, 22, 92), comment: 'Angären' }, phase(72, 18, 80), phase(240, 15, null)],
    hours: 360,
    created_at: 0,
    updated_at: 0,
  },
  {
    id: 2,
    name: 'Coppa',
    description: '',
    phases: [phase(24, 14, 80)],
    hours: 24,
    created_at: 0,
    updated_at: 0,
  },
]

function run(programId: number, name: string, at: number) {
  return {
    id: 7,
    program_id: programId,
    program_name: name,
    phases: PROGRAMS.find((p) => p.id === programId)!.phases,
    start_phase: 1,
    start_hour: 1,
    started_at: 1_765_900_000,
    running: true,
    ended_at: null,
    end_reason: '',
    picked_up: true,
    phase: at,
    hour: 5,
    phase_elapsed_s: 4 * 3600,
    phase_remaining_s: 68 * 3600,
    remaining_s: 300 * 3600,
  }
}

const CSV_HEAD =
  'modus,setpoint_humidity,setpoint_temperature,circulation_air_duration,circulation_air_period,exhaust_air_duration,exhaust_air_period,hours,comment'

function serve(routes: Record<string, Answer | Handler> = {}) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/programs': [200, structuredClone(PROGRAMS)],
    'PUT /api/programs/1': (_request, body) => [200, { ...PROGRAMS[0], ...(body as object) }],
    'POST /api/programs': (_request, body) => [201, { ...(body as object), id: 9, hours: 24 }],
    'DELETE /api/programs/2': [204],
    'DELETE /api/program-run': [200, {}],
    'POST /api/program-run': [201, {}],
    ...routes,
  }))
}

async function open(path = '/programs?id=1') {
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const plain = (text: string) => text.replace(/\s+/g, ' ')
const text = (selector: string) => plain(app.get(selector).text())
const sent = (method: string) => calls.filter((call) => call.method === method)
const body = () => plain(document.body.textContent ?? '')

async function type(selector: string, value: string) {
  const input = app.get(selector)
  await input.setValue(value)
  await input.trigger('blur')
  await flushPromises()
}

describe('aging programs', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
    sockets = fakeSocket()
  })

  afterEach(() => {
    app.unmount()
    document.body.innerHTML = ''
  })

  it('lists the programs, marks the running one and searches', async () => {
    serve()
    await open('/programs')
    sockets.last.send('status', makeStatus({ program: run(1, 'Salami Milano', 2) }))
    await flushPromises()
    expect(text('.list')).toContain('2 Programme, eines läuft gerade')
    expect(text('.list .active')).toMatch(/Salami Milano\s*läuft\s*15 Tage, 3 Phasen/)
    // without a choice the running program is open
    expect(app.get<HTMLInputElement>('[data-test=program-name]').element.value).toBe(
      'Salami Milano',
    )
    expect(text('[data-test=run-note]')).toContain('gerade in Phase 2 (Tag 1 von 3).')
    expect(text('[data-test=phase-2]')).toContain('läuft')
    expect(text('[data-test=phase-1] .name')).toBe('Angären')
    expect(text('[data-test=phase-1] .compact')).toBe(
      '2 Tage · 22,0 °C · 92 % · Automatik + BefeuchtenUmluft 10 min an, 30 min PauseAbluft wie davor',
    )
    expect(text('[data-test=phase-3]')).toContain('wie davor')

    await app.get('.search input').setValue('cop')
    expect(app.findAll('.list li').map((li) => plain(li.text()))).toEqual(['Coppa 1 Tag, 1 Phase'])
  })

  it('saves a changed phase and says what changed', async () => {
    serve()
    await open()
    await app.get('[data-test=phase-2] .name').trigger('click')
    await type('[data-test=phase-editor-2] [data-test=phase-humidity] input', '76')
    expect(text('[data-test=unsaved]')).toContain(
      'Nicht gespeichert: Phase 2, Luftfeuchte von 80 % auf 76 %',
    )
    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    const [put] = sent('PUT')
    expect(put!.path).toBe('/api/programs/1')
    const phases = (put!.body as { phases: { humidity: number | null }[] }).phases
    expect(phases.map((p) => p.humidity)).toEqual([92, 76, null])
    expect(text('[data-test=unsaved] [role=status]')).toBe(
      'Gespeichert: Phase 2, Luftfeuchte von 80 % auf 76 %.',
    )
  })

  it('shows why the service refused the change', async () => {
    serve({ 'PUT /api/programs/1': [409, { detail: '„Salami Milano“ läuft gerade in Phase 3.' }] })
    await open()
    await app.get('[data-test=phase-3] [aria-label*="weitere Aktionen"]').trigger('keydown', {
      key: 'Enter',
    })
    await flushPromises()
    const items = [...document.querySelectorAll<HTMLElement>('[role=menuitem]')]
    items.find((item) => item.textContent?.trim() === 'Entfernen')!.click()
    await flushPromises()
    expect(text('[data-test=unsaved]')).toContain('Phasen (2 statt 3)')
    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    expect(text('[data-test=unsaved] [role=alert]')).toBe(
      '„Salami Milano“ läuft gerade in Phase 3.',
    )
  })

  it('creates a program', async () => {
    serve()
    await open('/programs')
    await app.get('[data-test=new-program]').trigger('click')
    await flushPromises()
    await app.get('[data-test=program-name]').setValue('Lachsschinken')
    await app.get('[data-test=save]').trigger('click')
    await flushPromises()
    const [post] = sent('POST')
    expect(post!.body).toMatchObject({
      name: 'Lachsschinken',
      phases: [{ duration_hours: 24, mode: 3, temperature: 15, humidity: 80 }],
    })
    expect(router.currentRoute.value.query).toEqual({ id: '9' })
    expect(text('[data-test=unsaved] [role=status]')).toBe('Gespeichert: neues Programm.')
    expect(text('.list')).toContain('Lachsschinken')
  })

  it('keeps an imported program while the list is still on its way', async () => {
    // seen in the browser tests: the list came after the import and lacked the new program
    let release = () => {}
    const late = new Promise<void>((resolve) => (release = resolve))
    let lists = 0
    serve({
      'GET /api/programs': async (): Promise<Answer> => {
        lists++
        if (lists === 1) {
          await late
          return [200, []]
        }
        return [200, [{ ...structuredClone(PROGRAMS[0]!), id: 9, name: 'Bresaola' }]]
      },
    })
    await open('/programs')
    const input = app.get<HTMLInputElement>('[data-test=program-file]')
    Object.defineProperty(input.element, 'files', {
      value: [new File([`${CSV_HEAD}\n4,93,20,10,60,,,24,'Angären'\n`], 'Bresaola.csv')],
      configurable: true,
    })
    await input.trigger('change')
    await flushPromises()
    release()
    await flushPromises()
    expect(lists).toBe(2)
    expect(router.currentRoute.value.query).toEqual({ id: '9' })
    expect(app.get<HTMLInputElement>('[data-test=program-name]').element.value).toBe('Bresaola')
  })

  it('imports a CSV file from Pi-Ager', async () => {
    serve()
    await open('/programs')
    const csv =
      'modus,setpoint_humidity,setpoint_temperature,circulation_air_duration,circulation_air_period,exhaust_air_duration,exhaust_air_period,hours,comment\n' +
      "4,93,20,10,60,,,24,'Angären'\n"
    const input = app.get<HTMLInputElement>('[data-test=program-file]')
    Object.defineProperty(input.element, 'files', {
      value: [new File([csv], 'Bresaola.csv', { type: 'text/csv' })],
      configurable: true,
    })
    await input.trigger('change')
    await flushPromises()
    expect(sent('POST')[0]!.body).toEqual({
      name: 'Bresaola',
      description: '',
      phases: [
        {
          mode: 4,
          humidity: 93,
          temperature: 20,
          circulation_duration_s: 600,
          circulation_period_s: 3600,
          exhaust_duration_s: null,
          exhaust_period_s: null,
          duration_hours: 24,
          comment: 'Angären',
        },
      ],
    })
    expect(router.currentRoute.value.query).toEqual({ id: '9' })

    Object.defineProperty(input.element, 'files', {
      value: [new File(['name;hours\n1;2'], 'Falsch.csv')],
      configurable: true,
    })
    await input.trigger('change')
    await flushPromises()
    expect(text('.list [role=alert]')).toContain('Die Datei ist weder ein Reifeprogramm aus')
  })

  /** Picks a file with the import button's file input. */
  async function pickFile(name: string, content: string) {
    const input = app.get<HTMLInputElement>('[data-test=program-file]')
    Object.defineProperty(input.element, 'files', {
      value: [new File([content], name)],
      configurable: true,
    })
    await input.trigger('change')
    await flushPromises()
  }

  it('exports a ReifeOS file and imports it next to the program', async () => {
    const taken = ['Salami Milano', 'Salami Milano (importiert)']
    serve({
      'POST /api/programs': (_request, body) => {
        const { name } = body as { name: string }
        return taken.includes(name)
          ? [409, { detail: `Es gibt schon ein Reifeprogramm „${name}“.` }]
          : [201, { ...(body as object), id: 9, hours: 360 }]
      },
    })
    const blobs: Blob[] = []
    const names: string[] = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
      blobs.push(blob as Blob)
      return 'blob:test'
    })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      names.push(this.download)
    })
    await open()
    await app.get('[data-test=export-program]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const items = [...document.querySelectorAll<HTMLElement>('[role=menuitem]')]
    expect(items.map((item) => plain(item.textContent ?? '').trim())).toEqual([
      'ReifeOS-Datei Mit allem, was zum Programm gehört',
      'CSV für Pi-Ager Ohne Beschreibung',
    ])
    items[0]!.click()
    await flushPromises()
    vi.restoreAllMocks()
    expect(names).toEqual(['Salami Milano.json'])

    await pickFile('download (3).json', await blobs[0]!.text())
    const { name, description, phases } = PROGRAMS[0]!
    expect(sent('POST').map((call) => (call.body as { name: string }).name)).toEqual([
      ...taken,
      'Salami Milano (importiert) 2',
    ])
    expect(sent('POST').at(-1)!.body).toEqual({
      name: `${name} (importiert) 2`,
      description,
      phases,
    })
    expect(router.currentRoute.value.query).toEqual({ id: '9' })
  })

  it('says what does not fit in a ReifeOS file', async () => {
    serve()
    await open('/programs')
    const file = (program: object, version = 1) =>
      JSON.stringify({ format: 'reifeos-reifeprogramm', version, program })
    const complaint = async (content: string) => {
      await pickFile('Salami.json', content)
      return text('.list [role=alert]')
    }
    const phases = [{ duration_hours: 24 }, { duration_hours: 24, humidity: 120 }]
    expect(await complaint(file({ name: 'Salami', phases }))).toBe(
      'Phase 2, Feld „humidity“: erlaubt ist eine Zahl von 0 bis 95.',
    )
    expect(await complaint(file({ name: 'Salami', autor: 'Rudi', phases }))).toBe(
      'Programm: Das Feld „autor“ kennt ReifeOS nicht.',
    )
    expect(await complaint(file({}, 2))).toContain('aus einer neueren Version von ReifeOS')
    expect(await complaint('{"format": ')).toContain('beschädigt oder unvollständig')
    expect(sent('POST')).toEqual([])
  })

  it('starts a program from a later phase, ending the one that runs', async () => {
    serve()
    await open('/programs?id=1')
    sockets.last.send('status', makeStatus({ program: run(2, 'Coppa', 1) }))
    await flushPromises()
    await app.get('[data-test=start-program]').trigger('click')
    await flushPromises()
    expect(body()).toContain('Gerade läuft „Coppa“. Es wird dafür beendet.')
    const select = document.querySelector('[data-test=start-phase]') as HTMLSelectElement
    select.value = '2'
    select.dispatchEvent(new Event('change'))
    await flushPromises()
    ;(document.querySelector('[data-test=start-confirm]') as HTMLElement).click()
    await flushPromises()
    expect(calls.filter((c) => c.path === '/api/program-run')).toEqual([
      { method: 'DELETE', path: '/api/program-run', body: undefined },
      { method: 'POST', path: '/api/program-run', body: { program_id: 1, phase: 2, hour: 1 } },
    ])
  })

  it('deletes a program after asking', async () => {
    serve()
    await open('/programs?id=2')
    await app.get('[data-test=remove-program]').trigger('click')
    await flushPromises()
    expect(body()).toContain('„Coppa“ löschen?')
    ;(document.querySelector('[data-test=remove-confirm]') as HTMLElement).click()
    await flushPromises()
    expect(sent('DELETE')[0]!.path).toBe('/api/programs/2')
    expect(router.currentRoute.value.query).toEqual({})
    expect(text('.list')).not.toContain('Coppa')
  })
})
