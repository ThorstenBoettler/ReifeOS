// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type RouteRecordRaw, type Router } from 'vue-router'

import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, loggedInAs, LOGGED_OUT, NO_PASSWORD, type Handler } from '@/testing/fakeApi'
import LoginView from '@/views/LoginView.vue'

const PAGES: RouteRecordRaw[] = ['/settings', '/elsewhere'].map((path) => ({
  path,
  component: { render: () => null },
}))

let pinia: Pinia
let router: Router

async function open(path = '/login') {
  router = makeRouter(createMemoryHistory(), PAGES)
  await router.push(path)
  const view = mount(LoginView, { global: { plugins: [pinia, router, makeI18n('de')] } })
  await flushPromises()
  return view
}

describe('login page', () => {
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
  })

  it('sets the password on the first start', async () => {
    let set = false
    const { calls } = fakeApi({
      'GET /api/auth': () => (set ? loggedInAs('admin') : NO_PASSWORD),
      'POST /api/auth/setup': () => {
        set = true
        return [204]
      },
    })
    const view = await open()
    expect(view.get('h1').text()).toBe('Passwort festlegen')
    await view.get('#password').setValue('Schinken123')
    await view.get('#repeat').setValue('Schinken12')
    await view.get('form').trigger('submit')
    expect(view.get('[role=alert]').text()).toBe('Die beiden Passwörter sind nicht gleich.')
    expect(calls.map((call) => call.path)).toEqual(['/api/auth'])

    await view.get('#repeat').setValue('Schinken123')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(calls[1]).toEqual({
      method: 'POST',
      path: '/api/auth/setup',
      body: { password: 'Schinken123' },
    })
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('goes on to the setup assistant on the hotspot of the first start', async () => {
    let set = false
    fakeApi({
      'GET /api/auth': () => (set ? loggedInAs('admin') : NO_PASSWORD),
      'POST /api/auth/setup': () => {
        set = true
        return [204]
      },
      'GET /api/system/network': [
        200,
        {
          wifi: null,
          hotspot: {
            configured: false,
            active: true,
            ssid: null,
            address: '10.42.0.1',
            open: true,
          },
          ethernet: [],
          saved: [],
          last_change: null,
        },
      ],
    })
    const view = await open()
    await view.get('#password').setValue('Schinken123')
    await view.get('#repeat').setValue('Schinken123')
    await view.get('form').trigger('submit')
    // the assistant's page loads on demand
    await vi.waitUntil(() => router.currentRoute.value.name === 'setup')
  })

  it('shows why the login failed and goes back where it came from', async () => {
    let wrong = true
    const login: Handler = () => (wrong ? [401, { detail: 'Das Passwort ist falsch.' }] : [204])
    fakeApi({
      'GET /api/auth': () => (wrong ? LOGGED_OUT : loggedInAs('admin')),
      'POST /api/auth/login': login,
    })
    const view = await open('/login?next=/settings')
    expect(view.get('h1').text()).toBe('Anmelden')
    expect(view.find('#repeat').exists()).toBe(false)
    // with one user the password is enough, as before there were users
    expect(view.find('#name').exists()).toBe(false)
    await view.get('form').trigger('submit')
    expect(view.get('[role=alert]').text()).toBe('Bitte das Passwort eingeben.')

    await view.get('#password').setValue('falsch')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(view.get('[role=alert]').text()).toBe('Das Passwort ist falsch.')

    wrong = false
    await view.get('#password').setValue('Schinken123')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/settings')
  })

  it('asks for the name as soon as there are several users', async () => {
    let several = false
    let inside = false
    const { calls } = fakeApi({
      'GET /api/auth': () =>
        inside
          ? loggedInAs('user', 'Anna')
          : [200, { password_set: true, name_needed: several, logged_in: false, user: null }],
      'POST /api/auth/login': (_request, body) => {
        inside = 'name' in (body as object)
        return inside ? [204] : [422, { detail: 'Bitte gib auch deinen Benutzernamen an.' }]
      },
    })
    const view = await open()
    expect(view.find('#name').exists()).toBe(false)
    several = true // an admin adds one while this page is open
    await view.get('#password').setValue('Schinken123')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(view.get('[role=alert]').text()).toBe('Bitte gib auch deinen Benutzernamen an.')

    await view.get('form').trigger('submit')
    expect(view.get('[role=alert]').text()).toBe('Bitte den Benutzernamen eingeben.')
    await view.get('#name').setValue(' Anna ')
    await view.get('form').trigger('submit')
    await flushPromises()
    expect(calls.at(-2)?.body).toEqual({ name: 'Anna', password: 'Schinken123' })
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('can show the password', async () => {
    fakeApi({ 'GET /api/auth': LOGGED_OUT })
    const view = await open()
    expect(view.get('#password').attributes('type')).toBe('password')
    await view.get('button.reveal').trigger('click')
    expect(view.get('#password').attributes('type')).toBe('text')
    expect(view.get('button.reveal').attributes('aria-label')).toBe('Passwort verbergen')
  })

  it('offers to try again when the Pi does not answer', async () => {
    let up = false
    fakeApi({
      'GET /api/auth': () => (up ? LOGGED_OUT : [503, {}]),
    })
    const view = await open()
    expect(view.find('form h1').exists()).toBe(false)
    expect(view.get('[role=alert]').text()).toBe('HTTP 503')
    up = true
    await view.get('button.primary').trigger('click')
    await flushPromises()
    expect(view.get('h1').text()).toBe('Anmelden')
  })
})
