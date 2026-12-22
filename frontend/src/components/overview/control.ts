// SPDX-License-Identifier: GPL-3.0-only
/** What the status line says about the control, from the live status and the connection. */
import type { LiveState, Status } from '@/stores/live'

export type ControlState = 'running' | 'stopped' | 'safe' | 'inactive' | 'connecting' | 'offline'

export function controlState(status: Status | null, connection: LiveState): ControlState {
  if (connection !== 'open') return status ? 'offline' : 'connecting'
  if (!status) return 'connecting'
  if (!status.running) return 'stopped'
  if (status.safe_state.length > 0) return 'safe'
  if (!status.setpoints) return 'inactive'
  return 'running'
}

/** Inside: the mean of the sensors the display shows, else the climate sensor alone. */
export function inside(status: Status | null) {
  return status?.climate_mean ?? status?.climate ?? null
}
