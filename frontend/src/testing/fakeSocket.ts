// SPDX-License-Identifier: GPL-3.0-only
/** A stand-in for the browser's WebSocket in unit tests: the test opens, sends and closes. */
import { vi } from 'vitest'

import type { components } from '@/api/schema'

type Status = components['schemas']['Status']

export class FakeSocket extends EventTarget {
  static all: FakeSocket[] = []
  closedWith: number | null = null

  constructor(readonly url: string) {
    super()
    FakeSocket.all.push(this)
  }

  /** The newest socket, the one the store is using. */
  static get last(): FakeSocket {
    const socket = FakeSocket.all.at(-1)
    if (!socket) throw new Error('no WebSocket opened')
    return socket
  }

  close(code = 1000): void {
    this.closedWith = code
  }

  /** The service accepted the connection. */
  open(): void {
    this.dispatchEvent(new Event('open'))
  }

  send(type: string, data: unknown): void {
    this.dispatchEvent(new MessageEvent('message', { data: JSON.stringify({ type, data }) }))
  }

  /** The service or the network ended the connection. */
  drop(code = 1006): void {
    const event = new Event('close') as Event & { code: number }
    event.code = code
    this.dispatchEvent(event)
  }
}

export function fakeSocket(): typeof FakeSocket {
  FakeSocket.all = []
  vi.stubGlobal('WebSocket', FakeSocket)
  return FakeSocket
}

/** A status as the simulator sends it: running, mode 3, one probe, two scales. */
export function makeStatus(changes: Partial<Status> = {}): Status {
  return {
    time: 1_766_400_000,
    running: true,
    safe_state: [],
    manual_light: false,
    camera_light: false,
    measured_at: 1_766_399_990,
    climate: { temperature: 15.24, humidity: 78.6, humidity_abs: 10.2, battery_v: null },
    climate_mean: null,
    climate_external: { temperature: 18.4, humidity: 56, humidity_abs: 8.9, battery_v: 2.9 },
    setpoints: { mode: 3, mode_name: 'auto', temperature: 15, humidity: 78 },
    defrosting: false,
    meat: [12.8],
    weights: [1360, 845],
    compressor_current: null,
    relays: {
      cooling: true,
      heating: false,
      humidifier: false,
      dehumidifier: false,
      circulation_fan: true,
      exhaust_fan: false,
      light: false,
      uv: false,
    },
    failed_sensors: [],
    inputs: { switch_closed: true, battery_low: false, power_failed: false },
    program: null,
    ...changes,
  }
}
