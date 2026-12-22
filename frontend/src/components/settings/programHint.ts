// SPDX-License-Identifier: GPL-3.0-only
/**
 * What a running program means for changed setpoints (mockup 3): its next phase sets them
 * again, unless they are also saved in its current phase (`program_phase` of the PATCH).
 */
import { computed, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

export function useProgramHint(status: Ref<Status | null>) {
  const { t } = useI18n()
  const format = useFormat()

  const run = computed(() => (status.value?.program?.running ? status.value.program : null))
  /** The phase (from 1) the program is in. */
  const phase = computed(() => {
    const r = run.value
    return r ? Math.min(r.phase ?? r.start_phase, r.phases.length) : 0
  })

  /** "„Salami“ stellt diese Werte beim nächsten Phasenwechsel am 27. Dez. um 14:00 …" */
  const hint = computed(() => {
    const r = run.value
    if (!r) return ''
    const name = r.program_name
    if (phase.value >= r.phases.length) return t('settings.program.last', { name })
    const now = status.value?.time
    if (now === undefined || r.phase_remaining_s === null)
      return t('settings.program.soon', { name })
    const change = now + r.phase_remaining_s
    return t('settings.program.next', { name, day: format.day(change), time: format.time(change) })
  })

  /** "Auch in Phase 3 von „Salami“ speichern" */
  const phaseLabel = computed(() =>
    run.value
      ? t('settings.program.alsoPhase', { n: phase.value, name: run.value.program_name })
      : '',
  )

  /** "Auch in Phase 3 von „Salami“ gespeichert." */
  const savedLabel = computed(() =>
    run.value
      ? t('settings.program.savedPhase', { n: phase.value, name: run.value.program_name })
      : '',
  )

  return { run, phase, hint, phaseLabel, savedLabel }
}
