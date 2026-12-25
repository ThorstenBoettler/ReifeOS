// SPDX-License-Identifier: GPL-3.0-only
/**
 * The live connection to the service (`/api/live`, step 3.3): the current status at once
 * and on every change, new events and measurements. Opened while a page needs it
 * ({@link useLive}); connects again by itself when the Pi was away.
 */
import { defineStore } from 'pinia'
import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'

import { reportSessionLost } from '@/api/client'
import type { components } from '@/api/schema'
import { useAuthStore, type Account } from '@/stores/auth'
import { useSystemStore } from '@/stores/system'

export type Status = components['schemas']['Status']
/** A stored measurement as the service sends it after every save (``measurement``). */
export interface LiveMeasurement {
  ts: number
  [value: string]: number | null
}
export type LiveState = 'connecting' | 'open' | 'waiting'
/** A new event as `GET /api/events` lists it; `id` is null if the database missed it. */
export type LiveEvent = Omit<components['schemas']['EventOut'], 'id'> & { id: number | null }

/** Close code of the service without a valid session (reifeos.api.live). */
export const NOT_LOGGED_IN = 4401
/** Waits before connecting again: quick at first, then every 10 seconds. */
export const RETRY_DELAYS_MS = [1_000, 2_000, 5_000, 10_000] as const

interface Message {
  type: string
  data: unknown
}

export function liveUrl(location: Location = window.location): string {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${location.host}/api/live`
}

export const useLiveStore = defineStore('live', () => {
  const status = shallowRef<Status | null>(null)
  const state = ref<LiveState>('waiting')
  /** The Pi's clock minus this browser's, in seconds, from the last status. */
  const clockOffset = ref(0)
  /** The newest stored measurement; the charts load again when it changes. */
  const measurement = shallowRef<LiveMeasurement | null>(null)
  /** The newest event since the connection opened; the page "Ereignisse" adds it on top. */
  const event = shallowRef<LiveEvent | null>(null)

  let socket: WebSocket | null = null
  let users = 0
  let failures = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  function connect(): void {
    clearTimeout(timer)
    state.value = 'connecting'
    const current = new WebSocket(liveUrl())
    socket = current
    current.addEventListener('open', () => {
      if (socket !== current) return
      state.value = 'open'
      // it was away: maybe a restart with another cabinet, or a new version
      if (failures > 0) void useSystemStore().reload()
      failures = 0
    })
    current.addEventListener('message', (event: MessageEvent) => {
      if (socket !== current || typeof event.data !== 'string') return
      receive(JSON.parse(event.data) as Message)
    })
    current.addEventListener('close', (event: CloseEvent) => {
      if (socket !== current) return
      socket = null
      state.value = 'waiting'
      if (event.code === NOT_LOGGED_IN) {
        reportSessionLost()
        return
      }
      if (users > 0) {
        const delay = RETRY_DELAYS_MS[Math.min(failures, RETRY_DELAYS_MS.length - 1)]
        failures += 1
        timer = setTimeout(connect, delay)
      }
    })
  }

  function receive(message: Message): void {
    if (message.type === 'status') {
      const next = message.data as Status
      status.value = next
      clockOffset.value = next.time - Date.now() / 1000
    }
    if (message.type === 'measurement') measurement.value = message.data as LiveMeasurement
    if (message.type === 'event') event.value = message.data as LiveEvent
    if (message.type === 'account') useAuthStore().accountChanged(message.data as Account)
  }

  function disconnect(): void {
    clearTimeout(timer)
    const current = socket
    socket = null
    state.value = 'waiting'
    current?.close(1000)
  }

  /** A page starts watching; the first one opens the connection. */
  function acquire(): void {
    users += 1
    if (users === 1) {
      failures = 0
      connect()
    }
  }

  /** A page stops watching; the last one closes the connection. */
  function release(): void {
    users = Math.max(0, users - 1)
    if (users === 0) disconnect()
  }

  return { status, state, clockOffset, measurement, event, acquire, release }
})

/** Live data for the component that calls it, while it is shown. */
export function useLive() {
  const live = useLiveStore()
  onMounted(() => live.acquire())
  onBeforeUnmount(() => live.release())
  return live
}
