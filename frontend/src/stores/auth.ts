// SPDX-License-Identifier: GPL-3.0-only
/**
 * Is a password set, who is logged in here (step 3.1 of the API) and what their role allows
 * (0.6.0). The service checks the role at every request itself; here it only decides what
 * the pages offer.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type Account = components['schemas']['Account']
export type Role = components['schemas']['Role']

/** From the one who only watches to the one who may do everything. */
export const ROLES = ['viewer', 'user', 'admin'] as const satisfies readonly Role[]

export const useAuthStore = defineStore('auth', () => {
  /** `null` until the service has answered. */
  const passwordSet = ref<boolean | null>(null)
  /** The login asks for the user name too: there is more than one user. */
  const nameNeeded = ref(false)
  const loggedIn = ref(false)
  const user = shallowRef<Account | null>(null)
  /** The user is logging out and on the way to the login (useLogout). */
  const leaving = ref(false)
  /** A backup is being restored: everyone has to log in again after it. */
  const restoring = ref(false)
  const known = computed(() => passwordSet.value !== null)

  /** Whether the role of the user is at least `needed`. */
  function may(needed: Role): boolean {
    return user.value !== null && ROLES.indexOf(user.value.role) >= ROLES.indexOf(needed)
  }
  /** Setpoints, control, programs, light, timelapse. */
  const mayOperate = computed(() => may('user'))
  /** Everything, also the system, the hardware, the notifications and the users. */
  const isAdmin = computed(() => may('admin'))

  async function refresh(): Promise<void> {
    const state = unwrap(await api.GET('/api/auth'))
    passwordSet.value = state.password_set
    nameNeeded.value = state.name_needed
    loggedIn.value = state.logged_in
    user.value = state.user
  }

  /** The first start: set the password of the first admin and log in. */
  async function setup(password: string): Promise<void> {
    unwrap(await api.POST('/api/auth/setup', { body: { password } }))
    await refresh()
  }

  /** `name` only if {@link nameNeeded}. */
  async function login(password: string, name?: string): Promise<void> {
    unwrap(await api.POST('/api/auth/login', { body: name ? { name, password } : { password } }))
    restoring.value = false
    await refresh()
  }

  async function logout(): Promise<void> {
    try {
      unwrap(await api.POST('/api/auth/logout'))
    } finally {
      sessionLost()
    }
  }

  /** The service said 401: the session has run out or was ended elsewhere. */
  function sessionLost(): void {
    loggedIn.value = false
    user.value = null
  }

  /** The live connection told a new name or role. */
  function accountChanged(account: Account): void {
    if (loggedIn.value) user.value = account
  }

  return {
    passwordSet,
    nameNeeded,
    loggedIn,
    user,
    leaving,
    restoring,
    known,
    may,
    mayOperate,
    isAdmin,
    refresh,
    setup,
    login,
    logout,
    sessionLost,
    accountChanged,
  }
})
