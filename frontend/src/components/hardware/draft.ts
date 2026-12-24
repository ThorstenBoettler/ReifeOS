// SPDX-License-Identifier: GPL-3.0-only
/**
 * What the page "Hardware" changes and waits with in the bar for unsaved changes: the
 * humidity correction per sensor, the probe type per channel (calibrations, step 3.2),
 * when a silent MiThermometer is reported and what the switch does with light and UV
 * light (settings).
 */
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'

export type SwitchAction = components['schemas']['SwitchAction']
export type ProbeType = components['schemas']['ProbeType']
export type Calibrations = components['schemas']['CalibrationsOut']
export type HardwareOut = components['schemas']['HardwareOut']

/** The input of the MCP3204 that measures the current when there is a current sensor. */
export const CURRENT_CHANNEL = '4'
/** What the service measures the current with until a type is chosen (LEM-HO6P-AC). */
export const DEFAULT_CURRENT_TYPE = 18

/** Minutes until a silent MiThermometer is reported: what the service accepts. */
export const WARN_AFTER_MIN = 1
export const WARN_AFTER_MAX = 1440

/** The outside sensor is the MiThermometer (over Bluetooth). */
export function usesMiThermometer(hardware: HardwareOut['settings']): boolean {
  return hardware.external_sensor === true && hardware.external_sensor_type === 'mithermometer'
}

/** The inputs with a meat probe (`meat_probes` under [hardware]), counted from input 1. */
export function probeInputs(hardware: HardwareOut['settings']): string[] {
  const probes = typeof hardware.meat_probes === 'number' ? hardware.meat_probes : 0
  return Array.from({ length: probes }, (_, index) => String(index + 1))
}

export interface HardwareDraft {
  /** Sensor (climate, climate_external) -> percentage points added to the humidity. */
  offsets: Record<string, number>
  /** Channel 1 to 4 -> probe type, `null` without a probe. */
  probes: Record<string, number | null>
  /** Minutes without data until the MiThermometer counts as failed. */
  warnAfterMin: number
  switch: { light: SwitchAction; uv: SwitchAction }
}

export const SWITCH_ACTIONS: SwitchAction[] = ['none', 'open', 'closed']

export function draftOf(
  calibrations: Calibrations,
  settings: components['schemas']['SettingsValues'],
): HardwareDraft {
  return {
    offsets: { ...calibrations.humidity_offsets },
    probes: Object.fromEntries(calibrations.meat_probes.map((p) => [String(p.channel), p.type])),
    warnAfterMin: settings.mithermometer.warn_after_min,
    switch: { light: settings.switch.light ?? 'none', uv: settings.switch.uv ?? 'none' },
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
  const changes: components['schemas']['SettingsChange'] = { program_phase: false }
  if (saved.warnAfterMin !== draft.warnAfterMin)
    changes.mithermometer = { warn_after_min: draft.warnAfterMin }
  if (saved.switch.light !== draft.switch.light || saved.switch.uv !== draft.switch.uv)
    changes.switch = draft.switch
  if (changes.mithermometer || changes.switch)
    unwrap(await api.PATCH('/api/settings', { body: changes }))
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
      const probe = types.find((probe) => probe.number === type)
      const label =
        probe?.kind === 'current'
          ? t('hardware.current.title')
          : t('hardware.probes.channel', { n: channel })
      parts.push(t('form.became', { label, value: probe?.name ?? t('hardware.probes.none') }))
    }
    if (saved.warnAfterMin !== draft.warnAfterMin)
      parts.push(
        t('hardware.mithermometer.changed', { from: saved.warnAfterMin, to: draft.warnAfterMin }),
      )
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
