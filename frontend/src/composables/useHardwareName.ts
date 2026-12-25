// SPDX-License-Identifier: GPL-3.0-only
import { computed, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { useSystemStore } from '@/stores/system'

/** "Simulator", "Raspberry Pi" or "Demo-Modus"; empty until the service has answered. */
export function useHardwareName(): ComputedRef<string> {
  const system = useSystemStore()
  const { t } = useI18n()
  return computed(() => {
    if (system.demo) return t('system.demo')
    const kind = system.info?.hardware
    if (kind === 'simulator') return t('system.simulator')
    if (kind === 'raspberry_pi') return t('system.raspberryPi')
    return kind ?? ''
  })
}
