// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import { changedPaths, mergePatch, setValueAt, valueAt } from './useDraft'

describe('a draft and its changes', () => {
  const before = {
    climate: { mode: 3, setpoint_temperature: 15, offsets: [{ t: 2, c: 0.5 }] },
    timers: { exhaust: { on_s: 0, off_s: 86400 } },
    defrost: null,
  }

  it('sends only what changed, lists whole', () => {
    const after = structuredClone(before)
    after.climate.setpoint_temperature = 15.5
    after.climate.offsets[0]!.c = 0.6
    after.timers.exhaust.on_s = 600
    expect(mergePatch(before, after)).toEqual({
      climate: { setpoint_temperature: 15.5, offsets: [{ t: 2, c: 0.6 }] },
      timers: { exhaust: { on_s: 600 } },
    })
    expect(changedPaths(before, after)).toEqual([
      'climate.setpoint_temperature',
      'climate.offsets',
      'timers.exhaust.on_s',
    ])
    expect(mergePatch(before, structuredClone(before))).toBeUndefined()
  })

  it('reads and writes by path', () => {
    const value = structuredClone(before)
    expect(valueAt(value, 'timers.exhaust.off_s')).toBe(86400)
    expect(valueAt(value, 'defrost.active')).toBeUndefined()
    setValueAt(value, 'timers.exhaust.off_s', 1800)
    expect(value.timers.exhaust.off_s).toBe(1800)
  })
})
