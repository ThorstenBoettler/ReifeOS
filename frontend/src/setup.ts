// SPDX-License-Identifier: GPL-3.0-only
/** When the setup assistant goes on (step 5.1). */
import { api, unwrap } from '@/api/client'
import { HOTSPOT_ADDRESS } from '@/components/system/network'
import { useAuthStore } from '@/stores/auth'

/**
 * An admin on the open hotspot of the first start: there the assistant brings the Pi into
 * a WLAN. Only asks the Pi when the page comes from the hotspot address, or with
 * ``anywhere`` (right after the first password, wherever the page was opened).
 */
export async function setupPending(anywhere = false): Promise<boolean> {
  if (!useAuthStore().isAdmin) return false
  if (!anywhere && window.location.hostname !== HOTSPOT_ADDRESS) return false
  try {
    const { hotspot } = unwrap(await api.GET('/api/system/network'))
    return hotspot.active && hotspot.open
  } catch {
    return false // no helper, e.g. on a PC
  }
}
