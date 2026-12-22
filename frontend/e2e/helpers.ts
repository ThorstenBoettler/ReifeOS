// SPDX-License-Identifier: GPL-3.0-only
import type { Page } from '@playwright/test'

/** Set by the first test in login.spec.ts. */
export const PASSWORD = 'Schinken123'

/**
 * Everything the browser complains about, a broken rule of the CSP included; not the
 * answers with an error that a test asks for on purpose (wrong password, too short).
 */
export function complaints(page: Page): string[] {
  const found: string[] = []
  page.on('console', (message) => {
    const text = message.text()
    if (message.type() === 'error' && !text.startsWith('Failed to load resource:')) found.push(text)
  })
  page.on('pageerror', (error) => found.push(error.message))
  return found
}
