// SPDX-License-Identifier: GPL-3.0-only
/** The pages "Benutzer" and "Mein Konto" (0.6.0). */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import type { components } from '@/api/schema'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { fakeApi, loggedInAs, type Answer, type Call } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'

type User = components['schemas']['UserOut']

const ADMIN: User = {
  id: 1,
  name: 'admin',
  role: 'admin',
  created_at: 1_766_000_000,
  last_login_at: 1_766_400_000,
}
const ANNA: User = {
  id: 2,
  name: 'Anna',
  role: 'viewer',
  created_at: 1_766_300_000,
  last_login_at: null,
}

let app: VueWrapper
let calls: Call[]
let users: User[]
let refuse: Answer | null

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  fakeSocket()
  users = [ADMIN]
  refuse = null
  ;({ calls } = fakeApi({
    'GET /api/auth': () => loggedInAs('admin', users[0]!.name),
    'GET /api/system': [200, { version: '0.6.0', hardware: 'simulator', started_at: 0 }],
    'GET /api/users': () => [200, users],
    'POST /api/users': (_request, body) => {
      if (refuse) return refuse
      const { name, role } = body as User
      const added = { ...ANNA, name, role }
      users = [...users, added]
      return [201, added]
    },
    'PATCH /api/users/1': (_request, body) => {
      users = users.map((user) => (user.id === 1 ? { ...user, ...(body as object) } : user))
      return [200, users[0]]
    },
    'PATCH /api/users/2': (_request, body) => {
      const { name, role } = body as User
      users = users.map((user) => (user.id === 2 ? { ...user, name, role } : user))
      return [200, users[1]]
    },
    'DELETE /api/users/2': () => {
      users = users.filter((user) => user.id !== 2)
      return [204]
    },
    'PUT /api/auth/password': [204],
  }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open(path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push(path)
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const plain = (text: string | null) => (text ?? '').replace(/\s+/g, ' ').trim()
const inBody = <T extends HTMLElement>(selector: string) =>
  document.body.querySelector<T>(selector)!

async function click(selector: string) {
  inBody(selector).click()
  await flushPromises()
}

async function type(id: string, value: string) {
  const input = document.getElementById(id) as HTMLInputElement
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

describe('the page "Benutzer"', () => {
  it('adds the second user and says before that the login will ask for the name', async () => {
    await open('/settings/users')
    expect(app.get('[data-test=users-only-one]').text()).toContain('deiner ist „admin“')
    expect(plain(app.get('[data-test=user-1]').text())).toMatch(/^admin ?\(du\) ?Admin/)
    expect(app.get('[data-test=user-1]').text()).toContain('Zuletzt angemeldet')
    // nobody removes themselves
    expect(app.find('[data-test=user-1] [data-test=user-remove]').exists()).toBe(false)

    refuse = [409, { detail: 'Einen Benutzer „Anna“ gibt es schon.' }]
    await click('[data-test=user-add]')
    expect(plain(inBody('[data-test=user-dialog]').textContent)).toContain('Sieht nur zu')
    await type('user-name', 'Anna')
    await type('user-password', 'Salami4567')
    await click('[data-test=user-dialog-confirm]')
    expect(inBody('[data-test=user-dialog] [role=alert]').textContent).toContain('gibt es schon')

    refuse = null
    await click('[data-test=choice-user]')
    await click('[data-test=user-dialog-confirm]')
    expect(calls.filter((call) => call.method === 'POST').at(-1)?.body).toEqual({
      name: 'Anna',
      role: 'user',
      password: 'Salami4567',
    })
    expect(document.querySelector('[data-test=user-dialog]')).toBeNull()
    expect(app.get('[role=status]').text()).toBe('„Anna“ kann sich jetzt anmelden.')
    expect(plain(app.get('[data-test=user-2]').text())).toMatch(/^Anna ?User ?Noch nie angemeldet/)
    expect(app.find('[data-test=users-only-one]').exists()).toBe(false)
  })

  it('changes and removes another user', async () => {
    users = [ADMIN, ANNA]
    await open('/settings/users')
    await click('[data-test=user-2] [data-test=user-edit]')
    expect(inBody<HTMLInputElement>('#user-name').value).toBe('Anna')
    await click('[data-test=choice-admin]')
    await click('[data-test=user-dialog-confirm]')
    // an empty password stays out: it is kept
    const patch = calls.find((call) => call.method === 'PATCH')
    expect(patch?.body).toEqual({ name: 'Anna', role: 'admin' })
    expect(plain(app.get('[data-test=user-2]').text())).toMatch(/^Anna ?Admin/)

    await click('[data-test=user-2] [data-test=user-remove]')
    expect(plain(document.body.textContent)).toContain('„Anna“ löschen?')
    await click('[data-test=remove-user-confirm]')
    expect(app.find('[data-test=user-2]').exists()).toBe(false)
    expect(app.get('[role=status]').text()).toBe('„Anna“ ist gelöscht.')
  })

  it('lets one change the own name, not the own role', async () => {
    await open('/settings/users')
    expect(app.get('nav.side [data-test=account-line]').text()).toContain('admin')
    await click('[data-test=user-1] [data-test=user-edit]')
    expect(document.getElementById('user-password')).toBeNull()
    expect(document.querySelector('[data-test=choice-viewer]')).toBeNull()
    await type('user-name', 'Thorsten')
    await click('[data-test=user-dialog-confirm]')
    expect(calls.find((call) => call.method === 'PATCH')?.body).toEqual({ name: 'Thorsten' })
    expect(app.get('nav.side [data-test=account-line]').text()).toContain('Thorsten')
  })
})

describe('the page "Mein Konto"', () => {
  it('says who one is and changes the password', async () => {
    await open('/account')
    expect(app.get('[data-test=account-name]').text()).toBe('admin')
    expect(app.get('[data-test=account-role]').text()).toContain('Darf alles')

    await type('password-current', 'Schinken123')
    await type('password-new', 'kurz')
    expect(plain(app.text())).toContain('Mindestens 8 Zeichen')
    await type('password-new', 'Salami2026')
    await type('password-repeat', 'Salami2026')
    await click('[data-test=password-change]')
    const put = calls.find((call) => call.path === '/api/auth/password')
    expect(put?.body).toEqual({ current_password: 'Schinken123', new_password: 'Salami2026' })
    expect(plain(app.text())).toContain('Passwort geändert.')
    expect((document.getElementById('password-new') as HTMLInputElement).value).toBe('')
  })
})
