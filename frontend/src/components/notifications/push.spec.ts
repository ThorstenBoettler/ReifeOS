// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { makeI18n } from '@/i18n'
import { fakeApi, type Call } from '@/testing/fakeApi'

import ChannelList from './ChannelList.vue'
import type { NotificationsOut } from './channels'
import { deviceName, idOf, pushSupport, type PushDevice } from './push'

const AGENT = {
  iphone:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1',
  mac: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15',
  android:
    'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36',
  windows:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0',
  linux: 'Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0',
}

const KEY = 'BPn-_w' // base64url of four bytes, with both of its special characters
const KEY_BYTES = new Uint8Array([0x04, 0xf9, 0xfe, 0xff])
const ENDPOINT = 'https://web.push.apple.com/abc'

/** A browser with push, as far as the page uses it. */
class FakePush {
  own: ReturnType<FakePush['make']> | null = null
  asked: PushSubscriptionOptionsInit[] = []
  unsubscribed: string[] = []
  error: Error | null = null

  make(endpoint: string, key: Uint8Array) {
    return {
      endpoint,
      options: { applicationServerKey: key.buffer },
      getKey: (name: string) => new Uint8Array(name === 'auth' ? [255, 254] : [1, 2, 3]).buffer,
      unsubscribe: () => {
        this.unsubscribed.push(endpoint)
        this.own = null
        return Promise.resolve(true)
      },
    }
  }

  getSubscription = () => Promise.resolve(this.own)
  subscribe = (options: PushSubscriptionOptionsInit) => {
    this.asked.push(options)
    if (this.error) return Promise.reject(this.error)
    this.own = this.make(ENDPOINT, KEY_BYTES)
    return Promise.resolve(this.own)
  }
}

let push: FakePush
let permission: NotificationPermission
let answer: NotificationPermission
let calls: Call[]
let list: VueWrapper | undefined
let devices: PushDevice[]

function browser(agent: string, options: { touch?: number; app?: boolean; able?: boolean } = {}) {
  const { touch = 0, app = false, able = true } = options
  const registration = { pushManager: push }
  vi.stubGlobal('navigator', {
    userAgent: agent,
    maxTouchPoints: touch,
    standalone: app,
    serviceWorker: {
      register: () => Promise.resolve(registration),
      getRegistration: () => Promise.resolve(registration),
      ready: Promise.resolve(registration),
    },
  })
  vi.stubGlobal('isSecureContext', true)
  vi.stubGlobal('matchMedia', () => ({ matches: false }))
  vi.stubGlobal('Notification', {
    get permission() {
      return permission
    },
    requestPermission: () => Promise.resolve((permission = answer)),
  })
  if (able) vi.stubGlobal('PushManager', class {})
  else Reflect.deleteProperty(window, 'PushManager')
}

beforeEach(() => {
  push = new FakePush()
  permission = 'default'
  answer = 'granted'
  devices = []
  ;({ calls } = fakeApi({
    'POST /api/notifications/webpush/key': [200, { public_key: KEY }],
    'POST /api/notifications/webpush/devices': (_request, body) => {
      const { name } = body as { name: string }
      return [201, { id: 'x', name, service: 'Apple', added: 0 }]
    },
    'POST /api/notifications/webpush/test': [204],
    'DELETE /api/notifications/webpush': [204],
  }))
})

afterEach(() => {
  list?.unmount()
  list = undefined
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('what this browser can do', () => {
  it('needs HTTPS, on iPhone and iPad the app', () => {
    browser(AGENT.mac)
    expect(pushSupport()).toBe('ready')
    permission = 'denied'
    expect(pushSupport()).toBe('denied')
    vi.stubGlobal('isSecureContext', false)
    expect(pushSupport()).toBe('insecure')

    browser(AGENT.iphone, { able: false })
    expect(pushSupport()).toBe('install')
    browser(AGENT.mac, { able: false, touch: 5 }) // an iPad says it is a Mac
    expect(pushSupport()).toBe('install')
    browser(AGENT.iphone, { able: false, app: true }) // before iOS 16.4
    expect(pushSupport()).toBe('unsupported')
    browser(AGENT.mac, { able: false })
    expect(pushSupport()).toBe('unsupported')
  })

  it('names the device', () => {
    const name = (...device: Parameters<typeof browser>) => {
      browser(...device)
      return deviceName()
    }
    expect(name(AGENT.iphone, { app: true })).toBe('iPhone (App)')
    expect(name(AGENT.mac)).toBe('Mac (Safari)')
    expect(name(AGENT.mac, { touch: 5 })).toBe('iPad (Safari)')
    expect(name(AGENT.android)).toBe('Android (Chrome)')
    expect(name(AGENT.windows)).toBe('Windows (Edge)')
    expect(name(AGENT.linux)).toBe('Linux (Firefox)')
    expect(name('curl/8')).toBe('Browser')
  })

  it('names the subscription as the service does', async () => {
    // sha256 of the address, as in tests/test_notify_webpush.py
    expect(await idOf(ENDPOINT)).toBe('3333140aac13e319')
  })
})

async function open() {
  const state = () =>
    ({
      channels: { webpush: devices.length ? { devices } : null },
      names: {},
      events: {},
      mqtt_connected: null,
    }) as unknown as NotificationsOut
  list = mount(ChannelList, {
    attachTo: document.body,
    props: { state: state(), unused: [] },
    global: { plugins: [makeI18n('de')] },
  })
  await list.get('[data-test=edit-webpush]').trigger('click')
  await looked()
  return { reload: () => list!.setProps({ state: state() }) }
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ')
const dialog = () => document.querySelector('[data-test=push-dialog]') as HTMLElement
const confirm = () => dialog().querySelector('[data-test=push-dialog-confirm]') as HTMLElement
const row = () => plain(list!.get('[data-test=channel-webpush]').text())

/** The browser hashes in a thread of its own, so this takes longer than the promises. */
const looked = () =>
  vi.waitFor(() => {
    const known = '[data-test=push-dialog-confirm], [data-test=push-reason], .own'
    expect(dialog().querySelector(known)).not.toBeNull()
  })

async function click(element: Element | null) {
  ;(element as HTMLElement).click()
  await flushPromises()
}

describe('browser push in the list of channels', () => {
  it('switches this device on', async () => {
    browser(AGENT.iphone, { app: true })
    await open()
    const input = dialog().querySelector('#push-name') as HTMLInputElement
    expect(input.value).toBe('iPhone (App)')
    input.value = ' Mein iPhone '
    input.dispatchEvent(new Event('input'))
    await click(confirm())
    expect(push.asked).toEqual([{ userVisibleOnly: true, applicationServerKey: KEY }])
    expect(calls.at(-1)).toMatchObject({
      method: 'POST',
      path: '/api/notifications/webpush/devices',
      body: {
        name: 'Mein iPhone',
        origin: window.location.origin,
        endpoint: ENDPOINT,
        p256dh: 'AQID',
        auth: '__4',
      },
    })
    expect(dialog()).toBeNull()
    expect(row()).toContain('Browser-Push ist auf „Mein iPhone“ eingeschaltet.')
    expect(list!.emitted('changed')).toHaveLength(1)
  })

  it('takes a subscription the browser has, but not one for another key', async () => {
    browser(AGENT.mac)
    push.own = push.make(ENDPOINT, KEY_BYTES)
    await open()
    await click(confirm())
    expect(push.asked).toEqual([])
    expect(list!.emitted('changed')).toHaveLength(1)

    push.own = push.make('https://web.push.apple.com/old', new Uint8Array([1]))
    await click(list!.get('[data-test=edit-webpush]').element)
    await looked()
    await click(confirm())
    expect(push.unsubscribed).toEqual(['https://web.push.apple.com/old'])
    expect(push.asked).toHaveLength(1)
  })

  it('says why it did not work', async () => {
    browser(AGENT.mac)
    answer = 'default' // the question was closed
    await open()
    await click(confirm())
    expect(plain(dialog().textContent)).toContain('Ohne deine Erlaubnis im Browser')
    expect(calls).toEqual([])

    answer = 'granted'
    push.error = new Error('push service error')
    await click(confirm())
    expect(plain(dialog().textContent)).toContain('keine Adresse bekommen: push service error')

    answer = 'denied'
    await click(confirm())
    expect(plain(dialog().textContent)).toContain('auf diesem Gerät gesperrt')
    expect(confirm()).toBeNull()
  })

  it.each([
    ['http', 'nur über HTTPS'],
    ['iPhone', '„Zum Home-Bildschirm“'],
  ])('explains what is missing: %s', async (what, text) => {
    browser(what === 'http' ? AGENT.mac : AGENT.iphone, { able: false })
    if (what === 'http') vi.stubGlobal('isSecureContext', false)
    await open()
    expect(plain(dialog().querySelector('[data-test=push-reason]')?.textContent)).toContain(text)
    expect(confirm()).toBeNull()
    expect(plain(dialog().textContent)).toContain('Schließen')
  })

  it('lists the devices and switches them off', async () => {
    browser(AGENT.mac)
    permission = 'granted'
    push.own = push.make(ENDPOINT, KEY_BYTES)
    const own = { id: await idOf(ENDPOINT), name: 'Mac (Safari)', service: 'Apple', added: 1.8e9 }
    const other = { id: '0123456789abcdef', name: 'Android (Chrome)', service: 'Google', added: 1 }
    devices = [own, other]
    fakeApi({
      [`DELETE /api/notifications/webpush/devices/${own.id}`]: [204],
      [`DELETE /api/notifications/webpush/devices/${other.id}`]: [204],
    })
    const { reload } = await open()
    expect(row()).toContain('Mac (Safari), Android (Chrome)')
    const entry = (id: string) => document.querySelector(`[data-test=push-device-${id}]`)
    expect(plain(entry(own.id)?.textContent)).toContain('dieses Gerät')
    expect(plain(entry(own.id)?.textContent)).toContain('über Apple, seit 15. Jan.')
    expect(plain(entry(other.id)?.textContent)).not.toContain('dieses Gerät')
    expect(confirm()).toBeNull() // it is on already

    await click(entry(other.id)!.querySelector('button'))
    await vi.waitFor(() => expect(list!.emitted('changed')).toHaveLength(1))
    expect(push.unsubscribed).toEqual([])
    await click(entry(own.id)!.querySelector('button'))
    await vi.waitFor(() => expect(push.unsubscribed).toEqual([ENDPOINT]))
    devices = []
    await reload()
    await vi.waitFor(() => expect(confirm()).not.toBeNull())
    expect(plain(confirm().textContent)).toContain('Hier einschalten')
  })

  it('looks again after a test: a browser may have left the list', async () => {
    browser(AGENT.mac)
    devices = [{ id: 'a', name: 'Alt', service: 'Apple', added: 1 }]
    await open()
    await click(list!.get('[data-test=test-webpush]').element)
    expect(row()).toContain('Testnachricht über Browser-Push verschickt.')
    expect(list!.emitted('changed')).toHaveLength(1)
  })

  it('removes them all and gives back the address of this one', async () => {
    browser(AGENT.mac)
    push.own = push.make(ENDPOINT, KEY_BYTES)
    devices = [{ id: 'a', name: 'Alt', service: 'Apple', added: 1 }]
    await open()
    await click(list!.get('[data-test=remove-webpush]').element)
    const question = document.querySelector('[data-test=remove-channel]')
    expect(plain(question?.textContent)).toContain('kein Gerät mehr Nachrichten')
    await click(question!.querySelector('[data-test=remove-channel-confirm]'))
    expect(push.unsubscribed).toEqual([ENDPOINT])
  })
})
