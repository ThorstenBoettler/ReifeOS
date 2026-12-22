// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, type Answer, type Call } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'

let calls: Call[]
let app: VueWrapper

const NO_HELPER: Answer = [
  503,
  { detail: 'Der Systemhelfer ist in diesem Dienst nicht eingerichtet.' },
]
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

function serve(helper: boolean) {
  ;({ calls } = fakeApi({
    'GET /api/auth': [200, { password_set: true, logged_in: true }],
    'GET /api/system': [
      200,
      { version: '0.4.6', hardware: 'simulator', started_at: 1_765_900_000 },
    ],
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
            settings: { target: '', keep: 7, nfs_options: '' },
            running: false,
            last: null,
          },
        ]
      : NO_HELPER,
    'PUT /api/auth/password': [204],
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
  it('says that the system helper is missing, and still changes the password', async () => {
    serve(false)
    await open()
    expect(app.get('[data-test=version]').text()).toBe('0.4.6')
    expect(plain(app.text())).toContain('Der Systemhelfer ist in diesem Dienst nicht eingerichtet.')
    expect(app.find('[data-test=hotspot-state]').exists()).toBe(false)

    await type('password-current', 'Schinken123')
    await type('password-new', 'kurz')
    expect(plain(app.text())).toContain('Mindestens 8 Zeichen')
    await type('password-new', 'Salami2026')
    await type('password-repeat', 'Salami2026')
    await app.get('[data-test=password-change]').trigger('click')
    await flushPromises()
    const put = calls.find((call) => call.path === '/api/auth/password')
    expect(put?.body).toEqual({ current_password: 'Schinken123', new_password: 'Salami2026' })
    expect(plain(app.text())).toContain('Passwort geändert.')
    expect((document.getElementById('password-new') as HTMLInputElement).value).toBe('')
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
})
