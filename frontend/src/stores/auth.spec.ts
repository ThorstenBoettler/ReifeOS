// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { ApiError, OfflineError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { fakeApi, offline } from '@/testing/fakeApi'

describe('auth store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('asks the service once it is needed', async () => {
    fakeApi({ 'GET /api/auth': [200, { password_set: false, logged_in: false }] })
    const auth = useAuthStore()
    expect(auth.known).toBe(false)
    await auth.refresh()
    expect(auth.known).toBe(true)
    expect(auth.passwordSet).toBe(false)
    expect(auth.loggedIn).toBe(false)
  })

  it('sets the password on the first start', async () => {
    const { calls } = fakeApi({ 'POST /api/auth/setup': [204] })
    const auth = useAuthStore()
    await auth.setup('Schinken123')
    expect(calls).toEqual([
      { method: 'POST', path: '/api/auth/setup', body: { password: 'Schinken123' } },
    ])
    expect(auth.passwordSet).toBe(true)
    expect(auth.loggedIn).toBe(true)
  })

  it('logs in and out', async () => {
    fakeApi({ 'POST /api/auth/login': [204], 'POST /api/auth/logout': [204] })
    const auth = useAuthStore()
    await auth.login('Schinken123')
    expect(auth.loggedIn).toBe(true)
    await auth.logout()
    expect(auth.loggedIn).toBe(false)
  })

  it('passes on the reason of the service', async () => {
    fakeApi({
      'POST /api/auth/login': [401, { detail: 'Das Passwort ist falsch.' }],
      'POST /api/auth/setup': [
        422,
        { detail: [{ loc: ['body', 'password'], msg: 'Feld fehlt.', type: 'missing' }] },
      ],
    })
    const auth = useAuthStore()
    await expect(auth.login('falsch')).rejects.toEqual(
      new ApiError(401, 'Das Passwort ist falsch.'),
    )
    await expect(auth.setup('')).rejects.toThrow('Feld fehlt.')
    expect(auth.loggedIn).toBe(false)
  })

  it('is logged out even when the service is gone', async () => {
    fakeApi({ 'POST /api/auth/login': [204] })
    const auth = useAuthStore()
    await auth.login('Schinken123')
    offline()
    await expect(auth.logout()).rejects.toBeInstanceOf(OfflineError)
    expect(auth.loggedIn).toBe(false)
  })
})
