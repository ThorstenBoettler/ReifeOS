// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Answer, type Call } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'
import { makeSettings } from '@/testing/settings'

let calls: Call[]
let app: VueWrapper

const NO_HELPER: Answer = [
  503,
  { detail: 'Der Systemhelfer ist in diesem Dienst nicht eingerichtet.' },
]
const SMB = {
  protocol: 'smb',
  share: '//nas.local/backup',
  options: 'soft',
  name: null,
  keep: 7,
  auto_days: null,
  auto_at: '03:00',
  user: 'reifeos',
}
/** Friday 1 January 2027, 03:00 in Berlin */
const NEXT = 1_798_768_800
const NETWORK = {
  wifi: {
    device: 'wlan0',
    state: 'connected',
    connection: 'reifeos-wlan',
    ssid: 'Keller-WLAN',
    signal: 64,
    addresses: ['192.168.178.57'],
    country: 'DE',
  },
  hotspot: { configured: true, active: false, ssid: 'ReifeOS', address: '10.42.0.1' },
  ethernet: [],
  saved: [
    {
      name: 'reifeos-wlan',
      ssid: 'Keller-WLAN',
      autoconnect: true,
      priority: 10,
      active: true,
      reifeos: true,
    },
  ],
  last_change: null,
}

const ENGLISH = makeSettings()
ENGLISH.values.system.language = 'en'

function serve(
  helper: boolean,
  check = { ok: true, message: '' },
  saved = {},
  language: Answer = [200, ENGLISH],
  demo = false,
) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/system': [
      200,
      { version: '0.4.6', hardware: 'simulator', demo, started_at: 1_765_900_000 },
    ],
    'GET /api/settings': [200, makeSettings()],
    'PATCH /api/settings': language,
    'GET /api/system/network': helper ? [200, NETWORK] : NO_HELPER,
    'POST /api/system/network/scan': [
      200,
      [
        { ssid: 'Keller-WLAN', signal: 64, channel: 6, security: 'WPA2', in_use: true },
        { ssid: 'Werkstatt', signal: 82, channel: 1, security: 'WPA2', in_use: false },
      ],
    ],
    'PUT /api/system/network/wifi': [202, { switching: true, address: null }],
    'GET /api/system/time': helper
      ? [200, { time: 1_765_900_000, timezone: 'Europe/Berlin', ntp: true, synchronized: true }]
      : NO_HELPER,
    'GET /api/system/time/zones': [200, ['Europe/Berlin', 'Europe/Vienna']],
    'GET /api/system/backup': helper
      ? [
          200,
          {
            settings: {
              protocol: 'nfs',
              share: 'nas.local:/volume1/backup',
              options: 'soft,timeo=50',
              name: null,
              keep: 7,
              auto_days: null,
              auto_at: '03:00',
              user: null,
              password: '',
            },
            file_name: 'ReifeOS-schrank',
            running: false,
            last: null,
            next_auto_at: null,
          },
        ]
      : NO_HELPER,
    'PUT /api/system/backup': [
      200,
      {
        settings: { ...SMB, password: '***', ...saved },
        file_name: 'ReifeOS-schrank',
        running: false,
        last: null,
        next_auto_at: 'auto_days' in saved ? NEXT : null,
      },
    ],
    'POST /api/system/backup/check': [200, check],
    'GET /api/system/update': [
      200,
      {
        current: '0.4.6',
        problem: helper ? '' : 'Kein Systemhelfer',
        auto_check: true,
        latest: null,
        newer: false,
        checked_at: null,
        check_error: '',
        running: false,
        last: null,
      },
    ],
  }))
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  fakeSocket()
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/settings/system')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ')

async function type(id: string, value: string) {
  const input = document.getElementById(id) as HTMLInputElement
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

describe('the page "System"', () => {
  it('has no backup in the demo mode', async () => {
    serve(true)
    await open()
    expect(app.find('[data-test=no-backup]').exists()).toBe(false)
    app.unmount()

    serve(true, undefined, undefined, undefined, true)
    await open()
    expect(app.get('[data-test=no-backup]').text()).toContain('macht ReifeOS keine Backups')
    expect(app.text()).not.toContain('Backup einspielen')
    expect(app.get('[data-test=hardware]').text()).toBe('Demo-Modus')
    expect(calls.some((call) => /backup|restore/.test(call.path))).toBe(false)
  })

  it('says that the system helper is missing', async () => {
    serve(false)
    await open()
    expect(app.get('[data-test=version]').text()).toBe('0.4.6')
    expect(plain(app.text())).toContain('Der Systemhelfer ist in diesem Dienst nicht eingerichtet.')
    expect(app.find('[data-test=hotspot-state]').exists()).toBe(false)
    expect(app.get('[data-test=update-problem]').text()).toBe(
      'Kein Update möglich: Kein Systemhelfer.',
    )
  })

  it('opens the description of the API in a window of its own', async () => {
    serve(false)
    await open()
    const link = app.get('[data-test=system-api-docs]')
    expect(link.attributes()).toMatchObject({
      href: '/api/docs',
      target: '_blank',
      rel: 'opener',
    })
  })

  it('sets the system language at once', async () => {
    serve(true)
    await open()
    const choice = (value: string) =>
      app.get(`[data-test=system-language] [data-test=choice-${value}]`)
    expect(choice('de').attributes('data-state')).toBe('checked')
    await choice('en').trigger('click')
    await flushPromises()
    const patch = calls.find((call) => call.method === 'PATCH')
    expect(patch?.body).toEqual({ system: { language: 'en' }, program_phase: false })
    expect(choice('en').attributes('data-state')).toBe('checked')
    expect(app.text()).toContain('Benachrichtigungen und Protokoll sind ab jetzt englisch.')
  })

  it('keeps the system language when it cannot be saved', async () => {
    serve(true, undefined, {}, [403, { detail: 'Das darf nur ein Admin.' }])
    await open()
    await app.get('[data-test=system-language] [data-test=choice-en]').trigger('click')
    await flushPromises()
    expect(app.text()).toContain('Das darf nur ein Admin.')
    const german = app.get('[data-test=system-language] [data-test=choice-de]')
    expect(german.attributes('data-state')).toBe('checked')
  })

  it('finds a WLAN and connects to it', async () => {
    serve(true)
    await open()
    expect(app.get('[data-test=wifi-ssid]').text()).toContain('Keller-WLAN')
    expect(app.find('[data-test=hotspot-state]').exists()).toBe(true)

    await app.get('[data-test=wifi-scan]').trigger('click')
    await flushPromises()
    await app.get('[data-test="pick-Werkstatt"]').trigger('click')
    await flushPromises()
    await type('wifi-password', 'geheim123')
    ;(document.querySelector('[data-test=wifi-dialog-confirm]') as HTMLElement).click()
    await flushPromises()
    const put = calls.find((call) => call.path === '/api/system/network/wifi')
    expect(put?.body).toEqual({
      ssid: 'Werkstatt',
      password: 'geheim123',
      country: 'DE',
      hidden: false,
    })
    expect(plain(app.text())).toContain('Werkstatt')
  })

  it('sets up an SMB share and never needs its password again', async () => {
    serve(true)
    await open()
    expect(app.find('#backup-user').exists()).toBe(false)
    await app.get('[data-test=choice-smb]').trigger('click')
    // what belongs to the NFS share does not fit
    expect((app.get('#backup-share').element as HTMLInputElement).value).toBe('')
    expect((app.get('#backup-options').element as HTMLInputElement).value).toBe('soft')
    await type('backup-share', '//nas.local/backup')
    await type('backup-user', 'reifeos')
    await type('backup-password', 'geheim')
    await app.get('[data-test=backup-save]').trigger('submit')
    await flushPromises()
    const puts = () => calls.filter((c) => c.method === 'PUT' && c.path === '/api/system/backup')
    expect(puts().at(-1)?.body).toEqual({ ...SMB, password: 'geheim' })

    expect(app.text()).toContain('Verbindung geprüft, die Freigabe funktioniert.')
    expect((app.get('#backup-password').element as HTMLInputElement).value).toBe('')
    expect(app.get('#backup-password-hint').text()).toContain('Gespeichert')
    await type('backup-name', 'Keller')
    await app.get('[data-test=backup-save]').trigger('submit')
    await flushPromises()
    expect(puts().at(-1)?.body).toEqual({ ...SMB, name: 'Keller', password: '***' })
  })

  it('saves a share that does not work and says why', async () => {
    serve(true, { ok: false, message: 'Das NAS lehnt die Anmeldung ab.' })
    await open()
    await type('backup-name', 'Keller')
    await app.get('[data-test=backup-save]').trigger('submit')
    await flushPromises()
    expect(app.text()).toContain('Backup-Einstellungen gespeichert.')
    expect(app.text()).toContain(
      'Die Verbindung klappt noch nicht: Das NAS lehnt die Anmeldung ab.',
    )
    // the next try clears the old result
    expect(app.get('[data-test=backup-start]').attributes('disabled')).toBeUndefined()
  })

  it('backs up automatically every few days', async () => {
    serve(true, undefined, { auto_days: 1, auto_at: '22:30' })
    await open()
    expect(app.find('#backup-days').exists()).toBe(false)
    expect(app.find('#backup-keep').exists()).toBe(false)
    await app.get('[data-test=backup-auto]').trigger('click')
    // offers once a week at night
    const days = app.get('#backup-days')
    expect((days.element as HTMLInputElement).value).toBe('7')
    expect((app.get('#backup-at').element as HTMLInputElement).value).toBe('03:00')
    await days.setValue('1')
    await days.trigger('blur')
    await type('backup-at', '22:30')
    const keep = app.get('#backup-keep')
    expect((keep.element as HTMLInputElement).value).toBe('7')
    await keep.setValue('4')
    await keep.trigger('blur')
    expect(app.text()).toContain('Von Hand erstellte zählen nicht mit und bleiben immer liegen.')
    expect(app.find('[data-test=backup-next]').exists()).toBe(false)
    await app.get('[data-test=backup-save]').trigger('submit')
    await flushPromises()
    const put = calls.find((c) => c.method === 'PUT' && c.path === '/api/system/backup')
    expect(put?.body).toMatchObject({ keep: 4, auto_days: 1, auto_at: '22:30' })
    expect(app.get('[data-test=backup-auto]').attributes('aria-checked')).toBe('true')
    expect(app.get('[data-test=backup-next]').text()).toMatch(
      /^Nächstes automatisches Backup: Fr\., 1\. Jan\., \d\d:00\.$/,
    )
  })

  it('goes back to the stored NFS share', async () => {
    serve(true)
    await open()
    await app.get('[data-test=choice-smb]').trigger('click')
    await app.get('[data-test=choice-nfs]').trigger('click')
    expect((app.get('#backup-share').element as HTMLInputElement).value).toBe(
      'nas.local:/volume1/backup',
    )
    expect((app.get('#backup-options').element as HTMLInputElement).value).toBe('soft,timeo=50')
    expect(app.get('[data-test=backup-save]').attributes('disabled')).toBeDefined()
  })
})
