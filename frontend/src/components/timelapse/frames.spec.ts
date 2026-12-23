// SPDX-License-Identifier: GPL-3.0-only
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { OfflineError } from '@/api/client'

import { Frames } from './frames'

const settle = () => new Promise((resolve) => setTimeout(resolve))

/** Which picture a decoded one is: the test's pictures hold nothing but their number. */
interface FakeBitmap {
  number: number
  close: ReturnType<typeof vi.fn>
}

let asked: number[]
let answers: Map<number, () => void>
let bitmaps: FakeBitmap[]
/** Pictures that do not answer until the test says so. */
let held: Set<number>
let status: Map<number, number>
let failures: number

beforeEach(() => {
  asked = []
  answers = new Map()
  bitmaps = []
  held = new Set()
  status = new Map()
  failures = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      const number = Number(new URL(request.url).pathname.split('/').at(-1))
      asked.push(number)
      if (held.has(number)) await new Promise<void>((resolve) => answers.set(number, resolve))
      if (failures > 0) {
        failures--
        throw new TypeError('Failed to fetch')
      }
      const code = status.get(number) ?? 200
      if (code !== 200) return new Response(JSON.stringify({ detail: 'Nein.' }), { status: code })
      return new Response(new Blob([String(number)], { type: 'image/jpeg' }))
    }),
  )
  vi.stubGlobal(
    'createImageBitmap',
    vi.fn(async (blob: Blob) => {
      const text = await blob.text()
      if (text === '3') throw new DOMException('broken', 'InvalidStateError')
      const bitmap = { number: Number(text), close: vi.fn() }
      bitmaps.push(bitmap)
      return bitmap
    }),
  )
})

afterEach(() => vi.useRealTimers())

const numbers = (count: number) => Array.from({ length: count }, (_, index) => index + 1)
const numberOf = async (picture: Promise<ImageBitmap | null>) =>
  ((await picture) as unknown as FakeBitmap | null)?.number ?? null

describe('the pictures of a timelapse', () => {
  it('fetches a few ahead, three at a time, and lets go of those behind', async () => {
    held = new Set(numbers(40))
    const frames = new Frames(7, numbers(40))
    const first = frames.get(0)
    await settle()
    expect(asked).toEqual([1, 2, 3])
    held.clear()
    for (const answer of answers.values()) answer()
    expect(await numberOf(first)).toBe(1)
    await vi.waitFor(() => expect(asked).toHaveLength(13))

    expect(await numberOf(frames.get(5))).toBe(6)
    const closed = bitmaps.filter((bitmap) => bitmap.close.mock.calls.length)
    expect(closed.map((bitmap) => bitmap.number).sort()).toEqual([1, 2, 4])
    await vi.waitFor(() => expect(asked).toHaveLength(18))

    frames.close()
    expect(bitmaps.every((bitmap) => bitmap.close.mock.calls.length === 1)).toBe(true)
  })

  it('goes back to one it had let go of', async () => {
    const frames = new Frames(7, numbers(30))
    await frames.get(20)
    expect(await numberOf(frames.get(1))).toBe(2)
    frames.close()
  })

  it('leaves out a picture that is gone or broken', async () => {
    status.set(2, 404)
    const frames = new Frames(7, numbers(5))
    expect(await frames.get(1)).toBeNull()
    expect(await frames.get(2)).toBeNull()
    expect(await numberOf(frames.get(3))).toBe(4)
    frames.close()
  })

  it('gets over a gap in the network, but not over a long one', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    failures = 2
    const frames = new Frames(7, [9])
    const picture = frames.get(0)
    await vi.advanceTimersByTimeAsync(2_500)
    expect(await numberOf(picture)).toBe(9)
    frames.close()

    failures = 99
    const gone = new Frames(7, [9])
    const failed = expect(gone.get(0)).rejects.toBeInstanceOf(OfflineError)
    await vi.advanceTimersByTimeAsync(2_500)
    await failed
    // asked for again once the network is back
    failures = 0
    expect(await numberOf(gone.get(0))).toBe(9)
    gone.close()
  })

  it('says what the service said if it refuses', async () => {
    status.set(1, 401)
    const frames = new Frames(7, [1])
    await expect(frames.get(0)).rejects.toThrow('Nein.')
    frames.close()
  })
})
