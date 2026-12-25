// SPDX-License-Identifier: GPL-3.0-only
/**
 * What the charts of the history share: colours from the theme, the time axis in the
 * browser's language, zooming with the mouse and with two fingers.
 */
import type uPlot from 'uplot'

/** Room on the right for the values of the y axis; the same in every chart, so they line up. */
export const Y_AXIS_SIZE = 46
/** Not closer than ten minutes. */
export const MIN_WINDOW_S = 600

/** A colour of the theme (`--temp`), read when the chart draws, so a theme change shows. */
export function themeColor(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'
}

/** Whole pixels only: uPlot scales the digits before "px" and would read 11.5px as 5px. */
export function axisFont(): string {
  return `12px ${getComputedStyle(document.body).fontFamily}`
}

/** Labels of the time axis: hours for up to two days, else days. */
export function timeLabels(locale: string) {
  const hours = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' })
  const days = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short' })
  return (u: uPlot, splits: number[]): string[] => {
    const min = u.scales.x?.min ?? 0
    const max = u.scales.x?.max ?? 0
    const format = max - min <= 2 * 86_400 ? hours : days
    return splits.map((seconds) => format.format(seconds * 1000))
  }
}

/** The x axis: grid lines everywhere, labels only where `labels` is set. */
export function timeAxis(locale: string, labels: boolean): uPlot.Axis {
  return {
    scale: 'x',
    show: true,
    size: labels ? 24 : 0,
    gap: 4,
    font: axisFont(),
    stroke: () => themeColor('--ink-3'),
    grid: { stroke: () => themeColor('--line'), width: 1, dash: [2, 3] },
    ticks: { show: false },
    space: 70,
    values: labels ? timeLabels(locale) : (_u: uPlot, splits: number[]) => splits.map(() => ''),
  }
}

/** The y axis on the right with numbers as the browser writes them (15,5). */
export function valueAxis(locale: string, digits: number, show = true): uPlot.Axis {
  const format = new Intl.NumberFormat(locale, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  return {
    scale: 'y',
    side: 1,
    size: Y_AXIS_SIZE,
    gap: 6,
    font: axisFont(),
    stroke: () => themeColor('--ink-3'),
    grid: { show, stroke: () => themeColor('--line'), width: 1 },
    ticks: { show: false },
    space: 28,
    values: show
      ? (_u: uPlot, splits: number[]) => splits.map((value) => format.format(value))
      : (_u: uPlot, splits: number[]) => splits.map(() => ''),
  }
}

/** Keeps a window within ten minutes and now, and not before `earliest`. */
export function clampWindow(
  start: number,
  end: number,
  now: number,
  earliest: number,
): [number, number] {
  let width = Math.max(end - start, MIN_WINDOW_S)
  width = Math.min(width, now - earliest)
  let from = Math.max(start, earliest)
  if (from + width > now) from = now - width
  return [from, from + width]
}

export interface Zooming {
  /** The window shown now (seconds). */
  window(): [number, number]
  /** A new window, while the fingers move. */
  change(start: number, end: number): void
  /** The fingers are off: the window is final. */
  done(): void
}

/**
 * One finger moves the chart sideways, two fingers zoom it. Up and down stays with the
 * page (touch-action: pan-y), so the page still scrolls.
 */
export function touchZoom(over: HTMLElement, zooming: Zooming): () => void {
  let start: { xs: number[]; window: [number, number]; left: number; width: number } | null = null
  // at most one new window per frame: a phone sends touch moves faster than it draws
  let pending: [number, number] | null = null
  let frame = 0

  function apply(): void {
    frame = 0
    if (pending) zooming.change(...pending)
    pending = null
  }

  function change(from: number, to: number): void {
    pending = [from, to]
    if (!frame) frame = requestAnimationFrame(apply)
  }

  const xs = (event: TouchEvent) => [...event.touches].map((touch) => touch.clientX)

  function begin(event: TouchEvent): void {
    const rect = over.getBoundingClientRect()
    start = { xs: xs(event), window: zooming.window(), left: rect.left, width: rect.width }
  }

  function move(event: TouchEvent): void {
    if (!start || start.width === 0) return
    const now = xs(event)
    if (now.length !== start.xs.length) {
      begin(event)
      return
    }
    const [from, to] = start.window
    const span = to - from
    const perPixel = span / start.width
    if (now.length >= 2) {
      const [a0, b0] = start.xs as [number, number]
      const [a1, b1] = now as [number, number]
      const before = Math.max(Math.abs(b0 - a0), 10)
      const after = Math.max(Math.abs(b1 - a1), 10)
      const width = (span * before) / after
      // the value under the middle of the fingers stays under it
      const anchor = from + ((a0 + b0) / 2 - start.left) * perPixel
      const at = ((a1 + b1) / 2 - start.left) / start.width
      change(anchor - at * width, anchor - at * width + width)
    } else {
      const shift = (now[0]! - start.xs[0]!) * perPixel
      change(from - shift, to - shift)
    }
    event.preventDefault()
  }

  function end(event: TouchEvent): void {
    if (event.touches.length > 0) {
      begin(event)
      return
    }
    if (frame) {
      cancelAnimationFrame(frame)
      apply()
    }
    if (start) zooming.done()
    start = null
  }

  over.style.touchAction = 'pan-y'
  over.addEventListener('touchstart', begin, { passive: true })
  over.addEventListener('touchmove', move, { passive: false })
  over.addEventListener('touchend', end)
  over.addEventListener('touchcancel', end)
  return () => {
    cancelAnimationFrame(frame)
    over.removeEventListener('touchstart', begin)
    over.removeEventListener('touchmove', move)
    over.removeEventListener('touchend', end)
    over.removeEventListener('touchcancel', end)
  }
}

/**
 * Shaded stretches behind the lines (defrosting): each value is the share of the stretch
 * around `x[i]`, `width` seconds wide; neighbours run together.
 */
export function drawShade(
  u: uPlot,
  x: readonly number[],
  share: readonly (number | null)[],
  width: number,
  label: string,
): void {
  const ctx = u.ctx
  const { top, height } = u.bbox
  ctx.save()
  ctx.fillStyle = themeColor('--surface-2')
  ctx.strokeStyle = themeColor('--line')
  let from: number | null = null
  const flush = (to: number) => {
    if (from === null) return
    const left = Math.max(u.valToPos(from, 'x', true), u.bbox.left)
    const right = Math.min(u.valToPos(to, 'x', true), u.bbox.left + u.bbox.width)
    if (right > left) {
      ctx.fillRect(left, top, Math.max(right - left, 2), height)
      if (right - left > 60 * devicePixelRatio) {
        ctx.fillStyle = themeColor('--ink-2')
        ctx.font = axisFont().replace(/^[\d.]+px/, `${11 * devicePixelRatio}px`)
        ctx.fillText(label, left + 5 * devicePixelRatio, top + 13 * devicePixelRatio)
        ctx.fillStyle = themeColor('--surface-2')
      }
    }
    from = null
  }
  for (let i = 0; i < x.length; i++) {
    const on = (share[i] ?? 0) > 0
    const begin = x[i]! - width / 2
    // a stretch without measurements ends a shaded one
    if (from !== null && i > 0 && x[i]! - x[i - 1]! > 1.5 * width) flush(x[i - 1]! + width / 2)
    if (on && from === null) from = begin
    if (!on) flush(begin)
  }
  if (x.length) flush(x[x.length - 1]! + width / 2)
  ctx.restore()
}

/** Draws a dot only for values without a neighbour, which a line cannot show. */
export function lonelyPoints(u: uPlot, seriesIndex: number): number[] | null {
  const values = u.data[seriesIndex] ?? []
  const lonely: number[] = []
  for (let i = 0; i < values.length; i++) {
    if (values[i] == null) continue
    if ((i === 0 || values[i - 1] == null) && (i === values.length - 1 || values[i + 1] == null))
      lonely.push(i)
  }
  return lonely.length ? lonely : null
}

/**
 * Calls `apply` only while the element is on screen; out of view, it catches up once the
 * element scrolls in. On the phone most charts are out of view while two fingers zoom one,
 * and each one drawn costs time on every frame.
 */
export function whileOnScreen(element: HTMLElement, apply: () => void) {
  let visible = true
  let stale = false
  const observer =
    typeof IntersectionObserver === 'undefined'
      ? null
      : new IntersectionObserver((entries) => {
          visible = entries.at(-1)?.isIntersecting ?? visible
          if (visible && stale) {
            stale = false
            apply()
          }
        })
  observer?.observe(element)
  return {
    request(): void {
      if (visible) apply()
      else stale = true
    },
    stop(): void {
      observer?.disconnect()
    },
  }
}
