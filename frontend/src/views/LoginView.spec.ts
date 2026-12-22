// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, type RouteRecordRaw, type Router } from 'vue-router'

import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, type Handler } from '@/testing/fakeApi'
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
    const { calls } = fakeApi({
      'GET /api/auth': [200, { password_set: false, logged_in: false }],
      'POST /api/auth/setup': [204],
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
    expect(calls.at(-1)).toEqual({
      method: 'POST',
      path: '/api/auth/setup',
      body: { password: 'Schinken123' },
    })
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('shows why the login failed and goes back where it came from', async () => {
    let wrong = true
    const login: Handler = () => (wrong ? [401, { detail: 'Das Passwort ist falsch.' }] : [204])
    fakeApi({
      'GET /api/auth': [200, { password_set: true, logged_in: false }],
      'POST /api/auth/login': login,
    })
    const view = await open('/login?next=/settings')
    expect(view.get('h1').text()).toBe('Anmelden')
    expect(view.find('#repeat').exists()).toBe(false)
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

  it('can show the password', async () => {
    fakeApi({ 'GET /api/auth': [200, { password_set: true, logged_in: false }] })
    const view = await open()
    expect(view.get('#password').attributes('type')).toBe('password')
    await view.get('button.reveal').trigger('click')
    expect(view.get('#password').attributes('type')).toBe('text')
    expect(view.get('button.reveal').attributes('aria-label')).toBe('Passwort verbergen')
  })

  it('offers to try again when the Pi does not answer', async () => {
    let up = false
    fakeApi({
      'GET /api/auth': () => (up ? [200, { password_set: true, logged_in: false }] : [503, {}]),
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
