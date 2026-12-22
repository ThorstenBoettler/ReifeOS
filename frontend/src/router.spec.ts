// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, type RouteRecordRaw } from 'vue-router'

import { makeRouter, safeNext } from '@/router'
import { fakeApi, offline } from '@/testing/fakeApi'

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
    fakeApi({ 'GET /api/auth': [200, { password_set: true, logged_in: false }] })
    expect(await landing('/')).toBe('/login')
    setActivePinia(createPinia())
    expect(await landing('/settings?tab=2')).toBe('/login?next=/settings?tab=2')
  })

  it('lets a logged-in browser in and away from the login', async () => {
    fakeApi({ 'GET /api/auth': [200, { password_set: true, logged_in: true }] })
    expect(await landing('/')).toBe('/')
    setActivePinia(createPinia())
    expect(await landing('/login?next=/elsewhere')).toBe('/elsewhere')
    setActivePinia(createPinia())
    expect(await landing('/login?next=//evil.example')).toBe('/')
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
