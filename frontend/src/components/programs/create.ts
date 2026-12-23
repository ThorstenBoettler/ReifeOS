// SPDX-License-Identifier: GPL-3.0-only
import { api, ApiError, unwrap } from '@/api/client'

import { NAME_MAX } from './json'
import type { Program, ProgramDraft } from './phases'

const TRIES = 20

/**
 * Stores a new program under the first name that is free: its own with `ending(1)`, then
 * with `ending(2)` and so on. A long name is cut so that the ending fits.
 */
export async function createProgram(
  draft: ProgramDraft,
  ending: (n: number) => string,
): Promise<Program> {
  for (let n = 1; ; n++) {
    const end = ending(n)
    const name = draft.name.slice(0, NAME_MAX - end.length) + end
    try {
      return unwrap(await api.POST('/api/programs', { body: { ...draft, name } }))
    } catch (error) {
      const taken = error instanceof ApiError && error.status === 409
      if (!taken || n >= TRIES) throw error
    }
  }
}
