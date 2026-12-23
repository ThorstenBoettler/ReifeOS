// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, type RouteRecordRaw } from 'vue-router'

import { makeRouter, safeNext } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { LOGGED_OUT, loggedInAs, fakeApi, offline } from '@/testing/fakeApi'

const PAGES: RouteRecordRaw[] = ['/settings', '/elsewhere'].map((path) => ({
  path,
  component: { render: () => null },
}))

async function landing(path: string): Promise<string> {
  const router = makeRouter(createMemoryHistory(), PAGES)
  await router.push(path)
  return router.currentRoute.value.fullPath
}

describe('router', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('sends a browser without login to the login, and back afterwards', async () => {
    fakeApi({ 'GET /api/auth': LOGGED_OUT })
    expect(await landing('/')).toBe('/login')
    setActivePinia(createPinia())
    expect(await landing('/settings?tab=2')).toBe('/login?next=/settings?tab=2')
  })

  it('lets a logged-in browser in and away from the login', async () => {
    fakeApi({ 'GET /api/auth': loggedInAs('admin') })
    expect(await landing('/')).toBe('/')
    setActivePinia(createPinia())
    expect(await landing('/login?next=/elsewhere')).toBe('/elsewhere')
    setActivePinia(createPinia())
    expect(await landing('/login?next=//evil.example')).toBe('/')
  })

  it('brings an admin on the open hotspot back to the setup assistant', async () => {
    const network = (open: boolean) => [
      200,
      { wifi: null, hotspot: { configured: false, active: true, address: '10.42.0.1', open } },
    ]
    let open = true
    const { calls } = fakeApi({
      'GET /api/auth': loggedInAs('admin'),
      'GET /api/system/network': () => network(open) as [number, unknown],
    })
    // elsewhere it does not even ask
    expect(await landing('/settings')).toBe('/settings')
    expect(calls.map((call) => call.path)).toEqual(['/api/auth'])

    const page = (window as unknown as { happyDOM: { setURL(url: string): void } }).happyDOM
    page.setURL('http://10.42.0.1:8080/')
    try {
      setActivePinia(createPinia())
      expect(await landing('/settings')).toBe('/setup')
      setActivePinia(createPinia())
      open = false // the emergency hotspot: the assistant is done
      expect(await landing('/settings')).toBe('/settings')
      fakeApi({ 'GET /api/auth': loggedInAs('user') })
      setActivePinia(createPinia())
      expect(await landing('/')).toBe('/')
    } finally {
      page.setURL('http://reifeos.test/')
    }
  })

  it('keeps everyone on the pages of their role', async () => {
    const admin = ['/settings/hardware', '/settings/notifications', '/settings/system']
    for (const [role, open, shut] of [
      ['viewer', ['/programs', '/webcam', '/account'], ['/settings/control', ...admin]],
      ['user', ['/settings/control', '/account'], ['/settings/users', ...admin]],
      ['admin', ['/settings/users', '/settings/control', ...admin], []],
    ] as const) {
      fakeApi({ 'GET /api/auth': loggedInAs(role) })
      setActivePinia(createPinia())
      for (const path of open) expect(await landing(path)).toBe(path)
      for (const path of shut) expect(await landing(path)).toBe('/')
    }
  })

  it('asks again on the way to the login, whether it needs the name', async () => {
    let users = 1
    let inside = true
    fakeApi({
      'GET /api/auth': () =>
        inside
          ? loggedInAs('admin')
          : [200, { password_set: true, name_needed: users > 1, logged_in: false, user: null }],
    })
    const router = makeRouter(createMemoryHistory())
    await router.push('/')
    const auth = useAuthStore()
    expect(auth.nameNeeded).toBe(false)
    users = 2 // added since, then logged out
    inside = false
    auth.sessionLost()
    await router.push('/login')
    expect(router.currentRoute.value.name).toBe('login')
    expect(auth.nameNeeded).toBe(true)
  })

  it('shows the login when the service does not answer', async () => {
    offline()
    expect(await landing('/')).toBe('/login')
  })

  it('takes only paths on this Pi as the way back', () => {
    expect(safeNext('/settings')).toBe('/settings')
    expect(safeNext('//evil.example/x')).toBe('/')
    expect(safeNext('https://evil.example')).toBe('/')
    expect(safeNext(['/a', '/b'])).toBe('/')
    expect(safeNext(undefined)).toBe('/')
  })
})
