// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '@/App.vue'
import { makeI18n } from '@/i18n'
import { makeRouter } from '@/router'
import { loggedInAs, fakeApi, type Call } from '@/testing/fakeApi'
import { fakeSocket } from '@/testing/fakeSocket'
import { makeSettings } from '@/testing/settings'

let calls: Call[]
let app: VueWrapper
let channels: Record<string, Record<string, unknown> | null>

const EVENTS = {
  power_failed: 'Stromausfall',
  power_restored: 'Strom wieder da',
  temperature_high: 'Temperatur zu hoch',
}

function settings() {
  const answer = makeSettings()
  const values = answer.values as Record<string, unknown>
  values.notifications = { language: 'de', events: { power_failed: ['email'] } }
  values.buzzer = {
    patterns: {
      short: { repeat: 3, on_s: 0.5, off_s: 0.5, pause_s: 0.5 },
      long: { repeat: 3, on_s: 3, off_s: 3, pause_s: 2 },
    },
    events: { power_failed: 'short' },
  }
  return answer
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: () => {} }))
  fakeSocket()
  channels = {
    email: null,
    pushover: null,
    telegram: null,
    openwa: null,
    webpush: null,
    mqtt: null,
  }
  ;({ calls } = fakeApi({
    'GET /api/auth': loggedInAs('admin'),
    'GET /api/notifications': () => [
      200,
      { channels, names: {}, events: EVENTS, mqtt_connected: null },
    ],
    'GET /api/settings': [200, settings()],
    'PATCH /api/settings': [200, { ...settings(), changed: 'x' }],
    'PUT /api/notifications/email': (_request, body) => {
      channels.email = { ...(body as object), password: '***' }
      return [200, channels.email]
    },
    'POST /api/notifications/email/test': [
      502,
      { detail: 'Mailserver nicht erreichbar: Connection refused' },
    ],
  }))
})

afterEach(() => {
  app.unmount()
  document.body.innerHTML = ''
})

async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter(createMemoryHistory())
  await router.push('/settings/notifications')
  app = mount(App, {
    attachTo: document.body,
    global: { plugins: [pinia, router, makeI18n('de')] },
  })
  await flushPromises()
}

const plain = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ')
const dialog = () => document.querySelector('[data-test=channel-dialog-email]') as HTMLElement

async function type(id: string, value: string) {
  const input = document.getElementById(id) as HTMLInputElement | HTMLTextAreaElement
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

async function click(element: Element | null) {
  ;(element as HTMLElement).click()
  await flushPromises()
}

describe('the page "Benachrichtigungen"', () => {
  it('sets up e-mail and says why the test failed', async () => {
    await open()
    expect(plain(app.get('[data-test=channel-email]').text())).toContain('nicht eingerichtet')
    await app.get('[data-test=edit-email]').trigger('click')
    await flushPromises()

    await click(dialog().querySelector('[data-test=channel-dialog-email-confirm]'))
    expect(plain(dialog().textContent)).toContain('Bitte ausfüllen: Server, Empfänger.')
    expect(calls.filter((call) => call.method === 'PUT')).toEqual([])

    await type('channel-email-host', 'smtp.example.org')
    await type('channel-email-username', 'schrank@example.org')
    await type('channel-email-password', 'geheim')
    await type('channel-email-recipients', 'a@example.org, b@example.org')
    await click(dialog().querySelector('[data-test=channel-dialog-email-confirm]'))
    const put = calls.find((call) => call.method === 'PUT')
    expect(put?.body).toEqual({
      host: 'smtp.example.org',
      port: 587,
      security: null,
      username: 'schrank@example.org',
      password: 'geheim',
      sender: '',
      recipients: ['a@example.org', 'b@example.org'],
    })
    expect(dialog()).toBeNull()
    const row = app.get('[data-test=channel-email]')
    expect(plain(row.text())).toContain('smtp.example.org:587')

    await row.get('[data-test=test-email]').trigger('click')
    await flushPromises()
    expect(row.get('[role=alert]').text()).toBe('Mailserver nicht erreichbar: Connection refused')
  })

  it.each(['email', 'pushover', 'telegram', 'openwa', 'mqtt'])(
    'opens the dialog to set up %s',
    async (channel) => {
      await open()
      await app.get(`[data-test=edit-${channel}]`).trigger('click')
      await flushPromises()
      const form = document.querySelector(`[data-test=channel-dialog-${channel}]`)
      expect(form, 'the button did nothing').not.toBeNull()
      expect(plain(form?.textContent)).toContain('einrichten')
    },
  )

  it('keeps the stored password when its box stays empty', async () => {
    channels.email = {
      host: 'smtp.example.org',
      port: 465,
      security: 'ssl',
      username: 'schrank@example.org',
      password: '***',
      sender: '',
      recipients: ['a@example.org'],
    }
    await open()
    await app.get('[data-test=edit-email]').trigger('click')
    await flushPromises()
    expect(plain(dialog().textContent)).toContain('Gespeichert. Leer lassen, um es zu behalten.')
    await type('channel-email-host', 'mail.example.org')
    await click(dialog().querySelector('[data-test=channel-dialog-email-confirm]'))
    const put = calls.find((call) => call.method === 'PUT')
    expect(put?.body).toMatchObject({ host: 'mail.example.org', password: '***', security: 'ssl' })
  })

  it('says when a channel is set up but hears of nothing yet', async () => {
    channels.email = { host: 'smtp.example.org', port: 587, password: '***', recipients: ['a'] }
    channels.telegram = { bot_token: '***', chat_id: '42' }
    await open()
    expect(app.get('[data-test=channel-email]').text()).not.toContain('Bekommt noch nichts')
    expect(app.get('[data-test=channel-telegram]').text()).toContain('Bekommt noch nichts')
    expect(app.get('[data-test=channel-pushover]').text()).not.toContain('Bekommt noch nichts')
  })

  it('saves what the messages are written in', async () => {
    await open()
    const german = app.get('[data-test=message-language] [data-test=choice-de]')
    expect(german.attributes('data-state')).toBe('checked')
    await app.get('[data-test=message-language] [data-test=choice-en]').trigger('click')
    await flushPromises()
    const bar = app.get('[data-test=unsaved]')
    expect(plain(bar.text())).toContain('Nicht gespeichert: Nachrichten auf Englisch')
    await bar.get('button.primary').trigger('click')
    await flushPromises()
    const patch = calls.find((call) => call.method === 'PATCH')
    expect(patch?.body).toEqual({ notifications: { language: 'en' }, program_phase: false })
  })

  it('saves which events go where, with the beep', async () => {
    channels.email = { host: 'smtp.example.org', port: 587, password: '***', recipients: ['a'] }
    await open()
    // events the service can't send are greyed out
    const high = app.get('[data-test=route-temperature_high-email]')
    expect((high.element as HTMLInputElement).disabled).toBe(false)
    const low = app.get('[data-test=route-temperature_low-email]')
    expect((low.element as HTMLInputElement).disabled).toBe(true)

    await app.get('[data-test=route-power_restored-email]').setValue(true)
    await app.get('[data-test=beep-power_restored]').setValue('long')
    await app.get('[data-test=route-power_failed-email]').setValue(false)
    const bar = app.get('[data-test=unsaved]')
    expect(plain(bar.text())).toContain(
      'Nicht gespeichert: Stromausfall: keine Nachricht und Strom wieder da: E-Mail, Summer lang',
    )
    await bar.get('button.primary').trigger('click')
    await flushPromises()
    const patch = calls.find((call) => call.method === 'PATCH')
    expect(patch?.body).toEqual({
      notifications: { events: { power_failed: null, power_restored: ['email'] } },
      buzzer: { events: { power_restored: 'long' } },
      program_phase: false,
    })
  })
})
