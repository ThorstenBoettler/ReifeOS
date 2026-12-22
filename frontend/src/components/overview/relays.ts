// SPDX-License-Identifier: GPL-3.0-only
/** The eight relays of the cabinet (reifeos.hardware Relay), with their symbols. */
import { DropletOff, Droplets, Fan, Flame, Lightbulb, Snowflake, Sun, Wind } from '@lucide/vue'

export const RELAYS = [
  { key: 'cooling', icon: Snowflake },
  { key: 'heating', icon: Flame },
  { key: 'humidifier', icon: Droplets },
  { key: 'circulation_fan', icon: Fan },
  { key: 'exhaust_fan', icon: Wind },
  { key: 'light', icon: Lightbulb },
  { key: 'dehumidifier', icon: DropletOff },
  { key: 'uv', icon: Sun },
] as const

export type RelayKey = (typeof RELAYS)[number]['key']

export function relay(key: RelayKey) {
  return RELAYS.find((entry) => entry.key === key)!
}
