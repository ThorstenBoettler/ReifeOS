// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { onSessionLost } from '@/api/client'
import { fakeSocket, makeStatus, type FakeSocket } from '@/testing/fakeSocket'

import { liveUrl, NOT_LOGGED_IN, useLiveStore } from './live'

let sockets: typeof FakeSocket

describe('live connection', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    sockets = fakeSocket()
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('uses ws:// or wss:// like the page', () => {
    expect(liveUrl({ protocol: 'http:', host: 'reifeos.local:8080' } as Location)).toBe(
      'ws://reifeos.local:8080/api/live',
    )
    expect(liveUrl({ protocol: 'https:', host: 'schrank.example' } as Location)).toBe(
      'wss://schrank.example/api/live',
    )
  })

  it('keeps the newest status and the clock of the Pi', () => {
    vi.setSystemTime(1_766_399_940_000)
    const live = useLiveStore()
    live.acquire()
    expect(live.state).toBe('connecting')
    sockets.last.open()
    expect(live.state).toBe('open')

    sockets.last.send('status', makeStatus())
    expect(live.status?.climate?.temperature).toBe(15.24)
    expect(live.clockOffset).toBe(60)

    sockets.last.send('event', { id: 1 })
    sockets.last.send('status', makeStatus({ running: false }))
    expect(live.status?.running).toBe(false)
  })

  it('opens one connection for all pages and closes it after the last', () => {
    const live = useLiveStore()
    live.acquire()
    live.acquire()
    expect(sockets.all).toHaveLength(1)
    live.release()
    expect(sockets.last.closedWith).toBeNull()
    live.release()
    expect(sockets.last.closedWith).toBe(1000)
    expect(live.state).toBe('waiting')

    // a late close of the old socket starts nothing new
    sockets.last.drop()
    vi.advanceTimersByTime(60_000)
    expect(sockets.all).toHaveLength(1)
  })

  it('connects again, quickly at first, then every 10 seconds', () => {
    const live = useLiveStore()
    live.acquire()
    const waits: number[] = []
    for (let attempt = 0; attempt < 5; attempt++) {
      const before = sockets.all.length
      sockets.last.drop()
      expect(live.state).toBe('waiting')
      let waited = 0
      while (sockets.all.length === before) {
        vi.advanceTimersByTime(500)
        waited += 500
      }
      waits.push(waited)
    }
    expect(waits).toEqual([1000, 2000, 5000, 10_000, 10_000])

    // once through, the next drop is quick again
    sockets.last.open()
    sockets.last.drop()
    vi.advanceTimersByTime(1000)
    expect(sockets.all).toHaveLength(7)
  })

  it('sends the browser to the login when the session is gone', () => {
    const lost = vi.fn()
    onSessionLost(lost)
    const live = useLiveStore()
    live.acquire()
    sockets.last.drop(NOT_LOGGED_IN)
    expect(lost).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(60_000)
    expect(sockets.all).toHaveLength(1)
  })
})
