// SPDX-License-Identifier: GPL-3.0-only
// The service worker of the installed app (only over HTTPS, e.g. behind a reverse proxy).
// It keeps nothing but a small page for when the Pi cannot be reached; everything else
// comes from the Pi as without it, so an update is there at once. Pages are asked from
// the network first, the offline page only if that fails.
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
