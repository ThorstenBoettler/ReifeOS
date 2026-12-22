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

/**
 * Inside: the newest reading of the climate sensor, the value the control works with and the
 * charts beside it show. Pi-Ager's monitor showed the mean over the last 40 minutes
 * (`climate_mean`, still on the display and for the limits); it lags behind the charts.
 */
export function inside(status: Status | null) {
  return status?.climate ?? null
}
