// SPDX-License-Identifier: GPL-3.0-only
/** The box "Update" on the page "System": newest version, install it, follow it. */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { components } from '@/api/schema'
import UpdatePanel from '@/components/system/UpdatePanel.vue'
import { makeI18n, type Locale } from '@/i18n'
import { fakeApi, type Answer, type Call } from '@/testing/fakeApi'

type UpdateInfo = components['schemas']['UpdateInfo']
type StatusOut = components['schemas']['StatusOut']

const RELEASE = {
  version: '0.8.1',
  name: 'ReifeOS 0.8.1',
  published_at: '2026-12-24T10:00:00Z',
  url: 'https://github.com/ThorstenBoettler/ReifeOS/releases/tag/v0.8.1',
  notes: '- Fehler beim Abtauen behoben',
  notes_since: null,
  notes_en: '',
  size: 9_000_000,
}
const INFO: UpdateInfo = {
  current: '0.8.0',
  problem: '',
  problem_en: '',
  auto_check: true,
  latest: RELEASE,
  newer: true,
  checked_at: 1_766_570_400,
  check_error: '',
  check_error_en: '',
  running: false,
  last: null,
}

function status(
  stage: StatusOut['stage'],
  message: string,
  to = '0.8.1',
  message_en = '',
): StatusOut {
  return {
    from_version: '0.8.0',
    to_version: to,
    stage,
    message,
    message_en,
    started_at: 1_766_570_000,
    updated_at: 1_766_570_100,
  }
}

let panel: VueWrapper
let calls: Call[]
let reload: ReturnType<typeof vi.fn<() => void>>
/** The answers to `GET /api/system/update`, one after the other; the last one stays. */
let answers: (Answer | 'offline')[]

function serve(first: Partial<UpdateInfo> = {}) {
  answers = [[200, { ...INFO, ...first }]]
  ;({ calls } = fakeApi({
    'GET /api/system/update': () => {
      const next = answers.length > 1 ? answers.shift()! : answers[0]!
      if (next === 'offline') throw new TypeError('Failed to fetch')
      return next
    },
    'POST /api/system/update/check': () => [200, { ...INFO, checked_at: 1_766_574_000 }],
    'POST /api/system/update': [202, { version: '0.8.1' }],
  }))
}

async function open(locale: Locale = 'de'): Promise<void> {
  reload = vi.fn<() => void>()
  panel = mount(UpdatePanel, {
    attachTo: document.body,
    props: { pollMs: 3000, reload },
    global: { plugins: [makeI18n(locale)] },
  })
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ').trim()
const posts = () => calls.filter((call) => call.method === 'POST')

/** Press "Auf … aktualisieren", say yes; returns what the question says. */
async function install(): Promise<string> {
  await panel.get('[data-test=update-install]').trigger('click')
  await flushPromises()
  const question = document.querySelector('[data-test=update]')?.textContent ?? ''
  document.querySelector<HTMLElement>('[data-test=update-confirm]')!.click()
  await flushPromises()
  return plain(question)
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
})

afterEach(() => {
  panel.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('the update box', () => {
  it('shows the version that runs and the newest one', async () => {
    serve()
    await open()
    expect(panel.get('[data-test=update-current]').text()).toBe('0.8.0')
    expect(plain(panel.get('[data-test=update-latest]').text())).toBe(
      '0.8.1 vom 24.12.2026 Auf GitHub',
    )
    expect(panel.get('[data-test=update-latest] a').attributes('href')).toBe(RELEASE.url)
    expect(panel.get('[data-test=update-notes] li').text()).toBe('Fehler beim Abtauen behoben')
    expect(plain(panel.get('[data-test=update-install]').text())).toBe('Auf 0.8.1 aktualisieren')
    expect(plain(panel.text())).toContain('Sieht einmal am Tag selbst nach, zuletzt')
  })

  it('says in English what the service says', async () => {
    serve({
      problem: 'current zeigt nicht auf 0.8.0',
      problem_en: 'current does not point to 0.8.0',
      check_error: 'GitHub ist nicht erreichbar',
      check_error_en: 'GitHub cannot be reached',
      last: status('failed', 'Das Update scheiterte.', '0.8.1', 'The update failed.'),
    })
    await open('en')
    expect(plain(panel.get('[data-test=update-problem]').text())).toContain(
      'current does not point to 0.8.0',
    )
    expect(plain(panel.get('[data-test=update-check-error]').text())).toContain(
      'GitHub cannot be reached',
    )
    expect(plain(panel.text())).toContain('The update failed.')

    answers = [
      [
        200,
        { ...INFO, running: true, last: status('test', 'Prüfe', '0.8.1', 'Checking the file') },
      ],
    ]
    panel.unmount()
    await open('en')
    expect(plain(panel.get('[data-test=update-running]').text())).toBe('Checking the file')
  })

  it('shows what is new in every version since the one that runs', async () => {
    const notes = [
      '## 0.8.2 (24.12.2026)',
      '### Behoben',
      '- Schritte gleich sichtbar',
      '## 0.8.1 (23.12.2026)',
      '### Behoben',
      '- Hotspot ohne WLAN',
    ].join('\n\n')
    serve({ latest: { ...RELEASE, version: '0.8.2', notes, notes_since: '0.8.0' } })
    await open()
    expect(panel.get('summary').text()).toBe('Alles Neue seit 0.8.0')
    const shown = panel.get('[data-test=update-notes]')
    expect(shown.findAll('h2').map((heading) => heading.text())).toEqual([
      '0.8.2 (24.12.2026)',
      '0.8.1 (23.12.2026)',
    ])
    expect(shown.findAll('li').map((item) => item.text())).toEqual([
      'Schritte gleich sichtbar',
      'Hotspot ohne WLAN',
    ])
  })

  it('shows it in English, if there is an English text', async () => {
    const latest = {
      ...RELEASE,
      notes: '## 0.8.1 (23.12.2026)\n\n### Behoben\n\n- Hotspot ohne WLAN',
      notes_since: '0.8.0',
      notes_en: '## 0.8.1 (23.12.2026)\n\n### Fixed\n\n- Hotspot without WLAN',
    }
    serve({ latest })
    await open('en')
    expect(panel.get('summary').text()).toBe('Everything new since 0.8.0')
    const shown = panel.get('[data-test=update-notes]')
    expect(shown.findAll('h2, h3, li').map((part) => part.text())).toEqual([
      '0.8.1 (Dec 23, 2026)',
      'Fixed',
      'Hotspot without WLAN',
    ])
    panel.unmount()

    // a version from before the English changelog
    serve({ latest: { ...latest, notes_en: '' } })
    await open('en')
    expect(panel.get('[data-test=update-notes] li').text()).toBe('Hotspot ohne WLAN')
    panel.unmount()

    serve({ latest })
    await open()
    expect(panel.get('[data-test=update-notes] li').text()).toBe('Hotspot ohne WLAN')
  })

  it('names the version when only its own text could be loaded', async () => {
    serve()
    await open()
    expect(panel.get('summary').text()).toBe('Neu in 0.8.1')
  })

  it('says when there is nothing newer', async () => {
    serve({ latest: { ...RELEASE, version: '0.8.0' }, newer: false })
    await open()
    expect(panel.get('[data-test=update-up-to-date]').text()).toBe(
      'ReifeOS ist auf dem neuesten Stand.',
    )
    expect(panel.find('[data-test=update-install]').exists()).toBe(false)
    expect(panel.find('[data-test=update-notes]').exists()).toBe(false)
  })

  it('looks on GitHub when asked', async () => {
    serve({ latest: null, newer: false, checked_at: null })
    await open()
    expect(panel.get('[data-test=update-latest]').text()).toBe('Noch nicht nachgesehen')
    await panel.get('[data-test=update-check]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ method: 'POST', path: '/api/system/update/check', body: undefined }])
    expect(plain(panel.get('[data-test=update-latest]').text())).toContain('0.8.1')
  })

  it("says why GitHub didn't answer", async () => {
    serve({ check_error: 'GitHub ist nicht erreichbar: timed out' })
    await open()
    expect(panel.get('[data-test=update-check-error]').text()).toBe(
      'Nachsehen hat nicht geklappt: GitHub ist nicht erreichbar: timed out',
    )
  })

  it('offers no update where none can be installed', async () => {
    serve({ problem: 'ReifeOS ist nicht als Version unter /opt/reifeos installiert' })
    await open()
    expect(panel.find('[data-test=update-install]').exists()).toBe(false)
    expect(panel.get('[data-test=update-problem]').text()).toBe(
      'Kein Update möglich: ReifeOS ist nicht als Version unter /opt/reifeos installiert.',
    )
  })

  it('installs the new version, waits through the restart and loads the page again', async () => {
    serve()
    await open()
    answers = [
      [
        200,
        { ...INFO, running: true, last: status('install', 'ReifeOS 0.8.1 wird installiert …') },
      ],
      'offline',
      'offline',
      [200, { ...INFO, current: '0.8.1', running: true, last: status('check', 'Prüfe …') }],
      [
        200,
        {
          ...INFO,
          current: '0.8.1',
          newer: false,
          last: status('done', 'ReifeOS 0.8.1 läuft (vorher 0.8.0).'),
        },
      ],
    ]
    expect(await install()).toContain('pausiert die Regelung ein bis zwei Minuten')
    expect(posts()).toEqual([
      { method: 'POST', path: '/api/system/update', body: { version: '0.8.1' } },
    ])
    expect(document.querySelector('[data-test=update]')).toBeNull()
    expect(panel.get('[data-test=update-running]').text()).toBe('ReifeOS 0.8.1 wird installiert …')
    expect(panel.get('[data-test=update-check]').attributes('disabled')).toBeDefined()

    for (let i = 0; i < 4; i++) await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(panel.get('[data-test=update-reloading]').text()).toBe(
      'ReifeOS 0.8.1 läuft. Die Seite lädt neu …',
    )
    expect(panel.find('[role=alert]').exists()).toBe(false)
    expect(reload).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1500)
    expect(reload).toHaveBeenCalledOnce()
  })

  it('shows the steps right after the start, also after a failed update', async () => {
    // Thorsten at the Test-Pi: after a test with a failure, the button stayed and no steps came
    const before = status('rolled_back', 'Update auf 0.8.1 fehlgeschlagen: Test.')
    serve({ last: before })
    await open()
    // until the update writes its own status, the service says: running, nothing yet
    answers = [
      [200, { ...INFO, running: true, last: null }],
      [200, { ...INFO, running: true, last: status('download', 'Lade ReifeOS 0.8.1 …') }],
    ]
    await install()
    expect(panel.find('[data-test=update-install]').exists()).toBe(false)
    expect(panel.get('[data-test=update-running]').text()).toBe('Update startet …')
    expect(plain(panel.text())).not.toContain('fehlgeschlagen')
    await vi.advanceTimersByTimeAsync(3000)
    expect(panel.get('[data-test=update-running]').text()).toBe('Lade ReifeOS 0.8.1 …')
    expect(panel.find('[data-test=update-install]').exists()).toBe(false)
  })

  it('stays on the page when the update was taken back', async () => {
    serve()
    await open()
    const message =
      'Update auf 0.8.1 fehlgeschlagen: Dienst startet nicht. ReifeOS 0.8.0 läuft mit der Datenbank von vorher.'
    answers = [
      [200, { ...INFO, running: true, last: status('switch', 'Schalte um …') }],
      'offline',
      [200, { ...INFO, last: status('rolled_back', message) }],
    ]
    await install()
    for (let i = 0; i < 2; i++) await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(plain(panel.text())).toContain(message)
    expect(panel.find('[data-test=update-reloading]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(reload).not.toHaveBeenCalled()
    // and stops asking
    const asked = calls.length
    await vi.advanceTimersByTimeAsync(10_000)
    expect(calls).toHaveLength(asked)
  })

  it('follows an update that was started elsewhere', async () => {
    serve({ running: true, last: status('download', 'Lade ReifeOS 0.8.1 …') })
    answers.push([
      200,
      { ...INFO, current: '0.8.1', newer: false, last: status('done', 'ReifeOS 0.8.1 läuft.') },
    ])
    await open()
    expect(panel.get('[data-test=update-running]').text()).toBe('Lade ReifeOS 0.8.1 …')
    expect(panel.find('[data-test=update-install]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(3000)
    await vi.advanceTimersByTimeAsync(1500)
    expect(reload).toHaveBeenCalledOnce()
  })

  it('shows the refusal in the question', async () => {
    ;({ calls } = fakeApi({
      'GET /api/system/update': [200, INFO],
      'POST /api/system/update': [409, { detail: 'Es läuft schon ein Update.' }],
    }))
    await open()
    await install()
    const dialog = document.querySelector('[data-test=update]')
    expect(plain(dialog?.textContent)).toContain('Es läuft schon ein Update.')
  })
})
