// SPDX-License-Identifier: GPL-3.0-only
import type uPlot from 'uplot'
import { describe, expect, it } from 'vitest'

import { axisFont, clampWindow, lonelyPoints, MIN_WINDOW_S, timeLabels } from './chart'

const NOW = 1_766_400_000

describe('chart helpers', () => {
  it('keeps a window between ten minutes and now', () => {
    expect(clampWindow(NOW - 7200, NOW - 3600, NOW, 0)).toEqual([NOW - 7200, NOW - 3600])
    // too close: widened to ten minutes around its start
    expect(clampWindow(NOW - 7200, NOW - 7190, NOW, 0)).toEqual([NOW - 7200, NOW - 7200 + 600])
    // not into the future, the width stays
    expect(clampWindow(NOW - 600, NOW + 3000, NOW, 0)).toEqual([NOW - 3600, NOW])
    // not before the earliest, and never wider than all there is
    expect(clampWindow(NOW - 10 * 86_400, NOW, NOW, NOW - 86_400)).toEqual([NOW - 86_400, NOW])
    expect(MIN_WINDOW_S).toBe(600)
  })

  it('draws a dot only where a value has no neighbour', () => {
    const u = {
      data: [
        [1, 2, 3, 4, 5, 6],
        [1, null, 3, 4, null, 6],
      ],
    } as unknown as uPlot
    expect(lonelyPoints(u, 1)).toEqual([0, 5])
    const full = {
      data: [
        [1, 2],
        [1, 2],
      ],
    } as unknown as uPlot
    expect(lonelyPoints(full, 1)).toBeNull()
  })

  it('has a font uPlot can scale to a sharp screen', () => {
    // it multiplies /(\d+)px/ with the pixel ratio: of 11.5px only the 5
    expect(axisFont()).toMatch(/^\d+px /)
  })

  it('labels hours for two days, days for longer', () => {
    const labels = timeLabels('de-DE')
    const day = { scales: { x: { min: NOW - 86_400, max: NOW } } } as unknown as uPlot
    const month = { scales: { x: { min: NOW - 30 * 86_400, max: NOW } } } as unknown as uPlot
    const at = Date.UTC(2026, 11, 22, 12, 0) / 1000
    expect(labels(day, [at])[0]).toMatch(/^\d\d:00$/)
    expect(labels(month, [at])).toEqual(['22. Dez.'])
  })
})
