// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { makeI18n, type Locale } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Answer, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

let sockets: typeof FakeSocket
let calls: Call[]
let app: VueWrapper
let router: Router

const TS = 1_766_430_000

function event(id: number, severity = 'info', seen = false) {
  return {
    id,
    ts: TS + id,
    kind: 'test',
    severity,
    message: `Meldung ${id}`,
    message_en: `Message ${id}`,
    data: {},
    acknowledged_at: seen ? TS + 1000 : null,
  }
}

/** An event that the service stored without a text. */
const silent = { message: '', message_en: '' }

let page: ReturnType<typeof event>[]

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  sockets = fakeSocket()
  page = [event(3, 'alarm'), event(2, 'warning'), event(1, 'info', true)]
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/events': (request): Answer => {
      const query = new URL(request.url).searchParams
      if (query.get('before')) return [200, [event(1, 'info', true)]]
      return [200, query.get('open') === 'true' ? page.filter((e) => !e.acknowledged_at) : page]
    },
    'POST /api/events/3/acknowledge': [204],
    'POST /api/events/acknowledge': [200, { acknowledged: 2 }],
    'GET /api/system/log': (request): Answer => {
      const unit = new URL(request.url).searchParams.get('unit')
      return [200, { unit, lines: [`21:30:00 ${unit}[612]: Regelung gestartet`], truncated: false }]
    },
  }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

async function open(path = '/events', locale: Locale = 'de') {
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n(locale)] },
  })
  await flushPromises()
  sockets.last.open()
  sockets.last.send('status', makeStatus())
  await flushPromises()
}

const messages = () => app.findAll('[data-test=event] .message').map((m) => m.text())

describe('the page "Ereignisse"', () => {
  it('lists the events, newest first, and marks them as seen', async () => {
    await open()
    expect(messages()).toEqual(['Meldung 3', 'Meldung 2', 'Meldung 1'])
    const rows = app.findAll('[data-test=event]')
    expect(rows[0]?.classes()).toContain('alarm')
    expect(rows[0]?.text()).toContain('Alarm')
    expect(rows[2]?.classes()).toContain('seen')
    expect(rows[2]?.find('[data-test=event-acknowledge]').exists()).toBe(false)

    await rows[0]?.get('[data-test=event-acknowledge]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({ method: 'POST', path: '/api/events/3/acknowledge' })
    expect(app.findAll('[data-test=event]')[0]?.classes()).toContain('seen')

    await app.get('[data-test=events-acknowledge-all]').trigger('click')
    await flushPromises()
    expect(calls.map((c) => `${c.method} ${c.path}`)).toContain('POST /api/events/acknowledge')
    expect(app.get('[data-test=events-export]').attributes('href')).toBe(
      '/api/events/export?lang=de',
    )
  })

  it('shows only the unseen ones and adds new ones as they come', async () => {
    await open()
    await app.get('[data-test=events-open]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ open: 'true', limit: '100' })
    expect(messages()).toEqual(['Meldung 3', 'Meldung 2'])

    sockets.last.send('event', { ...event(4, 'alarm'), message: 'Temperatur zu hoch' })
    sockets.last.send('event', { ...event(5), id: null }) // not stored: not listed
    await flushPromises()
    expect(messages()).toEqual(['Temperatur zu hoch', 'Meldung 3', 'Meldung 2'])
  })

  it('names events that were stored without a text', async () => {
    page = [
      { ...event(3), ...silent, kind: 'service_stopped' },
      { ...event(2), ...silent, kind: 'service_started', data: { version: '0.1.0' } },
      { ...event(1), ...silent, kind: 'power_failed' },
    ]
    await open()
    expect(messages()).toEqual(['ReifeOS beendet.', 'ReifeOS 0.1.0 gestartet.', 'Stromausfall'])
  })

  it('shows the events in English, also after a change of the language', async () => {
    page = [event(3, 'alarm'), { ...event(2), ...silent, kind: 'power_failed' }]
    await open('/events', 'en')
    expect(messages()).toEqual(['Message 3', 'Power failure'])
    expect(app.get('[data-test=events-export]').attributes('href')).toBe(
      '/api/events/export?lang=en',
    )
    sockets.last.send('event', event(4))
    await flushPromises()
    expect(messages()[0]).toBe('Message 4')

    await app.get('[data-test=language-de]').trigger('click')
    await flushPromises()
    expect(messages()).toEqual(['Meldung 4', 'Meldung 3', 'Stromausfall'])
  })

  it('loads older ones when there are more', async () => {
    page = Array.from({ length: 100 }, (_, n) => event(200 - n))
    await open()
    expect(app.findAll('[data-test=event]')).toHaveLength(100)
    await app.get('.older button').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ before: '101' })
    expect(messages().at(-1)).toBe('Meldung 1')
    expect(app.find('.older').exists()).toBe(false)
  })

  it('shows the log of the service and of the helper', async () => {
    const created = vi.fn(() => 'blob:log')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    await open('/events')
    await app.get('[data-test=tab-log]').trigger('mousedown', { button: 0 })
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ tab: 'log' })
    expect(calls.at(-1)).toMatchObject({
      path: '/api/system/log',
      query: { unit: 'reifeos', lines: '200', warnings: 'false' },
    })
    expect(app.get('[data-test=log-lines-text]').text()).toBe(
      '21:30:00 reifeos[612]: Regelung gestartet',
    )

    await app.get('[data-test=log-unit]').setValue('helper')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ unit: 'helper' })
    await app.get('[data-test=log-lines]').setValue('500')
    await app.get('[data-test=log-warnings]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ unit: 'helper', lines: '500', warnings: 'true' })

    await app.get('[data-test=log-download]').trigger('click')
    expect(created).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
  })

  it('opens the log from its address', async () => {
    await open('/events?tab=log')
    expect(app.find('[data-test=log-lines-text]').exists()).toBe(true)
    expect(app.find('[data-test=events]').exists()).toBe(false)
  })
})
