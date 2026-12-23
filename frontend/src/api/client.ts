// SPDX-License-Identifier: GPL-3.0-only
/**
 * The client for the service's API, typed from its OpenAPI description (`npm run api`).
 *
 * The session is a cookie that the browser sends by itself; the API answers 401 when it
 * has run out, and then whoever listens with `onSessionLost` sends the user to the login.
 */
import createClient from 'openapi-fetch'

import type { paths } from './schema'

/** A failed request, with the reason as the service gives it (in German). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

/** The request did not reach the service at all. */
export class OfflineError extends Error {
  constructor() {
    super('offline')
    this.name = 'OfflineError'
  }
}

type Listener = () => void
let sessionLost: Listener = () => {}
let forbidden: Listener = () => {}

/** Called when a request answers 401 although the user was logged in. */
export function onSessionLost(listener: Listener): void {
  sessionLost = listener
}

/** Called when the role of the user was not enough: it has probably just changed. */
export function onForbidden(listener: Listener): void {
  forbidden = listener
}

/** The session ended outside a request: the live connection was closed for it. */
export function reportSessionLost(): void {
  sessionLost()
}

export const api = createClient<paths>({
  baseUrl: '',
  // looked up at every call, so the tests can stand in for the network
  fetch: (request) => globalThis.fetch(request),
})

api.use({
  onResponse({ request, response }) {
    if (response.status === 401 && !request.url.includes('/api/auth/login')) sessionLost()
    // 403 there: the current password was wrong
    if (response.status === 403 && !request.url.includes('/api/auth/password')) forbidden()
  },
  onError() {
    return new OfflineError()
  },
})

interface ValidationProblem {
  loc?: unknown[]
  msg?: string
}

/** The reason from `{"detail": ...}`: a text, or FastAPI's list of problems. */
export function errorMessage(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return (
      (detail as ValidationProblem[])
        // pydantic puts "Value error, " before the service's own (German) texts
        .map((problem) => problem.msg?.replace(/^Value error, /, ''))
        .filter(Boolean)
        .join(' ')
    )
  }
  return `HTTP ${status}`
}

/** The data of an answer, or an {@link ApiError} with the service's reason. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(result.response.status, errorMessage(result.error, result.response.status))
  }
  return result.data as T
}
