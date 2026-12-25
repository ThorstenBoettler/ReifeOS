// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { api, onForbidden, onSessionLost } from '@/api/client'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { watchSession } from '@/session'
import { useAuthStore } from '@/stores/auth'
import { NOT_LOGGED_IN } from '@/stores/live'
import { fakeApi, loggedInAs, LOGGED_OUT, type Answer } from '@/testing/fakeApi'
import { fakeSocket, type FakeSocket } from '@/testing/fakeSocket'

const NO_SESSION: Answer = [401, { detail: 'nicht angemeldet' }]

describe('end of the session', () => {
  let router: Router
  let sockets: typeof FakeSocket
  let loggedIn: boolean
  /** Answers the logout. */
  let loggedOut: () => void
  /** Answers a request that was on its way during the logout. */
  let late: (answer: Answer) => void

  beforeEach(() => {
    loggedIn = true
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
    sockets = fakeSocket()
    fakeApi({
      'GET /api/auth': () => (loggedIn ? loggedInAs('admin') : LOGGED_OUT),
      'GET /api/events': () => new Promise<Answer>((resolve) => (late = resolve)),
      'POST /api/auth/logout': () =>
        new Promise<Answer>((resolve) => {
          loggedOut = () => {
            loggedIn = false
            resolve([204])
          }
        }),
    })
  })

  afterEach(() => {
    onSessionLost(() => {})
    onForbidden(() => {})
  })

  async function open(path: string) {
    const pinia = createPinia()
    setActivePinia(pinia)
    router = makeRouter(createMemoryHistory())
    watchSession(router)
    await router.push(path)
    const app = mount(App, { global: { plugins: [pinia, router, makeI18n('de')] } })
    await flushPromises()
    return app
  }

  const atLogin = () =>
    vi.waitFor(() => expect(router.currentRoute.value.name).toBe('login'), { timeout: 5_000 })

  it('leads to the login and back to the page', async () => {
    const app = await open('/')
    void api.GET('/api/events')
    await flushPromises()
    loggedIn = false
    late(NO_SESSION)
    await atLogin()
    expect(router.currentRoute.value.query).toEqual({ next: '/' })
    app.unmount()
  })

  it('says at the login that a backup was restored', async () => {
    const app = await open('/')
    void api.GET('/api/events')
    await flushPromises()
    useAuthStore().restoring = true
    loggedIn = false
    late(NO_SESSION)
    await atLogin()
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ next: '/', restored: '1' })
    await vi.waitFor(() =>
      expect(app.get('[data-test=login-restored]').text()).toContain(
        'ReifeOS läuft jetzt mit dem Backup.',
      ),
    )
    app.unmount()
  })

  it('stays out of the way of a logout when a request ends after it', async () => {
    const app = await open('/')
    void api.GET('/api/events')
    await app.get('button.logout').trigger('click')
    await flushPromises()
    // refused as soon as the logout is through, while the login page still loads
    const stop = router.beforeEach(() => {
      stop()
      late(NO_SESSION)
      return flushPromises().then(() => true)
    })
    loggedOut()
    await atLogin()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/login')
    app.unmount()
  })

  it('stays out of the way when the live connection closes before the answer', async () => {
    const app = await open('/')
    const seen: string[] = []
    router.afterEach((to) => void seen.push(to.fullPath))
    await app.get('button.logout').trigger('click')
    await flushPromises()
    loggedIn = false
    sockets.last.drop(NOT_LOGGED_IN)
    await flushPromises()
    loggedOut()
    await atLogin()
    await flushPromises()
    expect(seen).toEqual(['/login'])
    app.unmount()
  })
})
