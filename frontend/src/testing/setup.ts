// SPDX-License-Identifier: GPL-3.0-only
/** Before every unit test file. */
import { beforeEach, vi } from 'vitest'

import { FakePlot } from './uplot'

vi.mock('uplot', () => ({ default: FakePlot }))

beforeEach(() => {
  FakePlot.all = []
})
