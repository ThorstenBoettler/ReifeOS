// SPDX-License-Identifier: GPL-3.0-only
/** The box "Backup einspielen" on the page "System": pick one, look at it, put it back. */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { onSessionLost } from '@/api/client'
import type { components } from '@/api/schema'
import RestorePanel from '@/components/system/RestorePanel.vue'
import { makeI18n, type Locale } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { fakeApi, type Answer, type Call } from '@/testing/fakeApi'

type RestoreOut = components['schemas']['RestoreOut']
type Contents = components['schemas']['RestoreContents']
type Status = components['schemas']['RestoreStatusOut']

/** Wherever the test runs */
const MADE_AT = new Date(2026, 11, 25, 13, 0).getTime() / 1000
const NAME = 'ReifeOS-schrank_2026-12-25-130000_auto.tar.gz'
const NOTHING: RestoreOut = {
  impossible: '',
  impossible_en: '',
  phase: 'idle',
  source: null,
  file: null,
  received: 0,
  total: null,
  problem: '',
  problem_en: '',
  contents: null,
  running: false,
  last: null,
}
const CONTENTS: Contents = {
  created_at: MADE_AT,
  host: 'schrank',
  version: '0.11.0',
  users: ['Anna', 'Berta'],
  measured_from: MADE_AT - 86400,
  measured_to: MADE_AT,
  control: true,
  program: 'Salami',
  program_phase: 2,
  program_phases: 3,
  credentials: true,
  config: 'same',
  config_changes: [],
}
const LOADING: Partial<RestoreOut> = {
  phase: 'loading',
  source: 'nas',
  file: NAME,
  received: 1_000_000,
  total: 4_000_000,
}
const READY: Partial<RestoreOut> = { ...LOADING, phase: 'ready', contents: CONTENTS }

function status(stage: Status['stage'], message: string, message_en = message): Status {
  return {
    created_at: MADE_AT,
    stage,
    message,
    message_en,
    started_at: MADE_AT + 1000,
    updated_at: MADE_AT + 1060,
  }
}

let panel: VueWrapper
let calls: Call[]
/** The answers to `GET /api/system/restore`, one after the other; the last one stays. */
let answers: (Partial<RestoreOut> | 'offline' | 401)[]
/** What the file upload gets as an answer. */
let uploaded: Answer
let uploads: { url: string; name: string }[]

function serve(...first: typeof answers): void {
  answers = first
  uploads = []
  const files = [
    { name: NAME, bytes: 4_000_000, at: MADE_AT, auto: true },
    { name: 'Keller.tar.gz', bytes: 3_000_000, at: MADE_AT - 86400, auto: false },
  ]
  ;({ calls } = fakeApi({
    'GET /api/system/restore': () => {
      const next = answers.length > 1 ? answers.shift()! : answers[0]!
      if (next === 'offline') throw new TypeError('Failed to fetch')
      if (next === 401) return [401, { detail: 'nicht angemeldet' }]
      return [200, { ...NOTHING, ...next }]
    },
    'GET /api/system/restore/files': [200, { files }],
    'POST /api/system/restore/fetch': [202, { ...NOTHING, ...LOADING }],
    'DELETE /api/system/restore': [200, NOTHING],
    'POST /api/system/restore': [202, { ...NOTHING, ...READY, running: true }],
  }))
  const forJson = globalThis.fetch
  vi.stubGlobal('fetch', (input: Request | string, init?: RequestInit) => {
    if (typeof input !== 'string') return forJson(input)
    uploads.push({ url: input, name: (init?.body as File).name })
    if (uploaded[1] === undefined) return Promise.resolve(new Response('<html>', { status: 413 }))
    return Promise.resolve(new Response(JSON.stringify(uploaded[1]), { status: uploaded[0] }))
  })
}

async function open(locale: Locale = 'de'): Promise<void> {
  panel = mount(RestorePanel, {
    attachTo: document.body,
    props: { pollMs: 1000 },
    global: { plugins: [makeI18n(locale)] },
  })
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ').trim()
const shown = () => plain(panel.text())
const button = (name: string) => panel.get(`[data-test=restore-${name}]`)
const sent = (method: string) => calls.filter((call) => call.method === method)

async function wait(): Promise<void> {
  await vi.advanceTimersByTimeAsync(1000)
  await flushPromises()
}

async function pickFile(name = 'backup.tar.gz'): Promise<void> {
  const input = button('picker').element as HTMLInputElement
  Object.defineProperty(input, 'files', { configurable: true, value: [new File(['x'], name)] })
  await button('picker').trigger('change')
  await flushPromises()
}

/** Press "Dieses Backup einspielen", say yes; returns what the question says. */
async function confirm(): Promise<string> {
  await button('start').trigger('click')
  await flushPromises()
  const question = plain(document.querySelector('[data-test=restore]')?.textContent)
  document.querySelector<HTMLButtonElement>('[data-test=restore-confirm]')!.click()
  await flushPromises()
  return question
}

describe('restoring a backup', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setActivePinia(createPinia())
  })

  afterEach(() => {
    panel.unmount()
    vi.useRealTimers()
    onSessionLost(() => {})
  })

  it('takes one from the NAS', async () => {
    serve({}, LOADING, { ...LOADING, phase: 'checking' }, READY)
    await open()
    await button('nas').trigger('click')
    await flushPromises()
    const files = panel.findAll('[data-test=restore-pick]').map((file) => plain(file.text()))
    expect(files).toEqual([
      `25.12.2026, 13:00automatisch4 MB${NAME}`,
      '24.12.2026, 13:003 MBKeller.tar.gz',
    ])

    await panel.get('[data-test=restore-pick]').trigger('click')
    await flushPromises()
    expect(sent('POST')[0]?.body).toEqual({ name: NAME, bytes: 4_000_000 })
    expect(panel.find('[data-test=restore-pick]').exists()).toBe(false)
    expect(plain(button('progress').text())).toBe(`Lade ${NAME}: 1 MB von 4 MB`)
    expect(button('nas').attributes('disabled')).toBeDefined()
    await wait()
    await wait()
    expect(plain(button('progress').text())).toBe('Das Backup wird geprüft …')
    await wait()
    expect(panel.find('[data-test=restore-progress]').exists()).toBe(false)
    const contents = plain(button('contents').text())
    expect(contents).toContain('25.12.2026, 13:00 auf „schrank“ mit ReifeOS 0.11.0')
    expect(contents).toContain('Anna, Berta')
    expect(contents).toContain('24.12.2026, 13:00 bis 25.12.2026, 13:00')
    expect(contents).toContain('„Salami“ geht in Phase 2 von 3 weiter')
    expect(contents).toContain('läuft danach')
    expect(contents).not.toContain('Konfiguration')
    const asked = sent('GET').length
    await wait()
    expect(sent('GET')).toHaveLength(asked) // nothing goes on any more
  })

  it('takes a file of this device', async () => {
    serve({}, { ...LOADING, source: 'upload' }, READY)
    uploaded = [202, { ...NOTHING, ...LOADING, phase: 'checking' }]
    await open()
    await pickFile('mein Backup.tar.gz')
    expect(uploads).toEqual([
      {
        url: '/api/system/restore/upload?name=mein%20Backup.tar.gz',
        name: 'mein Backup.tar.gz',
      },
    ])
    await wait()
    await wait()
    expect(panel.find('[data-test=restore-contents]').exists()).toBe(true)
  })

  it('says why a file does not work', async () => {
    serve({}, {})
    uploaded = [422, { detail: 'Es kam keine Datei an.', detail_en: 'No file arrived.' }]
    await open()
    await pickFile()
    expect(shown()).toContain('Es kam keine Datei an.')

    uploaded = [413] // from a proxy, without a reason
    await pickFile()
    expect(shown()).toContain('Der Proxy vor ReifeOS nimmt so große Dateien nicht an.')
    expect(shown()).not.toContain('Es kam keine Datei an.')
  })

  it('says why a backup does not work, in the language of the page', async () => {
    serve({
      problem: 'Das ist kein Backup von ReifeOS.',
      problem_en: 'This is not a backup from ReifeOS.',
    })
    await open('en')
    expect(shown()).toContain('This backup does not work: This is not a backup from ReifeOS.')
  })

  it('asks before it replaces anything, and follows until everyone is logged out', async () => {
    serve(
      READY,
      { ...READY, running: true, last: status('switch', 'Halte ReifeOS an') },
      'offline',
      'offline',
      401,
    )
    await open()
    const lost = vi.fn()
    onSessionLost(lost)
    expect(useAuthStore().restoring).toBe(false)
    const question = await confirm()
    expect(question).toContain('Backup vom 25.12.2026, 13:00 einspielen?')
    expect(question).toContain('Alle müssen sich neu anmelden')
    expect(sent('POST')).toEqual([
      { method: 'POST', path: '/api/system/restore', body: { config: false } },
    ])
    expect(plain(button('running').text())).toBe('Einspielen startet …')
    expect(panel.find('[data-test=restore-contents]').exists()).toBe(false)
    expect(useAuthStore().restoring).toBe(true) // the login then says why
    await wait()
    expect(plain(button('running').text())).toBe('Halte ReifeOS an')
    await wait()
    expect(plain(button('running').text())).toBe('ReifeOS startet neu …')
    await wait()
    expect(lost).not.toHaveBeenCalled()
    await wait()
    expect(lost).toHaveBeenCalledOnce()
    await wait()
    expect(lost).toHaveBeenCalledOnce() // it stops asking
  })

  it('tells when the old data are back', async () => {
    const message = 'Backup vom 25.12.2026 13:00 nicht eingespielt: ReifeOS läuft wieder.'
    serve(READY, 'offline', { last: status('rolled_back', message) })
    await open()
    await confirm()
    await wait()
    await wait()
    expect(shown()).toContain(`Letztes Einspielen 25. Dez., 13:17: ${message}`)
    expect(useAuthStore().restoring).toBe(false)
    expect(button('nas').attributes('disabled')).toBeUndefined()
  })

  it('takes over the configuration only if wanted', async () => {
    const contents: Contents = {
      ...CONTENTS,
      config: 'different',
      config_changes: ['hardware.scales', 'api.port'],
    }
    serve({ ...READY, contents })
    await open()
    expect(shown()).toContain('Anders als auf dem Pi: hardware.scales, api.port.')
    await confirm()
    expect(sent('POST').at(-1)?.body).toEqual({ config: true })
    panel.unmount()

    serve({ ...READY, contents })
    await open()
    await button('config').trigger('click')
    await confirm()
    expect(sent('POST').at(-1)?.body).toEqual({ config: false })
  })

  it('shows what is not in the backup', async () => {
    const contents: Contents = {
      ...CONTENTS,
      measured_from: null,
      measured_to: null,
      control: false,
      program: null,
      program_phase: null,
      program_phases: 0,
      credentials: false,
      config: 'unusable',
    }
    serve({ ...READY, contents })
    await open()
    const text = plain(button('contents').text())
    for (const part of [
      'Messwertekeine',
      'Reifeprogrammkeines läuft',
      'Regelungist danach angehalten',
      'die auf dem Pi bleiben',
      'Die Konfiguration im Backup passt hier nicht',
    ])
      expect(text).toContain(part)
  })

  it('discards it', async () => {
    serve(READY)
    await open()
    await button('discard').trigger('click')
    await flushPromises()
    expect(sent('DELETE')).toHaveLength(1)
    expect(panel.find('[data-test=restore-contents]').exists()).toBe(false)
  })

  it('cannot replace anything on a PC', async () => {
    serve({ ...READY, impossible: 'Einspielen geht nur auf einem Pi.', impossible_en: '' })
    await open()
    expect(button('impossible').text()).toBe('Einspielen geht nur auf einem Pi.')
    expect(button('start').attributes('disabled')).toBeDefined()
  })
})
