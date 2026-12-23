// SPDX-License-Identifier: GPL-3.0-only
/**
 * Browser push with the real service and the real service worker. Only the push service of
 * the browser's maker is missing here: the browser "gets" its address from a stand-in, and
 * the message comes in through the developer tools.
 */
import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.use({ serviceWorkers: 'allow' })

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

/** The part of the service worker's world that the test uses. */
interface WorkerScope {
  registration: {
    getNotifications(filter?: {
      tag: string
    }): Promise<{ title: string; body: string; tag: string }[]>
  }
  NotificationEvent: new (type: string, init: object) => Event
  dispatchEvent(event: Event): boolean
}

/** Nothing listens on port 9: a message sent there says so at once. */
const ENDPOINT = 'https://127.0.0.1:9/push/abc'

/** The answer to "allow notifications?" and the subscription of a browser with push. */
async function withPush(page: Page): Promise<void> {
  await page.context().grantPermissions(['notifications'])
  await page.addInitScript((endpoint) => {
    let own: unknown = null
    PushManager.prototype.getSubscription = () => Promise.resolve(own as PushSubscription | null)
    PushManager.prototype.subscribe = async (options) => {
      const text = options?.applicationServerKey as string
      const key = atob(text.replaceAll('-', '+').replaceAll('_', '/'))
      const curve = { name: 'ECDH', namedCurve: 'P-256' }
      const { publicKey } = await crypto.subtle.generateKey(curve, true, ['deriveBits'])
      const p256dh = await crypto.subtle.exportKey('raw', publicKey)
      own = {
        endpoint,
        options: { applicationServerKey: Uint8Array.from(key, (c) => c.charCodeAt(0)).buffer },
        getKey: (name: string) => (name === 'auth' ? new ArrayBuffer(16) : p256dh),
        unsubscribe: () => {
          own = null
          return Promise.resolve(true)
        },
      }
      return own as PushSubscription
    }
  }, ENDPOINT)
}

test('switch browser push on, choose an event, switch it off', async ({ page }) => {
  const problems = complaints(page)
  await withPush(page)
  await page.goto('/settings/notifications')
  const row = page.locator('[data-test=channel-webpush]')
  await expect(row).toContainText('nicht eingerichtet')
  await row.getByRole('button', { name: 'Einrichten Browser-Push' }).click()

  const dialog = page.getByRole('dialog', { name: 'Browser-Push' })
  await expect(dialog.getByRole('textbox', { name: 'Name dieses Geräts' })).toHaveValue(/Chrome/)
  await dialog.getByRole('textbox', { name: 'Name dieses Geräts' }).fill('Testbrowser')
  await dialog.getByRole('button', { name: 'Hier einschalten' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(row).toContainText('Browser-Push ist auf „Testbrowser“ eingeschaltet.')
  await expect(row).toContainText('Bekommt noch nichts')

  // the address stays between the browser and the Pi
  const answer = await page.request.get('/api/notifications')
  const shown = await answer.text()
  expect(shown).toContain('Testbrowser')
  expect(shown).not.toContain('127.0.0.1:9')

  await page.locator('[data-test=route-power_failed-webpush]').check()
  const bar = page.locator('[data-test=unsaved]')
  await expect(bar).toContainText('Stromausfall: Browser')
  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('status')).toContainText('Gespeichert')
  await expect(row).not.toContainText('Bekommt noch nichts')

  await row.getByRole('button', { name: 'Test senden Browser-Push' }).click()
  await expect(row.getByRole('alert')).toContainText('„Testbrowser“: 127.0.0.1 nicht erreichbar')

  await row.getByRole('button', { name: 'Geräte Browser-Push' }).click()
  await expect(dialog).toContainText('dieses Gerät')
  await dialog.getByRole('button', { name: 'Testbrowser ausschalten' }).click()
  await expect(dialog.getByRole('button', { name: 'Hier einschalten' })).toBeVisible()
  await dialog.getByRole('button', { name: 'Abbrechen' }).click()
  await expect(row).toContainText('nicht eingerichtet')
  await page.request.patch('/api/settings', {
    data: { notifications: { events: { power_failed: null } } },
  })
  expect(problems).toEqual([])
})

test('the service worker shows a message and a click opens the events', async ({
  page,
  baseURL,
}) => {
  await page.context().grantPermissions(['notifications'])
  const starting = page.context().waitForEvent('serviceworker')
  await page.goto('/')
  const worker = await starting
  await page.evaluate(() => navigator.serviceWorker.ready)

  const tools = await page.context().newCDPSession(page)
  const registered = new Promise<string>((resolve) => {
    tools.on('ServiceWorker.workerRegistrationUpdated', ({ registrations }) => {
      const own = registrations.find(({ isDeleted }) => !isDeleted)
      if (own) resolve(own.registrationId)
    })
  })
  await tools.send('ServiceWorker.enable')
  const registrationId = await registered
  const deliver = (data: string) =>
    tools.send('ServiceWorker.deliverPushMessage', { origin: baseURL!, registrationId, data })
  const shown = () =>
    worker.evaluate(async () => {
      const { registration } = globalThis as unknown as WorkerScope
      const all = await registration.getNotifications()
      return all.map(({ title, body, tag }) => ({ title, body, tag }))
    })

  const message = (body: string) =>
    JSON.stringify({
      web_push: 8030,
      notification: {
        title: 'Temperatur zu hoch',
        lang: 'de',
        body,
        tag: 'k1',
        navigate: `${baseURL}/events`,
      },
    })
  await deliver(message('15,2 °C'))
  await expect.poll(shown).toEqual([{ title: 'Temperatur zu hoch', body: '15,2 °C', tag: 'k1' }])
  // sent once more after a failure: it takes the place of the first
  await deliver(message('15,3 °C'))
  await expect.poll(shown).toEqual([{ title: 'Temperatur zu hoch', body: '15,3 °C', tag: 'k1' }])
  // something else still shows, or the browser takes the permission away
  await deliver('kein JSON')
  await expect.poll(async () => (await shown()).map(({ title }) => title)).toContain('ReifeOS')

  await worker.evaluate(async () => {
    const scope = globalThis as unknown as WorkerScope
    const [notification] = await scope.registration.getNotifications({ tag: 'k1' })
    scope.dispatchEvent(new scope.NotificationEvent('notificationclick', { notification }))
  })
  await expect(page).toHaveURL(/\/events$/)
  await expect.poll(async () => (await shown()).map(({ title }) => title)).toEqual(['ReifeOS'])
})
