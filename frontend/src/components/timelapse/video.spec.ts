// SPDX-License-Identifier: GPL-3.0-only
/** How the video is made; that it really plays is tested in the browser (e2e/timelapse.spec.ts). */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Frames } from './frames'
import { makeVideo, method, type Film } from './video'

/** What happened to the canvas and the recorder, in order. */
let log: string[]
let types: string[]

class FakeRecorder extends EventTarget {
  static isTypeSupported = (type: string) => types.includes(type)
  state: 'inactive' | 'recording' | 'paused' = 'inactive'

  constructor(
    readonly stream: MediaStream,
    readonly options: MediaRecorderOptions,
  ) {
    super()
    log.push(`new ${options.mimeType}`)
  }

  private to(state: FakeRecorder['state'], name: string): void {
    this.state = state
    log.push(name)
  }
  start = () => this.to('recording', 'start')
  pause = () => this.to('paused', 'pause')
  resume = () => this.to('recording', 'resume')
  stop = () => {
    this.to('inactive', 'stop')
    const data = Object.assign(new Event('dataavailable'), { data: new Blob(['film']) })
    this.dispatchEvent(data)
    this.dispatchEvent(new Event('stop'))
  }
}

const track = { stop: vi.fn() }

beforeEach(() => {
  vi.useFakeTimers()
  log = []
  types = ['video/webm;codecs=vp9', 'video/webm']
  track.stop.mockClear()
  vi.stubGlobal('VideoEncoder', undefined)
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  const context = new Proxy(
    {},
    {
      get: (_target, name) => {
        if (name === 'measureText') return () => ({ width: 100 })
        if (name === 'fillText') return (text: string) => log.push(`text ${text}`)
        if (name !== 'drawImage') return () => {}
        return (what: { number?: number }) =>
          log.push(what instanceof HTMLCanvasElement ? 'hold' : `picture ${what.number}`)
      },
      set: () => true,
    },
  )
  Object.assign(HTMLCanvasElement.prototype, {
    getContext: () => context,
    captureStream: () => ({ getTracks: () => [track] }),
  })
})

afterEach(() => {
  vi.useRealTimers()
  // @ts-expect-error happy-dom has none, the test put it there
  delete HTMLCanvasElement.prototype.captureStream
})

function film(pictures: (number | null)[], changes: Partial<Film> = {}): Film {
  const bitmap = (number: number | null) => number && { number, width: 641, height: 480 }
  const frames = {
    count: pictures.length,
    get: (index: number) => Promise.resolve(bitmap(pictures[index]!)),
  } as unknown as Frames
  return {
    frames,
    speed: 10,
    label: () => null,
    signal: new AbortController().signal,
    progress: () => {},
    ...changes,
  }
}

describe('how a video can be made', () => {
  it('prefers the encoder, which browsers only show over HTTPS', () => {
    expect(method()).toBe('record')
    vi.stubGlobal('VideoEncoder', class {})
    expect(method()).toBe('encode')
  })

  it('is not possible without both', () => {
    types = []
    expect(method()).toBeNull()
    vi.stubGlobal('MediaRecorder', undefined)
    expect(method()).toBeNull()
  })
})

describe('a video recorded while it plays', () => {
  it('shows every picture for the same time and holds the last one', async () => {
    const progress = vi.fn()
    const made = makeVideo(film([1, 2, null, 3], { progress, label: (index) => `Bild ${index}` }))
    await vi.advanceTimersByTimeAsync(299)
    expect(log).toEqual([
      ...['picture 1', 'text Bild 0'], // the canvas has something on it before it is recorded
      ...['new video/webm;codecs=vp9', 'start'],
      ...['picture 1', 'text Bild 0', 'picture 2', 'text Bild 1', 'picture 3', 'text Bild 3'],
    ])
    log = []
    await vi.advanceTimersByTimeAsync(1_501)
    expect(log).toEqual([...Array<string>(15).fill('hold'), 'stop'])
    const video = await made
    expect(video.extension).toBe('webm')
    expect(video.blob.type).toBe('video/webm')
    expect(video.blob.size).toBe(4)
    expect(progress.mock.calls.flat()).toEqual([0.25, 0.5, 0.75, 1])
    expect(track.stop).toHaveBeenCalledOnce()
  })

  it('is an MP4 where the browser can record one', async () => {
    types.push('video/mp4')
    const made = makeVideo(film([1]))
    await vi.runAllTimersAsync()
    expect((await made).extension).toBe('mp4')
  })

  it('does not record the wait for a late picture', async () => {
    const late = film([1, 2])
    let arrive = () => {}
    const get = late.frames.get.bind(late.frames)
    late.frames.get = (index) =>
      index === 0
        ? get(index)
        : new Promise((resolve) => {
            arrive = () => void get(index).then(resolve)
          })
    const made = makeVideo(late)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(log.at(-1)).toBe('pause')
    arrive()
    await vi.advanceTimersByTimeAsync(0)
    expect(log.slice(-2)).toEqual(['resume', 'picture 2'])
    // it is there as long as any other
    await vi.advanceTimersByTimeAsync(99)
    expect(log.at(-1)).toBe('picture 2')
    await vi.advanceTimersByTimeAsync(1)
    expect(log.at(-1)).toBe('hold')
    await vi.runAllTimersAsync()
    await made
  })

  it('stops when it is cancelled', async () => {
    const abort = new AbortController()
    const made = makeVideo(film([1, 2, 3], { signal: abort.signal }))
    const failed = expect(made).rejects.toMatchObject({ name: 'AbortError' })
    await vi.advanceTimersByTimeAsync(50)
    abort.abort()
    await vi.runAllTimersAsync()
    await failed
    expect(log.at(-1)).toBe('stop')
    expect(track.stop).toHaveBeenCalledOnce()
  })

  it('needs at least one picture', async () => {
    await expect(makeVideo(film([null, null]))).rejects.toThrow('no picture')
  })
})
