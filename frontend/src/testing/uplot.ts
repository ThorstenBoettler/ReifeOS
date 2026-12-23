// SPDX-License-Identifier: GPL-3.0-only
/**
 * A stand-in for uPlot in unit tests: happy-dom has no canvas to draw on. It keeps what the
 * chart was given, so a test can look at the data and options; the browser tests (e2e/)
 * draw with the real one.
 */
import type uPlot from 'uplot'

export class FakePlot {
  static all: FakePlot[] = []
  readonly root = document.createElement('div')
  readonly over = document.createElement('div')
  readonly select = { left: 0, width: 0, top: 0, height: 0 }
  readonly cursor = { idx: null as number | null }
  readonly bbox = { left: 0, top: 0, width: 300, height: 100 }
  readonly scales: Record<string, { min?: number; max?: number }> = { x: {} }
  width: number
  height: number
  destroyed = false

  constructor(
    readonly options: uPlot.Options,
    public data: uPlot.AlignedData,
    target?: HTMLElement,
  ) {
    FakePlot.all.push(this)
    this.width = options.width
    this.height = options.height
    this.root.append(this.over)
    target?.append(this.root)
  }

  /** The chart made last. */
  static get last(): FakePlot {
    const plot = FakePlot.all.at(-1)
    if (!plot) throw new Error('no chart made')
    return plot
  }

  setData(data: uPlot.AlignedData): void {
    this.data = data
  }

  setScale(key: string, limits: { min: number; max: number }): void {
    this.scales[key] = limits
  }

  setSize(size: { width: number; height: number }): void {
    this.width = size.width
    this.height = size.height
  }

  setSelect(select: { left: number; width: number }): void {
    Object.assign(this.select, select)
  }

  posToVal(position: number): number {
    const { min = 0, max = 1 } = this.scales.x ?? {}
    return min + (position / this.bbox.width) * (max - min)
  }

  valToPos(value: number): number {
    const { min = 0, max = 1 } = this.scales.x ?? {}
    return ((value - min) / (max - min || 1)) * this.bbox.width
  }

  setSeries(index: number, change: { show?: boolean }): void {
    Object.assign(this.options.series[index]!, change)
  }

  redraw(): void {}

  destroy(): void {
    this.destroyed = true
    this.root.remove()
  }
}
