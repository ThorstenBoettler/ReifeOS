// SPDX-License-Identifier: GPL-3.0-only
// The service worker of the installed app (only over HTTPS, e.g. behind a reverse proxy).
// It keeps nothing but a small page for when the Pi cannot be reached; everything else
// comes from the Pi as without it, so an update is there at once. Pages are asked from
// the network first, the offline page only if that fails.
//
// It also shows the messages of the browser push, when the app is closed too
// (backend: reifeos/notify/webpush.py).
const CACHE = 'reifeos-offline-1'
const OFFLINE = '/offline.html'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE)))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)))
})

// --- browser push -------------------------------------------------------------------------

const EVENTS = '/events'
const PUSH_API = '/api/notifications/webpush'

/** The message in the form of "declarative web push"; Safari shows it without this. */
async function show(data) {
  let message = {}
  try {
    message = data.json().notification ?? {}
  } catch {
    // whatever it was: a push without a visible message costs the site its permission
  }
  const { title = 'ReifeOS', body = '', tag = '', lang = 'de', navigate = EVENTS } = message
  await self.registration.showNotification(title, {
    body,
    tag,
    lang,
    icon: '/icons/icon-192.png',
    data: { navigate },
  })
}

/** The page of the message, in the app if it is open: it goes there itself (src/main.ts). */
async function open(address) {
  const { origin, pathname, search } = new URL(address, self.location.origin)
  const path = origin === self.location.origin ? pathname + search : EVENTS
  const [window] = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
  if (!window) {
    await self.clients.openWindow(path)
    return
  }
  window.postMessage({ type: 'open', path })
  await window.focus()
}

/** As the service names a subscription: 16 characters of the SHA-256 of its address. */
async function idOf(endpoint) {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  const hex = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0'))
  return hex.join('').slice(0, 16)
}

/** The browser gave this device a new address: the service gets it in place of the old. */
async function renew({ oldSubscription, newSubscription }) {
  if (!oldSubscription) return // which one it was is lost: the page offers to switch it on
  let subscription = newSubscription
  if (!subscription) {
    const answer = await fetch(`${PUSH_API}/key`, { method: 'POST' })
    if (!answer.ok) return
    subscription = await self.registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: (await answer.json()).public_key,
    })
  }
  const { endpoint, keys } = subscription.toJSON()
  await fetch(`${PUSH_API}/devices/${await idOf(oldSubscription.endpoint)}`, {
    method: 'PUT',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ endpoint, p256dh: keys.p256dh, auth: keys.auth }),
  })
}

self.addEventListener('push', (event) => event.waitUntil(show(event.data)))

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  event.waitUntil(open(event.notification.data?.navigate ?? EVENTS))
})

self.addEventListener('pushsubscriptionchange', (event) => event.waitUntil(renew(event)))
