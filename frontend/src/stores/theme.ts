// SPDX-License-Identifier: GPL-3.0-only
/** Light, dark or as the device is set: the switch in the navigation. */
import { defineStore } from 'pinia'
import { computed, ref, watchEffect } from 'vue'

export const THEMES = ['light', 'dark', 'system'] as const
export type Theme = (typeof THEMES)[number]

/** The same key as public/theme.js, which applies the choice before the app has loaded. */
export const STORED_THEME = 'reifeos.theme'
const DARK = '(prefers-color-scheme: dark)'

export function isTheme(value: unknown): value is Theme {
  return THEMES.some((theme) => theme === value)
}

export const useThemeStore = defineStore('theme', () => {
  const choice = ref<Theme>(storedChoice())
  const media = matchMedia(DARK)
  const deviceDark = ref(media.matches)
  media.addEventListener('change', (event) => (deviceDark.value = event.matches))
  const dark = computed(
    () => choice.value === 'dark' || (choice.value === 'system' && deviceDark.value),
  )

  watchEffect(() => {
    const root = document.documentElement
    root.dataset.theme = dark.value ? 'dark' : 'light'
    // the colour of the browser bar on the phone
    const bar = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')
    if (bar) bar.content = getComputedStyle(root).getPropertyValue('--bg').trim() || bar.content
  })

  function choose(theme: Theme): void {
    choice.value = theme
    try {
      if (theme === 'system') localStorage.removeItem(STORED_THEME)
      else localStorage.setItem(STORED_THEME, theme)
    } catch {
      // not kept in private mode; this page still switches
    }
  }

  return { choice, dark, choose }
})

function storedChoice(): Theme {
  try {
    const stored = localStorage.getItem(STORED_THEME)
    if (isTheme(stored)) return stored
  } catch {
    // private mode of some browsers
  }
  return 'system'
}
