// SPDX-License-Identifier: GPL-3.0-only
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { STORED_THEME, useThemeStore } from '@/stores/theme'

/** The device's setting, which a test can change while the page is open. */
function device(dark: boolean) {
  const listeners: ((event: { matches: boolean }) => void)[] = []
  const media = {
    matches: dark,
    addEventListener: (_: string, listener: (event: { matches: boolean }) => void) =>
      listeners.push(listener),
  }
  vi.stubGlobal('matchMedia', () => media)
  return {
    set(matches: boolean) {
      media.matches = matches
      for (const listener of listeners) listener({ matches })
    },
  }
}

const shown = () => document.documentElement.dataset.theme

describe('theme', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('follows the device until a choice is made', async () => {
    const settings = device(true)
    const theme = useThemeStore()
    expect(theme.choice).toBe('system')
    expect(shown()).toBe('dark')
    settings.set(false)
    await nextTick()
    expect(shown()).toBe('light')
  })

  it('keeps a choice for the next visit, and forgets it for "Automatisch"', async () => {
    const settings = device(false)
    useThemeStore().choose('dark')
    await nextTick()
    expect(shown()).toBe('dark')
    expect(localStorage.getItem(STORED_THEME)).toBe('dark')
    settings.set(false)
    await nextTick()
    expect(shown()).toBe('dark')

    setActivePinia(createPinia())
    const again = useThemeStore()
    expect(again.choice).toBe('dark')
    again.choose('system')
    await nextTick()
    expect(shown()).toBe('light')
    expect(localStorage.getItem(STORED_THEME)).toBeNull()
  })

  it('takes something unknown in the storage as "Automatisch"', () => {
    device(false)
    localStorage.setItem(STORED_THEME, 'purple')
    expect(useThemeStore().choice).toBe('system')
    expect(shown()).toBe('light')
  })
})
