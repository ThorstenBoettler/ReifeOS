// SPDX-License-Identifier: GPL-3.0-only
/**
 * What the page "Hardware" changes and waits with in the bar for unsaved changes: the
 * humidity correction per sensor, the probe type per channel (calibrations, step 3.2)
 * and what the switch does with light and UV light (a setting).
 */
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type SwitchAction = components['schemas']['SwitchAction']
export type ProbeType = components['schemas']['ProbeType']
export type Calibrations = components['schemas']['CalibrationsOut']
export type HardwareOut = components['schemas']['HardwareOut']

/** The input of the MCP3204 that measures the current when there is a current sensor. */
export const CURRENT_CHANNEL = 4

/**
 * The inputs the service reads (`meat_probes` under [hardware], and input 4 with a
 * current sensor) and the probe types each one can take.
 */
export function probeInputs(
  hardware: HardwareOut['settings'],
  types: ProbeType[],
): { channel: string; current: boolean; types: ProbeType[] }[] {
  const probes = typeof hardware.meat_probes === 'number' ? hardware.meat_probes : 0
  const inputs = []
  for (let channel = 1; channel <= 4; channel++) {
    const current = channel === CURRENT_CHANNEL && hardware.current_sensor === true
    if (!current && channel > probes) continue
    inputs.push({
      channel: String(channel),
      current,
      types: types.filter((type) => (type.kind === 'current') === current),
    })
  }
  return inputs
}

export interface HardwareDraft {
  /** Sensor (climate, climate_external) -> percentage points added to the humidity. */
  offsets: Record<string, number>
  /** Channel 1 to 4 -> probe type, `null` without a probe. */
  probes: Record<string, number | null>
  switch: { light: SwitchAction; uv: SwitchAction }
}

export const SWITCH_ACTIONS: SwitchAction[] = ['none', 'open', 'closed']

export function draftOf(
  calibrations: Calibrations,
  switchSettings: components['schemas']['SwitchSettings'],
): HardwareDraft {
  return {
    offsets: { ...calibrations.humidity_offsets },
    probes: Object.fromEntries(calibrations.meat_probes.map((p) => [String(p.channel), p.type])),
    switch: { light: switchSettings.light ?? 'none', uv: switchSettings.uv ?? 'none' },
  }
}

/** Sends what differs from `saved`, one request after the other. */
export async function store(saved: HardwareDraft, draft: HardwareDraft): Promise<void> {
  for (const [sensor, value] of Object.entries(draft.offsets)) {
    if (saved.offsets[sensor] === value) continue
    unwrap(
      await api.PUT('/api/calibrations/humidity/{sensor}', {
        params: { path: { sensor: sensor as 'climate' | 'climate_external' } },
        body: { humidity_offset: value },
      }),
    )
  }
  for (const [channel, type] of Object.entries(draft.probes)) {
    if (saved.probes[channel] === type) continue
    unwrap(
      await api.PUT('/api/calibrations/probes/{channel}', {
        params: { path: { channel: Number(channel) } },
        body: { type },
      }),
    )
  }
  if (saved.switch.light !== draft.switch.light || saved.switch.uv !== draft.switch.uv) {
    unwrap(
      await api.PATCH('/api/settings', { body: { switch: draft.switch, program_phase: false } }),
    )
  }
}

export function useHardwareText() {
  const { t, locale } = useI18n()
  const percent = (value: number) =>
    `${new Intl.NumberFormat(locale.value, { maximumFractionDigits: 1, signDisplay: 'exceptZero' }).format(value)} %`

  function summary(
    saved: HardwareDraft | null,
    draft: HardwareDraft | null,
    types: ProbeType[],
  ): string {
    if (!saved || !draft) return ''
    const parts: string[] = []
    for (const [sensor, value] of Object.entries(draft.offsets)) {
      const old = saved.offsets[sensor]
      if (old === value) continue
      parts.push(
        t('form.fromTo', {
          label: t(`hardware.offsets.${sensor}`),
          from: percent(old ?? 0),
          to: percent(value),
        }),
      )
    }
    for (const [channel, type] of Object.entries(draft.probes)) {
      if (saved.probes[channel] === type) continue
      const name = types.find((probe) => probe.number === type)?.name ?? t('hardware.probes.none')
      parts.push(
        t('form.became', { label: t('hardware.probes.channel', { n: channel }), value: name }),
      )
    }
    for (const light of ['light', 'uv'] as const) {
      if (saved.switch[light] === draft.switch[light]) continue
      parts.push(
        t('form.became', {
          label: t(`hardware.switch.${light}`),
          value: t(`hardware.switch.${light}Actions.${draft.switch[light]}`),
        }),
      )
    }
    if (parts.length > 3)
      return t('form.many', { n: parts.length, first: parts.slice(0, 2).join(', ') })
    return new Intl.ListFormat(locale.value, { type: 'conjunction' }).format(parts)
  }

  return { summary, percent }
}
