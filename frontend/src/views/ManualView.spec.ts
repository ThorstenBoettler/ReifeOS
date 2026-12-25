// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

import App from '@/App.vue'
import { manualLanguage } from '@/components/manual/chapters'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, loggedInAs } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'

let app: VueWrapper
let router: Router

async function open(path: string, locale: 'de' | 'en' = 'de') {
  const pinia = createPinia()
  setActivePinia(pinia)
  router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n(locale)] },
  })
  await flushPromises()
}

/** Clicks a link and waits until its page is there. */
async function follow(selector: string, path: string) {
  await app.get(selector).trigger('click', { button: 0 })
  await vi.waitFor(() => expect(router.currentRoute.value.path).toBe(path))
  await flushPromises()
}

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  fakeSocket()
  fakeApi({
    // the manual is for everyone, also for who may only look
    'GET /api/auth': loggedInAs('viewer', 'Paul'),
    'GET /api/system': [200, { version: '0.24.0', hardware: 'simulator', started_at: 0 }],
  })
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

describe('user manual', () => {
  it.each([
    ['the side bar', '/', '[data-test=manual-line]'],
    ['"Mehr"', '/more', '[data-test=more-manual]'],
  ])('is a click away in %s', async (_, path, link) => {
    await open(path)
    expect(app.get(link).text()).toBe('Benutzerhandbuch')
    await follow(link, '/manual')
    expect(app.get('.topbar h1').text()).toBe('Benutzerhandbuch')
    expect(app.findAll('[data-test=manual] h3').map((h) => h.text())).toContain('Für Admins')
  })

  it('goes from chapter to chapter without loading the app anew', async () => {
    await open('/manual')
    const text = '[data-test=manual] .text'
    await follow(`${text} a[href="/manual/nutzer/waagen"]`, '/manual/nutzer/waagen')
    expect(app.get('[data-test=manual] h2').text()).toBe('Waagen und Zielgewicht')
    expect(app.get('.chapters [aria-current=page]').text()).toBe('Waagen und Zielgewicht')

    await follow('[data-test=manual] a[rel=next]', '/manual/nutzer/webcam')
    await follow('[data-test=manual] a[rel=prev]', '/manual/nutzer/waagen')
    await follow('[data-test=manual-up]', '/manual')
    expect(app.find('[data-test=manual-up]').exists()).toBe(false)
  })

  it('leaves links to other sites and clicks for a new tab to the browser', async () => {
    await open('/manual/admin/installation')
    const push = vi.spyOn(router, 'push')
    // happy-dom would follow them
    const stop = (event: Event) => event.preventDefault()
    window.addEventListener('click', stop)
    await app.get('[data-test=manual] a[target=_blank]').trigger('click')
    await app.get('[data-test=manual] .text a[href^="/manual/"]').trigger('click', {
      ctrlKey: true,
    })
    window.removeEventListener('click', stop)
    expect(push).not.toHaveBeenCalled()
  })

  it('goes to its first page for a chapter that does not exist', async () => {
    await open('/manual/nutzer/kombucha')
    expect(router.currentRoute.value.path).toBe('/manual')
    expect(app.find('[data-test=manual]').exists()).toBe(true)
  })

  it('is in the language of the interface, and changes with it on the same page', async () => {
    await open('/manual/nutzer/waagen', 'en')
    const manual = () => app.get('[data-test=manual]')
    expect(app.get('.topbar h1').text()).toBe('User manual')
    expect(manual().get('h2').text()).toBe('Scales and target weight')
    expect(manual().get('[lang=en] .text').text()).toContain('target weight')
    expect(app.get('.chapters section[lang=en] h2').text()).toBe('For users')

    await app.get('[data-test=language-de]').trigger('click')
    expect(router.currentRoute.value.path).toBe('/manual/nutzer/waagen')
    expect(manual().get('h2').text()).toBe('Waagen und Zielgewicht')
    expect(manual().get('[lang=de] .text').text()).toContain('Zielgewicht')
    expect(app.get('.chapters section[lang=de] h2').text()).toBe('Für Nutzer')
  })

  it('is in English for an uploaded language', () => {
    expect(['de', 'en', 'fr', 'pt-BR'].map(manualLanguage)).toEqual(['de', 'en', 'en', 'en'])
  })
})
