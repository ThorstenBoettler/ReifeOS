// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { PAGES } from '@/navigation'
import { makeRouter } from '@/router'
import { fakeApi } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'

let pinia: Pinia
let router: Router

async function open(path: string) {
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  const app = mount(App, { global: { plugins: [pinia, router, makeI18n('de')] } })
  await flushPromises()
  return app
}

describe('frame around the pages', () => {
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
    vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
    fakeSocket()
    fakeApi({
      'GET /api/auth': [200, { password_set: true, logged_in: true }],
      'GET /api/system': [200, { version: '0.2.0', hardware: 'simulator', started_at: 0 }],
      'POST /api/auth/logout': [204],
    })
  })

  it('has every page in the side bar, the current one marked', async () => {
    const app = await open('/settings/hardware')
    const side = app.get('nav.side')
    expect(side.findAll('a.link').map((link) => link.attributes('href'))).toEqual(
      PAGES.map((page) => page.path),
    )
    expect(side.get('[aria-current=page]').text()).toBe('Hardware')
    expect(app.get('.topbar h1').text()).toBe('Hardware')
    expect(document.title).toBe('Hardware · ReifeOS')
    expect(side.get('[data-test=hardware-name]').text()).toBe('Simulator')
    expect(side.get('[data-test=version-line]').text()).toBe('Version 0.2.0')
  })

  it('marks "Mehr" on the phone for a page without a tab of its own', async () => {
    const app = await open('/scales')
    const tabs = app.get('nav.tabs')
    expect(tabs.findAll('a').map((tab) => tab.text())).toEqual([
      'Übersicht',
      'Verlauf',
      'Programme',
      'Webcam',
      'Mehr',
    ])
    expect(tabs.get('[aria-current=page]').text()).toBe('Mehr')
    expect(app.get('.appbar h1').text()).toBe('Waagen')

    await router.push('/history')
    await flushPromises()
    expect(tabs.get('[aria-current=page]').text()).toBe('Verlauf')
  })

  it('shows the brand instead of a title on the overview', async () => {
    const app = await open('/')
    expect(app.get('.appbar h1').text()).toBe('ReifeOS')
    expect(app.get('.topbar h1').text()).toBe('Übersicht')
    expect(app.find('[data-test=placeholder]').exists()).toBe(false)
  })

  it('logs out', async () => {
    const app = await open('/webcam')
    await app.get('button.logout').trigger('click')
    // the login page loads on demand
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('login'))
    await flushPromises()
    expect(app.find('nav.side').exists()).toBe(false)
  })
})
