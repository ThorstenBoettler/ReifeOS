// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { ApiError, OfflineError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { fakeApi, loggedInAs, NO_PASSWORD, offline } from '@/testing/fakeApi'

describe('auth store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('asks the service once it is needed', async () => {
    fakeApi({ 'GET /api/auth': NO_PASSWORD })
    const auth = useAuthStore()
    expect(auth.known).toBe(false)
    await auth.refresh()
    expect(auth.known).toBe(true)
    expect(auth.passwordSet).toBe(false)
    expect(auth.loggedIn).toBe(false)
    expect(auth.user).toBeNull()
  })

  it('sets the password on the first start', async () => {
    const { calls } = fakeApi({
      'POST /api/auth/setup': [204],
      'GET /api/auth': loggedInAs('admin'),
    })
    const auth = useAuthStore()
    await auth.setup('Schinken123')
    expect(calls[0]).toEqual({
      method: 'POST',
      path: '/api/auth/setup',
      body: { password: 'Schinken123' },
    })
    expect(auth.passwordSet).toBe(true)
    expect(auth.loggedIn).toBe(true)
    expect(auth.isAdmin).toBe(true)
  })

  it('logs in and out, with the name where there are several', async () => {
    const { calls } = fakeApi({
      'POST /api/auth/login': [204],
      'POST /api/auth/logout': [204],
      'GET /api/auth': loggedInAs('user', 'Anna'),
    })
    const auth = useAuthStore()
    await auth.login('Schinken123')
    expect(calls[0]?.body).toEqual({ password: 'Schinken123' })
    await auth.login('Schinken123', 'Anna')
    expect(calls[2]?.body).toEqual({ name: 'Anna', password: 'Schinken123' })
    expect(auth.loggedIn).toBe(true)
    expect(auth.user?.name).toBe('Anna')
    await auth.logout()
    expect(auth.loggedIn).toBe(false)
    expect(auth.mayOperate).toBe(false)
  })

  it('knows what each role may do', async () => {
    const auth = useAuthStore()
    expect(auth.may('viewer')).toBe(false) // nobody yet
    for (const [role, operate, admin] of [
      ['viewer', false, false],
      ['user', true, false],
      ['admin', true, true],
    ] as const) {
      fakeApi({ 'GET /api/auth': loggedInAs(role) })
      await auth.refresh()
      expect([auth.may('viewer'), auth.mayOperate, auth.isAdmin]).toEqual([true, operate, admin])
    }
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
    fakeApi({ 'POST /api/auth/login': [204], 'GET /api/auth': loggedInAs('admin') })
    const auth = useAuthStore()
    await auth.login('Schinken123')
    offline()
    await expect(auth.logout()).rejects.toBeInstanceOf(OfflineError)
    expect(auth.loggedIn).toBe(false)
    expect(auth.user).toBeNull()
  })
})
