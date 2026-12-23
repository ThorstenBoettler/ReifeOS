// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, loggedInAs, type Answer, type Call } from '@/testing/fakeApi'
import SetupView from '@/views/SetupView.vue'

const SETUP_HOTSPOT = {
  wifi: {
    device: 'wlan0',
    state: 'connected',
    connection: 'reifeos-setup',
    ssid: 'ReifeOS-Einrichtung',
    signal: null,
    addresses: ['10.42.0.1/24'],
    country: 'DE',
  },
  hotspot: {
    configured: false,
    active: true,
    ssid: null,
    address: '10.42.0.1',
    open: true,
    clients: 1,
  },
  ethernet: [],
  saved: [],
  last_change: null,
}

const SCAN: Answer = [
  200,
  [
    { ssid: 'Keller', signal: 40, channel: 1, security: 'WPA2', in_use: false },
    { ssid: 'Werkstatt', signal: 82, channel: 6, security: 'WPA2', in_use: false },
  ],
]

let router: Router
let calls: Call[]

async function open(scan: Answer = SCAN) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/system': [
      200,
      { version: '0.7.0', hardware: 'raspberry_pi', started_at: 0, hostname: 'reifeos-image' },
    ],
    'GET /api/system/network': [200, SETUP_HOTSPOT],
    'PUT /api/system/network/hotspot': (_request, body) => [
      200,
      { ssid: (body as { ssid: string }).ssid, active: false },
    ],
    'POST /api/system/network/scan': scan,
    'PUT /api/system/network/wifi': [202, { switching: true, address: null }],
  }))
  router = makeRouter(createMemoryHistory())
  await router.push('/setup')
  const view = mount(SetupView, { global: { plugins: [router, makeI18n('de')] } })
  await flushPromises()
  return view
}

function sent(path: string): unknown {
  return calls.find((call) => call.method === 'PUT' && call.path === path)?.body
}

describe('setup assistant', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('sets up the emergency hotspot, then the WLAN, then names the address', async () => {
    const view = await open()
    expect(view.get('[data-test=setup-step]').text()).toBe('Schritt 1 von 3')
    expect(view.get('h1').text()).toBe('Notfall-Hotspot')
    expect(view.get<HTMLInputElement>('#hotspot-ssid').element.value).toBe('ReifeOS')

    await view.get('#hotspot-password').setValue('kurz')
    await view.get('form').trigger('submit')
    expect(view.get('[role=alert]').text()).toBe('Das Passwort braucht mindestens 8 Zeichen.')
    expect(sent('/api/system/network/hotspot')).toBeUndefined()

    await view.get('#hotspot-ssid').setValue('Reifeschrank')
    await view.get('#hotspot-password').setValue('Notfall123')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(sent('/api/system/network/hotspot')).toEqual({
      ssid: 'Reifeschrank',
      password: 'Notfall123',
    })

    // the WLANs from just before the hotspot, the strongest first
    expect(view.get('[data-test=setup-step]').text()).toBe('Schritt 2 von 3')
    const names = view.findAll('.pick .name').map((name) => name.text())
    expect(names).toEqual(['Werkstatt', 'Keller'])
    expect(view.find('#wifi-password').exists()).toBe(false)
    await view.get('[data-test="pick-Werkstatt"]').trigger('click')
    expect(view.get('label[for=wifi-password]').text()).toBe('Passwort für „Werkstatt“')
    await view.get('#wifi-password').setValue('Werkstatt-WLAN')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(sent('/api/system/network/wifi')).toEqual({
      ssid: 'Werkstatt',
      password: 'Werkstatt-WLAN',
      country: 'DE',
      hidden: false,
    })

    expect(view.get('[data-test=setup-step]').text()).toBe('Schritt 3 von 3')
    expect(view.get('.done').text()).toContain('Der Pi verbindet sich jetzt mit „Werkstatt“')
    expect(view.get('[data-test=setup-address]').text()).toBe('http://reifeos-image.local:8080')
    expect(view.get('.done').text()).not.toContain('Notfall-Hotspot hast du übersprungen')
  })

  it('takes a WLAN by name when the Pi has no list', async () => {
    const view = await open([
      409,
      { detail: 'Während der Hotspot läuft, kann der Pi nicht suchen.' },
    ])
    await view.get('[data-test=skip-hotspot]').trigger('click')
    await flushPromises()
    expect(view.get('[data-test=no-list]').text()).toContain('selbst ein')
    expect(view.find('[role=alert]').exists()).toBe(false)

    await view.get('#wifi-password').setValue('geheim123')
    await view.get('form').trigger('submit')
    expect(view.get('[role=alert]').text()).toBe('Bitte den Namen des WLANs eingeben.')
    await view.get('#wifi-ssid').setValue(' Versteckt ')
    await view.get('#wifi-hidden').trigger('click')
    await view.get('#wifi-country').setValue('at')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(sent('/api/system/network/wifi')).toEqual({
      ssid: 'Versteckt',
      password: 'geheim123',
      country: 'at',
      hidden: true,
    })
    expect(view.get('.done').text()).toContain('Notfall-Hotspot hast du übersprungen')
  })

  it('can go on without WLAN, e.g. with a cable', async () => {
    const view = await open()
    await view.get('[data-test=skip-hotspot]').trigger('click')
    await flushPromises()
    await view.get('[data-test=skip-wifi]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/')
    expect(sent('/api/system/network/wifi')).toBeUndefined()
  })
})
