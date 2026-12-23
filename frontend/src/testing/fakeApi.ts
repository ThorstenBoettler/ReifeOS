// SPDX-License-Identifier: GPL-3.0-only
/** A stand-in for the service in unit tests: answers by method and path. */
import { vi } from 'vitest'

import type { components } from '@/api/schema'

export type Answer = [status: number, body?: unknown]
/** May answer later, e.g. to let another request overtake this one. */
export type Handler = (request: Request, body: unknown) => Answer | Promise<Answer>
export interface Call {
  method: string
  path: string
  /** The query parameters as strings, if there are any. */
  query?: Record<string, string>
  body: unknown
}

type AuthState = components['schemas']['AuthState']

/** Answers of `GET /api/auth`: someone of this role is logged in, nobody, or no user yet. */
export function loggedInAs(role: components['schemas']['Role'], name = 'admin'): Answer {
  const state: AuthState = {
    password_set: true,
    name_needed: false,
    logged_in: true,
    user: { id: 1, name, role },
  }
  return [200, state]
}
export const LOGGED_OUT: Answer = [
  200,
  { password_set: true, name_needed: false, logged_in: false, user: null } satisfies AuthState,
]
export const NO_PASSWORD: Answer = [
  200,
  { password_set: false, name_needed: false, logged_in: false, user: null } satisfies AuthState,
]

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
    const [status, answer] = typeof route === 'function' ? await route(request, body) : route
    if (status === 204) return new Response(null, { status })
    if (answer instanceof Response) return answer
    if (answer instanceof Blob) {
      return new Response(answer, { status, headers: { 'content-type': answer.type } })
    }
    return json(status, answer)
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
