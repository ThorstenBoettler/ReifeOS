// SPDX-License-Identifier: GPL-3.0-only
/** Is a password set, is this browser logged in (step 3.1 of the API). */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, unwrap } from '@/api/client'

export const useAuthStore = defineStore('auth', () => {
  /** `null` until the service has answered. */
  const passwordSet = ref<boolean | null>(null)
  const loggedIn = ref(false)
  const known = computed(() => passwordSet.value !== null)

  async function refresh(): Promise<void> {
    const state = unwrap(await api.GET('/api/auth'))
    passwordSet.value = state.password_set
    loggedIn.value = state.logged_in
  }

  /** The first start: set the password and log in. */
  async function setup(password: string): Promise<void> {
    unwrap(await api.POST('/api/auth/setup', { body: { password } }))
    passwordSet.value = true
    loggedIn.value = true
  }

  async function login(password: string): Promise<void> {
    unwrap(await api.POST('/api/auth/login', { body: { password } }))
    passwordSet.value = true
    loggedIn.value = true
  }

  async function logout(): Promise<void> {
    try {
      unwrap(await api.POST('/api/auth/logout'))
    } finally {
      loggedIn.value = false
    }
  }

  /** The service said 401: the session has run out or was ended elsewhere. */
  function sessionLost(): void {
    loggedIn.value = false
  }

  return { passwordSet, loggedIn, known, refresh, setup, login, logout, sessionLost }
})
