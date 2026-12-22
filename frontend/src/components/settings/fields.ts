// SPDX-License-Identifier: GPL-3.0-only
/**
 * The settings of the page "Regelung", described as data: one form draws them all, and the
 * bar for unsaved changes names a change by the label of its field. Labels and hints are
 * in the translations under `settings.fields.<path>` and `settings.hints.<path>`.
 */
import type { components } from '@/api/schema'

export type Values = components['schemas']['SettingsValues']

/** The parts of the settings this page edits; `null` where none are stored yet. */
export const SECTIONS = ['climate', 'timers', 'defrost', 'compressor_check', 'monitoring'] as const
export type SectionKey = (typeof SECTIONS)[number]

export interface Column {
  key: string
  min?: number
  max?: number
  step?: number
  digits?: number
  unit?: string
}

interface Base {
  /** Dotted path in the settings ("climate.setpoint_temperature"). */
  path: string
  /** A hint under the field (`settings.hints.<path>`). */
  hint?: boolean
  /** Shown only when this is true, e.g. a value that only one mode uses. */
  when?: (values: Values) => boolean
}

export type Field = Base &
  (
    | {
        kind: 'number'
        min: number
        max: number
        step?: number
        digits?: number
        unit?: string
        steppers?: boolean
      }
    /** Seconds in the settings, minutes in the form. */
    | { kind: 'minutes'; max?: number }
    | { kind: 'switch' }
    | { kind: 'choice'; options: number[]; row?: boolean }
    /** `switch_on_hour` and `switch_on_minute` of the timer at `path`. */
    | { kind: 'time' }
    | { kind: 'table'; columns: Column[]; first: Column }
  )

export interface Section {
  /** `settings.sections.<key>`. */
  key: string
  /** The stored settings the section belongs to; it can be missing. */
  part: SectionKey
  fields: Field[]
}

/** Mode, setpoints and fan times: what a running program sets again (see `PHASE_PATHS`). */
export const PHASE_PATHS = [
  'climate.mode',
  'climate.setpoint_temperature',
  'climate.setpoint_humidity',
  'timers.circulation.on_s',
  'timers.circulation.off_s',
  'timers.exhaust.on_s',
  'timers.exhaust.off_s',
]

const humidifies = (values: Values) => (values.climate?.mode ?? 0) !== 0
const dehumidifies = (values: Values) => values.climate?.mode === 4
const light =
  (name: 'light' | 'uv', ...modes: number[]) =>
  (values: Values) =>
    modes.includes(values.timers?.[name].mode ?? 0)

const offset = { min: -30, max: 30, step: 0.1, digits: 1 }
const setpoint: Column = {
  key: 'setpoint_temperature',
  min: -11,
  max: 70,
  step: 0.5,
  digits: 1,
  unit: '°C',
}

export const CONTROL_SECTIONS: Section[] = [
  {
    key: 'setpoints',
    part: 'climate',
    fields: [
      { path: 'climate.mode', kind: 'choice', options: [0, 1, 2, 3, 4] },
      {
        path: 'climate.setpoint_temperature',
        kind: 'number',
        min: -11,
        max: 70,
        step: 0.1,
        digits: 1,
        unit: '°C',
        steppers: true,
      },
      {
        path: 'climate.setpoint_humidity',
        kind: 'number',
        min: 0,
        max: 95,
        step: 1,
        unit: '%',
        steppers: true,
      },
    ],
  },
  {
    key: 'fans',
    part: 'timers',
    fields: [
      { path: 'timers.circulation.on_s', kind: 'minutes' },
      { path: 'timers.circulation.off_s', kind: 'minutes', hint: true },
      { path: 'timers.exhaust.on_s', kind: 'minutes' },
      { path: 'timers.exhaust.off_s', kind: 'minutes', hint: true },
    ],
  },
  {
    key: 'switching',
    part: 'climate',
    fields: [
      {
        path: 'climate.cooling_hysteresis',
        kind: 'number',
        min: 0,
        max: 50,
        step: 0.1,
        digits: 1,
        unit: '°C',
        hint: true,
      },
      {
        path: 'climate.heating_hysteresis',
        kind: 'number',
        min: 0,
        max: 50,
        step: 0.1,
        digits: 1,
        unit: '°C',
        hint: true,
      },
      {
        path: 'climate.humidifier_hysteresis',
        kind: 'number',
        min: 0,
        max: 50,
        step: 0.1,
        digits: 1,
        unit: '%',
        when: humidifies,
      },
      {
        path: 'climate.dehumidifier_hysteresis',
        kind: 'number',
        min: 0,
        max: 50,
        step: 0.1,
        digits: 1,
        unit: '%',
        when: dehumidifies,
      },
      {
        path: 'climate.saturation_point',
        kind: 'number',
        min: 80,
        max: 100,
        step: 1,
        unit: '%',
        hint: true,
        when: humidifies,
      },
      {
        path: 'climate.temperature_offsets',
        kind: 'table',
        hint: true,
        first: setpoint,
        columns: [
          { key: 'cooling_offset', ...offset, unit: '°C' },
          { key: 'heating_offset', ...offset, unit: '°C' },
        ],
      },
      {
        path: 'climate.humidifier_offsets',
        kind: 'table',
        hint: true,
        when: humidifies,
        first: setpoint,
        columns: [
          { key: 'delay_min', min: 0, max: 60, step: 1, unit: 'min' },
          { key: 'offset', ...offset, unit: '%' },
        ],
      },
      {
        path: 'climate.dehumidifier_offsets',
        kind: 'table',
        hint: true,
        when: dehumidifies,
        first: setpoint,
        columns: [
          { key: 'delay_min', min: 0, max: 60, step: 1, unit: 'min' },
          { key: 'offset', ...offset, unit: '%' },
        ],
      },
    ],
  },
  {
    key: 'dehumidifying',
    part: 'climate',
    fields: [
      { path: 'climate.dehumidification', kind: 'choice', options: [1, 2, 3], when: dehumidifies },
      { path: 'climate.humidity_check', kind: 'switch', hint: true },
      {
        path: 'climate.humidity_check_hysteresis',
        kind: 'number',
        min: 0,
        max: 10,
        step: 0.1,
        digits: 1,
        unit: 'g/m³',
        hint: true,
        when: (values) => values.climate?.humidity_check === true,
      },
    ],
  },
  {
    key: 'cooling',
    part: 'climate',
    fields: [
      {
        path: 'climate.compressor_delay_s',
        kind: 'number',
        min: 0,
        max: 600,
        unit: 's',
        hint: true,
      },
    ],
  },
  {
    key: 'compressorCheck',
    part: 'compressor_check',
    fields: [
      { path: 'compressor_check.active', kind: 'switch', hint: true },
      {
        path: 'compressor_check.threshold_a',
        kind: 'number',
        min: 0.1,
        max: 25,
        step: 0.1,
        digits: 1,
        unit: 'A',
        hint: true,
        when: (values) => values.compressor_check?.active === true,
      },
      {
        path: 'compressor_check.repeat_min',
        kind: 'number',
        min: 1,
        max: 1440,
        unit: 'min',
        when: (values) => values.compressor_check?.active === true,
      },
    ],
  },
  {
    key: 'defrost',
    part: 'defrost',
    fields: [
      { path: 'defrost.active', kind: 'switch' },
      ...(
        [
          { path: 'defrost.cycle_hours', kind: 'number', min: 1, max: 24, unit: 'h' },
          {
            path: 'defrost.temperature_offset',
            kind: 'number',
            min: 0,
            max: 30,
            step: 0.5,
            digits: 1,
            unit: '°C',
            hint: true,
          },
          {
            path: 'defrost.temperature_limit',
            kind: 'number',
            min: -11,
            max: 70,
            step: 0.5,
            digits: 1,
            unit: '°C',
            hint: true,
          },
          { path: 'defrost.circulation', kind: 'switch' },
        ] as Field[]
      ).map((field) => ({ ...field, when: (values: Values) => values.defrost?.active === true })),
    ],
  },
  {
    key: 'light',
    part: 'timers',
    fields: [
      { path: 'timers.light.mode', kind: 'choice', options: [0, 1, 2], row: true },
      { path: 'timers.light.on_s', kind: 'minutes', when: light('light', 1, 2) },
      { path: 'timers.light.off_s', kind: 'minutes', when: light('light', 1) },
      { path: 'timers.light', kind: 'time', when: light('light', 2) },
      { path: 'timers.uv_enabled', kind: 'switch', hint: true },
      { path: 'timers.uv.mode', kind: 'choice', options: [0, 1, 2], row: true },
      { path: 'timers.uv.on_s', kind: 'minutes', when: light('uv', 1, 2) },
      { path: 'timers.uv.off_s', kind: 'minutes', when: light('uv', 1) },
      { path: 'timers.uv', kind: 'time', when: light('uv', 2) },
      { path: 'timers.uv_circulation', kind: 'switch' },
    ],
  },
  {
    key: 'monitoring',
    part: 'monitoring',
    fields: [
      {
        path: 'monitoring.temperature_low',
        kind: 'number',
        min: -30,
        max: 60,
        step: 0.5,
        digits: 1,
        unit: '°C',
      },
      {
        path: 'monitoring.temperature_high',
        kind: 'number',
        min: -30,
        max: 60,
        step: 0.5,
        digits: 1,
        unit: '°C',
      },
      {
        path: 'monitoring.temperature_hysteresis',
        kind: 'number',
        min: 0,
        max: 30,
        step: 0.5,
        digits: 1,
        unit: '°C',
        hint: true,
      },
      {
        path: 'monitoring.temperature_average_min',
        kind: 'number',
        min: 1,
        max: 1440,
        unit: 'min',
        hint: true,
      },
      { path: 'monitoring.humidifier_check', kind: 'switch', hint: true },
      ...(
        [
          {
            path: 'monitoring.humidifier_check_tolerance',
            kind: 'number',
            min: 0,
            max: 100,
            unit: '%',
            hint: true,
          },
          {
            path: 'monitoring.humidifier_check_delay_min',
            kind: 'number',
            min: 0,
            max: 1440,
            unit: 'min',
            hint: true,
          },
          {
            path: 'monitoring.humidity_average_min',
            kind: 'number',
            min: 1,
            max: 1440,
            unit: 'min',
          },
        ] as Field[]
      ).map((field) => ({
        ...field,
        when: (values: Values) => values.monitoring.humidifier_check,
      })),
      { path: 'monitoring.shutdown_on_battery_low', kind: 'switch' },
    ],
  },
]

/** The field a changed path belongs to (lists and times count whole). */
export function fieldOf(path: string, sections: Section[] = CONTROL_SECTIONS): Field | undefined {
  for (const section of sections)
    for (const field of section.fields) {
      if (field.path === path) return field
      if (field.kind === 'time' && path.startsWith(`${field.path}.switch_on_`)) return field
    }
  return undefined
}

/** The translation key of a field's label. */
export function labelKey(field: Field): string {
  return `settings.fields.${field.path}${field.kind === 'time' ? '.switch_on' : ''}`
}
