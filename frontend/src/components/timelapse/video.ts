// SPDX-License-Identifier: GPL-3.0-only
/**
 * Makes the video of a timelapse, here in the browser: the Pi only hands out the pictures,
 * so its control has the processor for itself.
 *
 * Over HTTPS (and on this computer itself) browsers have a video encoder, WebCodecs; the
 * file is put together by Mediabunny. That is as fast as the pictures arrive. Over plain
 * HTTP browsers hide the encoder, but they can record a canvas while it plays: the video
 * then takes as long to make as it runs.
 */
import { fit, paint, type Frames } from './frames'
import { END_HOLD_S } from './timelapse'

export type Method = 'encode' | 'record'

export interface Film {
  frames: Frames
  /** Pictures a second. */
  speed: number
  /** The text in the picture at `index`, null for none. */
  label: (index: number) => string | null
  signal: AbortSignal
  /** Called after every picture with how much is done, 0 to 1. */
  progress: (done: number) => void
}

export interface Video {
  blob: Blob
  extension: 'mp4' | 'webm'
}

/** The first type the browser can record; H.264 in MP4 plays everywhere. */
const RECORDINGS = [
  'video/mp4;codecs=avc1.42E01F',
  'video/mp4',
  'video/webm;codecs=vp9',
  'video/webm;codecs=vp8',
  'video/webm',
] as const

/** Enough for a picture that changes completely every time, as in a timelapse. */
const BITS_PER_PIXEL = 0.4

/** How this browser can make a video here; null if it can't. */
export function method(): Method | null {
  if (typeof VideoEncoder !== 'undefined') return 'encode'
  const canvas = typeof HTMLCanvasElement !== 'undefined' && 'captureStream' in canvasPrototype()
  if (canvas && typeof MediaRecorder !== 'undefined' && recording()) return 'record'
  return null
}

const canvasPrototype = (): object => HTMLCanvasElement.prototype

function recording(): string | undefined {
  return RECORDINGS.find((type) => MediaRecorder.isTypeSupported(type))
}

/** The video, or an error; an `AbortError` if `film.signal` said so. */
export async function makeVideo(film: Film): Promise<Video> {
  // the text in the picture needs the font of the interface
  await document.fonts?.load?.("600 20px 'Archivo Variable'").catch(() => {})
  const canvas = document.createElement('canvas')
  await begin(film, canvas)
  const bitrate = Math.round(canvas.width * canvas.height * film.speed * BITS_PER_PIXEL)
  return (await encode(film, canvas, bitrate)) ?? record(film, canvas, bitrate)
}

/** Gives the canvas the size of the first picture and paints it. */
async function begin(film: Film, canvas: HTMLCanvasElement): Promise<void> {
  for (let index = 0; index < film.frames.count; index++) {
    const bitmap = await film.frames.get(index)
    film.signal.throwIfAborted()
    if (!bitmap) continue
    fit(canvas, bitmap)
    paint(canvas, bitmap, film.label(index))
    return
  }
  throw new Error('no picture')
}

/** With WebCodecs; null if the browser has no encoder for any codec we want. */
async function encode(
  film: Film,
  canvas: HTMLCanvasElement,
  bitrate: number,
): Promise<Video | null> {
  if (typeof VideoEncoder === 'undefined') return null
  const { BufferTarget, CanvasSource, getFirstEncodableVideoCodec, Mp4OutputFormat, Output } =
    await import('mediabunny')
  const { width, height } = canvas
  const codec = await getFirstEncodableVideoCodec(['avc', 'vp9', 'av1'], { width, height, bitrate })
  if (!codec) return null
  const target = new BufferTarget()
  const output = new Output({ format: new Mp4OutputFormat({ fastStart: 'in-memory' }), target })
  const source = new CanvasSource(canvas, { codec, bitrate, keyFrameInterval: 1 })
  output.addVideoTrack(source, { frameRate: film.speed })
  await output.start()
  try {
    const { frames, speed } = film
    const add = (frame: number) => source.add(frame / speed, 1 / speed)
    let frame = 0
    for (let index = 0; index < frames.count; index++) {
      const bitmap = await frames.get(index)
      film.signal.throwIfAborted()
      if (bitmap) {
        paint(canvas, bitmap, film.label(index))
        await add(frame++)
      }
      film.progress((index + 1) / frames.count)
    }
    for (let hold = Math.round(END_HOLD_S * speed); hold > 0; hold--) await add(frame++)
    await output.finalize()
  } catch (error) {
    await output.cancel().catch(() => {})
    throw error
  }
  return { blob: new Blob([target.buffer!], { type: 'video/mp4' }), extension: 'mp4' }
}

/** Plays the pictures on the canvas and records that. */
async function record(film: Film, canvas: HTMLCanvasElement, bitrate: number): Promise<Video> {
  const type = recording()
  if (!type) throw new Error('no video encoder')
  const { frames, speed, signal } = film
  // without a rate of its own: a picture is captured when it is painted, so none is missed
  const recorder = new MediaRecorder(canvas.captureStream(), {
    mimeType: type,
    videoBitsPerSecond: bitrate,
  })
  const parts: Blob[] = []
  recorder.addEventListener('dataavailable', (event) => parts.push(event.data))
  const stopped = new Promise<void>((resolve, reject) => {
    recorder.addEventListener('stop', () => resolve())
    recorder.addEventListener('error', () => reject(new Error('recording failed')))
  })
  stopped.catch(() => {})

  const step = 1000 / speed
  /** When the picture that is shown has been there long enough. */
  let due = 0

  /** Waits without recording the wait: for a late picture, or while the page is hidden. */
  async function pausing<T>(wait: Promise<T>): Promise<T> {
    if (recorder.state === 'recording') recorder.pause()
    try {
      return await wait
    } finally {
      if (recorder.state === 'paused') recorder.resume()
      due = performance.now()
    }
  }

  /** Leaves what was painted there for as long as every picture is there. */
  async function expose(): Promise<void> {
    // a timer that was late is made up for, but never at the cost of a whole picture
    due = Math.max(due + step, performance.now() + step / 2)
    await sleep(due - performance.now())
  }

  try {
    recorder.start(1000)
    due = performance.now()
    for (let index = 0; index < frames.count; index++) {
      const late = Symbol()
      const next = frames.get(index)
      const quick = await Promise.race([next, sleep(step).then(() => late)])
      const bitmap = quick === late ? await pausing(next) : (quick as ImageBitmap | null)
      // browsers slow a hidden page down to one step a second
      if (document.hidden) await pausing(visible(signal))
      signal.throwIfAborted()
      if (bitmap) {
        paint(canvas, bitmap, film.label(index))
        await expose()
      }
      film.progress((index + 1) / frames.count)
    }
    // painted over itself again and again: a canvas nobody paints on is not recorded
    for (let hold = Math.round(END_HOLD_S * speed); hold > 0; hold--) {
      signal.throwIfAborted()
      canvas.getContext('2d')?.drawImage(canvas, 0, 0)
      await expose()
    }
    recorder.stop()
    await stopped
  } finally {
    if (recorder.state !== 'inactive') recorder.stop()
    for (const track of recorder.stream.getTracks()) track.stop()
  }
  const mp4 = type.startsWith('video/mp4')
  return {
    blob: new Blob(parts, { type: mp4 ? 'video/mp4' : 'video/webm' }),
    extension: mp4 ? 'mp4' : 'webm',
  }
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, Math.max(0, ms)))

function visible(signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const check = () => {
      if (document.hidden && !signal.aborted) return
      document.removeEventListener('visibilitychange', check)
      signal.removeEventListener('abort', check)
      resolve()
    }
    document.addEventListener('visibilitychange', check)
    signal.addEventListener('abort', check)
  })
}
