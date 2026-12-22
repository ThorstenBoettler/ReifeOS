// SPDX-License-Identifier: GPL-3.0-only
/** A stand-in for the service in unit tests: answers by method and path. */
import { vi } from 'vitest'

export type Answer = [status: number, body?: unknown]
export type Handler = (request: Request, body: unknown) => Answer
export interface Call {
  method: string
  path: string
  /** The query parameters as strings, if there are any. */
  query?: Record<string, string>
  body: unknown
}

export function fakeApi(routes: Record<string, Handler | Answer>) {
  const calls: Call[] = []
  const fetch = vi.fn(async (request: Request): Promise<Response> => {
    const url = new URL(request.url)
    const path = url.pathname
    const text = await request.text()
    const body: unknown = text ? JSON.parse(text) : undefined
    const call: Call = { method: request.method, path, body }
    if (url.search) call.query = Object.fromEntries(url.searchParams)
    calls.push(call)
    const route = routes[`${request.method} ${path}`]
    if (route === undefined) return json(404, { detail: 'Not Found' })
    const [status, answer] = typeof route === 'function' ? route(request, body) : route
    return status === 204 ? new Response(null, { status }) : json(status, answer)
  })
  vi.stubGlobal('fetch', fetch)
  return { calls, fetch }
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

/** Unreachable: the network fails, as when the Pi is off. */
export function offline(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
  )
}
