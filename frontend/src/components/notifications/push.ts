// SPDX-License-Identifier: GPL-3.0-only
/**
 * Browser push on this device: whether it can, switching it on and off. The browser asks
 * the push service of its maker (Apple, Google, Mozilla) for an address, and the service
 * on the Pi sends there (backend: `reifeos/notify/webpush.py`). What arrives, the service
 * worker shows (`public/sw.js`).
 */
import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type PushDevice = components['schemas']['PushDeviceOut']

/**
 * - `ready`: it can be switched on
 * - `insecure`: the page came over http; browsers allow push only over https
 * - `install`: iPhone and iPad have it only in the app on the Home Screen
 * - `denied`: the user has blocked notifications for this page in the browser
 * - `unsupported`: this browser has no push
 */
export type PushSupport = 'ready' | 'insecure' | 'install' | 'denied' | 'unsupported'

const isIpad = () => /Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1
const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || isIpad()

/** Opened from the Home Screen or as an installed app, without the browser around it. */
export function isApp(): boolean {
  const { standalone } = navigator as Navigator & { standalone?: boolean }
  return standalone === true || window.matchMedia('(display-mode: standalone)').matches
}

export function pushSupport(): PushSupport {
  if (!window.isSecureContext) return 'insecure'
  const able = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
  if (!able) return isIos() && !isApp() ? 'install' : 'unsupported'
  return Notification.permission === 'denied' ? 'denied' : 'ready'
}

/** What the list calls this browser: "iPhone (App)", "Mac (Safari)", "Android (Chrome)". */
export function deviceName(): string {
  const agent = navigator.userAgent
  const first = (pairs: [RegExp, string][]) => pairs.find(([pattern]) => pattern.test(agent))?.[1]
  const system = isIpad()
    ? 'iPad'
    : first([
        [/iPhone|iPod/, 'iPhone'],
        [/iPad/, 'iPad'],
        [/Android/, 'Android'],
        [/Macintosh/, 'Mac'],
        [/Windows/, 'Windows'],
        [/CrOS/, 'Chromebook'],
        [/Linux/, 'Linux'],
      ])
  const browser = isApp()
    ? 'App'
    : first([
        [/Edg/, 'Edge'],
        [/OPR\//, 'Opera'],
        [/Firefox|FxiOS/, 'Firefox'],
        [/Chrome|CriOS/, 'Chrome'],
        [/Safari/, 'Safari'],
      ])
  return browser ? `${system ?? 'Browser'} (${browser})` : (system ?? 'Browser')
}

/** As the service names a device: 16 characters of the SHA-256 of its address. */
export async function idOf(endpoint: string): Promise<string> {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  const hex = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0'))
  return hex.join('').slice(0, 16)
}

function base64url(data: ArrayBuffer | null | undefined): string {
  const text = String.fromCharCode(...new Uint8Array(data ?? new ArrayBuffer(0)))
  return btoa(text).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}

async function subscription(): Promise<PushSubscription | null> {
  if (!('serviceWorker' in navigator)) return null
  const registration = await navigator.serviceWorker.getRegistration()
  return (await registration?.pushManager?.getSubscription()) ?? null
}

/** The id this device has in the service's list, if it is switched on there. */
export async function ownId(devices: PushDevice[]): Promise<string | null> {
  if (pushSupport() !== 'ready' || Notification.permission !== 'granted') return null
  const own = await subscription()
  if (!own) return null
  const id = await idOf(own.endpoint)
  return devices.some((device) => device.id === id) ? id : null
}

/** The browser said no: the user closed or refused its question. */
export class PushRefusedError extends Error {}
/** The browser did not get an address from the push service of its maker. */
export class PushServiceError extends Error {}

/**
 * Switches messages on for this device. Call it straight from a click: Safari shows its
 * question only then.
 */
export async function switchOn(name: string): Promise<PushDevice> {
  if ((await Notification.requestPermission()) !== 'granted') throw new PushRefusedError()
  const { public_key } = unwrap(await api.POST('/api/notifications/webpush/key'))
  // registered at the start of the app already (main.ts); the same again changes nothing
  await navigator.serviceWorker.register('/sw.js')
  const { pushManager } = await navigator.serviceWorker.ready
  let own = await pushManager.getSubscription()
  if (own && base64url(own.options.applicationServerKey) !== public_key) {
    // made for another key, e.g. before a new SD card: nothing sent with the new one arrives
    await own.unsubscribe()
    own = null
  }
  try {
    own ??= await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: public_key })
  } catch (error) {
    throw new PushServiceError(error instanceof Error ? error.message : String(error))
  }
  return unwrap(
    await api.POST('/api/notifications/webpush/devices', {
      body: {
        name,
        origin: window.location.origin,
        endpoint: own.endpoint,
        p256dh: base64url(own.getKey('p256dh')),
        auth: base64url(own.getKey('auth')),
      },
    }),
  )
}

/** Takes a device off the list; this one also gives its address back to the browser. */
export async function switchOff(device: PushDevice): Promise<void> {
  unwrap(
    await api.DELETE('/api/notifications/webpush/devices/{device_id}', {
      params: { path: { device_id: device.id } },
    }),
  )
  await forgetOwn(device.id)
}

/** Gives this device's address back, if it is the one with this id (or any). */
export async function forgetOwn(id?: string): Promise<void> {
  const own = await subscription()
  if (own && (id === undefined || (await idOf(own.endpoint)) === id)) await own.unsubscribe()
}
