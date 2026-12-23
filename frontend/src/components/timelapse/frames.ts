// SPDX-License-Identifier: GPL-3.0-only
/**
 * The pictures of one timelapse, for the player and the video: fetched a little ahead,
 * decoded, and let go again once they are behind. A decoded picture takes over a megabyte,
 * so hundreds of them must never be there at once; the browser keeps the files themselves
 * in its cache.
 */
import { api, ApiError, OfflineError, unwrap } from '@/api/client'

/** Decoded ahead of the one that is asked for. */
const AHEAD = 12
/** Fetched at the same time: the Pi has other things to do as well. */
const PARALLEL = 3
/** A video needs hundreds of answers in a row: a gap in the WLAN must not end it. */
const RETRY_AFTER_MS = [500, 2_000]

type Bitmap = ImageBitmap | null

interface Entry {
  promise: Promise<Bitmap>
  resolve: (bitmap: Bitmap) => void
  reject: (error: unknown) => void
  started: boolean
  bitmap: Bitmap
}

export class Frames {
  private readonly entries = new Map<number, Entry>()
  private at = 0
  private loading = 0
  private closed = false

  constructor(
    private readonly timelapse: number,
    /** The numbers of its pictures, in order. */
    private readonly numbers: readonly number[],
  ) {}

  get count(): number {
    return this.numbers.length
  }

  /**
   * The picture at `index`, from 0; null if its file is gone. It stays usable until a
   * picture other than this one or the next is asked for.
   */
  get(index: number): Promise<Bitmap> {
    this.at = index
    for (const [key, entry] of this.entries) {
      if (key < index - 1 || key > index + AHEAD) {
        this.entries.delete(key)
        entry.bitmap?.close()
        entry.resolve(null) // if someone still waits, it is no longer about this picture
      }
    }
    for (let key = index; key <= Math.min(index + AHEAD, this.count - 1); key++) this.entry(key)
    this.fetchMore()
    return this.entry(index).promise
  }

  close(): void {
    this.closed = true
    for (const entry of this.entries.values()) {
      entry.bitmap?.close()
      entry.resolve(null)
    }
    this.entries.clear()
  }

  private entry(index: number): Entry {
    let entry = this.entries.get(index)
    if (!entry) {
      let resolve: Entry['resolve'] = () => {}
      let reject: Entry['reject'] = () => {}
      const promise = new Promise<Bitmap>((done, failed) => {
        resolve = done
        reject = failed
      })
      promise.catch(() => {}) // a failure ahead only matters once the picture is asked for
      entry = { promise, resolve, reject, started: false, bitmap: null }
      this.entries.set(index, entry)
    }
    return entry
  }

  private fetchMore(): void {
    for (let key = this.at; key < this.count && this.loading < PARALLEL && !this.closed; key++) {
      const entry = this.entries.get(key)
      if (!entry) return
      if (!entry.started) {
        entry.started = true
        void this.load(key, entry)
      }
    }
  }

  private async load(index: number, entry: Entry): Promise<void> {
    this.loading++
    try {
      const bitmap = await this.fetch(this.numbers[index]!)
      if (this.entries.get(index) === entry) entry.bitmap = bitmap
      else bitmap?.close()
      entry.resolve(bitmap)
    } catch (error) {
      if (this.entries.get(index) === entry) this.entries.delete(index) // to try again
      entry.reject(error)
    } finally {
      this.loading--
      this.fetchMore()
    }
  }

  private async fetch(number: number): Promise<Bitmap> {
    let blob: Blob
    try {
      blob = await this.download(number)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
    // a broken file: one picture less is no reason to give up
    return createImageBitmap(blob).catch(() => null)
  }

  private async download(number: number): Promise<Blob> {
    for (let attempt = 0; ; attempt++) {
      try {
        const result = await api.GET('/api/timelapses/{timelapse_id}/pictures/{number}', {
          params: { path: { timelapse_id: this.timelapse, number } },
          parseAs: 'blob',
        })
        return unwrap<Blob>(result)
      } catch (error) {
        const wait = RETRY_AFTER_MS[attempt]
        if (!(error instanceof OfflineError) || wait === undefined || this.closed) throw error
        await new Promise((resolve) => setTimeout(resolve, wait))
      }
    }
  }
}

/** Paints `bitmap` over the whole canvas, with `label` in the corner. */
export function paint(canvas: HTMLCanvasElement, bitmap: ImageBitmap, label: string | null): void {
  const { width, height } = canvas
  const context = canvas.getContext('2d')
  if (!context) return
  // another picture size since the camera was changed: whole picture, black around it
  const scale = Math.min(width / bitmap.width, height / bitmap.height)
  const w = bitmap.width * scale
  const h = bitmap.height * scale
  context.fillStyle = '#000'
  context.fillRect(0, 0, width, height)
  context.drawImage(bitmap, (width - w) / 2, (height - h) / 2, w, h)
  if (!label) return
  const size = Math.round(height * 0.045)
  context.font = `600 ${size}px 'Archivo Variable', system-ui, sans-serif`
  context.textBaseline = 'middle'
  const box = { w: context.measureText(label).width + size * 1.2, h: size * 1.8 }
  const [x, y] = [size * 0.8, height - size * 0.8 - box.h]
  context.fillStyle = 'rgb(10 16 16 / 62%)'
  context.beginPath()
  context.roundRect(x, y, box.w, box.h, size * 0.4)
  context.fill()
  context.fillStyle = '#fff'
  context.fillText(label, x + size * 0.6, y + box.h / 2 + size * 0.06)
}

/** Gives the canvas the size of the picture; video needs even numbers. */
export function fit(canvas: HTMLCanvasElement, bitmap: ImageBitmap): void {
  canvas.width = Math.max(2, bitmap.width & ~1)
  canvas.height = Math.max(2, bitmap.height & ~1)
}
