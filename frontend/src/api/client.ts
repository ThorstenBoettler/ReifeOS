// SPDX-License-Identifier: GPL-3.0-only
/**
 * The client for the service's API, typed from its OpenAPI description (`npm run api`).
 *
 * The session is a cookie that the browser sends by itself; the API answers 401 when it
 * has run out, and then whoever listens with `onSessionLost` sends the user to the login.
 */
import createClient from 'openapi-fetch'

import type { paths } from './schema'

/** A failed request, with the reason as the service gives it: in German and in English. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly english = message,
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

interface Failure {
  /** The reason in German, or FastAPI's list of the values that are not valid. */
  detail?: string | { msg?: string; msg_en?: string }[]
  detail_en?: string
}

/** The error for an answer that is none of the successful ones, from its JSON `body`. */
export function apiError(status: number, body: unknown): ApiError {
  const { detail, detail_en } = (body ?? {}) as Failure
  if (typeof detail === 'string') return new ApiError(status, detail, detail_en)
  if (!Array.isArray(detail)) return new ApiError(status, `HTTP ${status}`)
  const joined = (texts: (string | undefined)[]) => texts.filter(Boolean).join(' ')
  return new ApiError(
    status,
    // pydantic puts "Value error, " before the service's own texts
    joined(detail.map((problem) => problem.msg?.replace(/^Value error, /, ''))),
    joined(detail.map((problem) => problem.msg_en ?? problem.msg)),
  )
}

/** The data of an answer, or an {@link ApiError} with the service's reason. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw apiError(result.response.status, result.error)
  }
  return result.data as T
}
