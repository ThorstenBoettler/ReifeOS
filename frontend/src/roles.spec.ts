// SPDX-License-Identifier: GPL-3.0-only
/**
 * What the pages offer to each role (0.6.0). The service refuses the rest anyway; here
 * nobody gets a button that would only be refused.
 */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import type { Role } from '@/stores/auth'
import { fakeApi, loggedInAs, type Call } from '@/testing/fakeApi'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

const PHASE = { duration_hours: 24, temperature: 14, humidity: 80, mode: 4, comment: 'Reifen' }
const PROGRAM = { id: 1, name: 'Coppa', description: 'Nacken', hours: 24, phases: [PHASE] }
const TIMELAPSE = {
  id: 3,
  name: 'Coppa',
  run_id: null,
  started_at: 1_766_000_000,
  ended_at: 1_766_300_000,
  pictures: 4,
  bytes: 1_000_000,
  first_number: 1,
  last_number: 4,
  last_at: 1_766_300_000,
}

let app: VueWrapper
let router: Router
let sockets: typeof FakeSocket
let calls: Call[]

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  URL.createObjectURL = vi.fn(() => 'blob:picture')
  URL.revokeObjectURL = vi.fn()
  sockets = fakeSocket()
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open(role: Role, path: string) {
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs(role, 'Anna'),
    'GET /api/system': [
      200,
      { version: '0.6.0', hardware: 'simulator', demo: true, started_at: 0 },
    ],
    'GET /api/programs': [200, [structuredClone(PROGRAM)]],
    'GET /api/calibrations': [
      200,
      {
        humidity_offsets: [],
        probes: [],
        scales: [{ number: 1, present: true, reference_unit: 200, offset: 5 }],
      },
    ],
    'GET /api/events': [
      200,
      [
        {
          id: 1,
          ts: 1_766_400_000,
          kind: 'x',
          severity: 'alarm',
          message: 'Alarm',
          message_en: 'Alarm',
          data: {},
          acknowledged_at: null,
        },
      ],
    ],
    'GET /api/camera': [200, new Blob(['x'], { type: 'image/jpeg' })],
    'GET /api/timelapses': [
      200,
      {
        camera: true,
        settings: { interval_min: 60, with_program: false },
        recording: null,
        next_at: null,
        problem: null,
        free_bytes: 1e9,
        timelapses: [TIMELAPSE],
      },
    ],
  }))
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
  if (sockets.all.length) {
    sockets.last.open()
    sockets.last.send('status', makeStatus())
    await flushPromises()
  }
}

/** Every page with what changes something there, and who gets it. */
const CONTROLS: [path: string, selector: string, needed: Role][] = [
  ['/', '[data-test=stop-control]', 'user'],
  ['/', '[data-test=change-setpoints]', 'user'],
  ['/', '[data-test=demo-banner]', 'viewer'],
  ['/', '[data-test=demo-banner] a', 'admin'],
  ['/programs?id=1', '[data-test=new-program]', 'user'],
  ['/programs?id=1', '[data-test=import-program]', 'user'],
  ['/programs?id=1', '[data-test=start-program]', 'user'],
  ['/programs?id=1', '[data-test=copy-program]', 'user'],
  ['/programs?id=1', '[data-test=remove-program]', 'user'],
  ['/programs?id=1', '[data-test=add-phase]', 'user'],
  ['/programs?id=1', '[data-test=export-program]', 'viewer'],
  ['/scales', '[data-test=goal-set-1]', 'user'],
  ['/scales', '[data-test=tare-1]', 'user'],
  ['/scales', '[data-test=calibrate-1]', 'admin'],
  ['/scales', '[data-test=enter-1]', 'admin'],
  ['/events', '[data-test=event-acknowledge]', 'user'],
  ['/events', '[data-test=events-acknowledge-all]', 'user'],
  ['/events', '[data-test=tab-log]', 'admin'],
  ['/webcam', '[data-test=webcam-take]', 'viewer'],
  ['/webcam', '[data-test=light-toggle]', 'user'],
  ['/webcam?tab=timelapse', '[data-test=recording-start]', 'user'],
  ['/webcam?tab=timelapse', '[data-test=timelapse-interval]', 'user'],
  ['/webcam?tab=timelapse', '[data-test=timelapse-delete]', 'user'],
  ['/webcam?tab=timelapse', '[data-test=timelapse-watch]', 'viewer'],
]
const ORDER: Role[] = ['viewer', 'user', 'admin']

describe.each(ORDER)('as %s', (role) => {
  it.each([...new Set(CONTROLS.map(([path]) => path))])(
    '%s offers what one may do',
    async (path) => {
      await open(role, path)
      const offered = Object.fromEntries(
        CONTROLS.filter((control) => control[0] === path).map(([, selector]) => [
          selector,
          document.querySelector(selector) !== null,
        ]),
      )
      const expected = Object.fromEntries(
        CONTROLS.filter((control) => control[0] === path).map(([, selector, needed]) => [
          selector,
          ORDER.indexOf(role) >= ORDER.indexOf(needed),
        ]),
      )
      expect(offered).toEqual(expected)
    },
  )
})

describe('the frame', () => {
  const links = () => app.findAll('nav.side a.link').map((link) => link.attributes('href'))

  it('lists the pages of the role', async () => {
    await open('viewer', '/scales')
    expect(links()).toEqual(['/', '/history', '/programs', '/scales', '/webcam', '/events'])
    expect(app.find('#nav-settings').exists()).toBe(false)
    expect(app.get('nav.side [data-test=account-line]').text()).toMatch(/Anna\s*Viewer/)
    app.unmount()
    await open('user', '/more')
    expect(links().slice(6)).toEqual(['/settings/control'])
    expect(app.findAll('.more a.entry').map((a) => a.attributes('href'))).toEqual([
      '/scales',
      '/events',
      '/settings/control',
    ])
    expect(app.get('[data-test=more-account]').attributes('href')).toBe('/account')
  })

  it('follows a new role at once and leaves a page it no longer allows', async () => {
    await open('user', '/settings/control')
    sockets.last.send('account', { id: 1, name: 'Anna', role: 'viewer' })
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
    expect(links()).not.toContain('/settings/control')
    sockets.last.open() // the overview has a connection of its own
    sockets.last.send('status', makeStatus())
    await flushPromises()
    expect(document.querySelector('[data-test=stop-control]')).toBeNull()
    sockets.last.send('account', { id: 1, name: 'Anna', role: 'admin' })
    await flushPromises()
    expect(links()).toContain('/settings/users')
    expect(document.querySelector('[data-test=stop-control]')).not.toBeNull()
  })
})

describe('a program for a viewer', () => {
  it('can be read, not changed', async () => {
    await open('viewer', '/programs?id=new') // from someone's link
    expect(document.querySelector<HTMLInputElement>('[data-test=program-name]')?.value).toBe(
      'Coppa',
    )
    expect(app.get('[data-test=program-name]').attributes('readonly')).toBeDefined()
    const phase = app.get('[data-test=phase-1]')
    expect(phase.text()).toContain('14,0')
    expect(phase.find('button').exists()).toBe(false)
    await phase.get('.name').trigger('click')
    expect(app.find('[data-test=phase-temperature]').exists()).toBe(false)
    expect(calls.every((call) => call.method === 'GET')).toBe(true)
  })
})
