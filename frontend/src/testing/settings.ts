// SPDX-License-Identifier: GPL-3.0-only
/** Settings as the service sends them for a new cabinet: the defaults of Pi-Ager 4.1.3. */
import type { components } from '@/api/schema'

type Settings = components['schemas']['SettingsOut']

const VALUES = {
  climate: {
    mode: 4,
    setpoint_temperature: 20.0,
    setpoint_humidity: 80.0,
    cooling_hysteresis: 1.6,
    heating_hysteresis: 5.0,
    humidifier_hysteresis: 3.0,
    dehumidifier_hysteresis: 2.0,
    saturation_point: 93.0,
    dehumidification: 2,
    humidity_check: true,
    humidity_check_hysteresis: 0.2,
    compressor_delay_s: 60,
    temperature_offsets: [
      {
        setpoint_temperature: 2.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
      {
        setpoint_temperature: 6.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
      {
        setpoint_temperature: 10.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
      {
        setpoint_temperature: 14.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
      {
        setpoint_temperature: 18.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
      {
        setpoint_temperature: 22.0,
        cooling_offset: 0.5,
        heating_offset: -0.5,
      },
    ],
    humidifier_offsets: [
      {
        setpoint_temperature: 2.0,
        delay_min: 0.0,
        offset: 9.0,
      },
      {
        setpoint_temperature: 6.0,
        delay_min: 0.0,
        offset: 6.0,
      },
      {
        setpoint_temperature: 10.0,
        delay_min: 0.0,
        offset: 2.0,
      },
      {
        setpoint_temperature: 14.0,
        delay_min: 3.0,
        offset: -2.0,
      },
      {
        setpoint_temperature: 18.0,
        delay_min: 4.0,
        offset: -2.0,
      },
      {
        setpoint_temperature: 22.0,
        delay_min: 5.0,
        offset: -2.0,
      },
    ],
    dehumidifier_offsets: [
      {
        setpoint_temperature: 2.0,
        delay_min: 0.0,
        offset: 0.0,
      },
      {
        setpoint_temperature: 6.0,
        delay_min: 0.0,
        offset: 0.0,
      },
      {
        setpoint_temperature: 10.0,
        delay_min: 0.0,
        offset: 0.0,
      },
      {
        setpoint_temperature: 14.0,
        delay_min: 0.0,
        offset: 0.0,
      },
      {
        setpoint_temperature: 18.0,
        delay_min: 0.0,
        offset: 0.0,
      },
      {
        setpoint_temperature: 22.0,
        delay_min: 0.0,
        offset: 0.0,
      },
    ],
  },
  timers: {
    circulation: {
      on_s: 86400,
      off_s: 0,
    },
    exhaust: {
      on_s: 0,
      off_s: 86400,
    },
    uv: {
      mode: 1,
      on_s: 86400,
      off_s: 0,
      switch_on_hour: 11,
      switch_on_minute: 30,
    },
    light: {
      mode: 0,
      on_s: 0,
      off_s: 86400,
      switch_on_hour: 12,
      switch_on_minute: 30,
    },
    uv_enabled: true,
    uv_circulation: false,
  },
  defrost: {
    active: true,
    temperature_offset: 4.0,
    cycle_hours: 6,
    temperature_limit: 8.0,
    circulation: true,
  },
  compressor_check: null,
  monitoring: {
    temperature_low: 0.0,
    temperature_high: 35.0,
    temperature_hysteresis: 3.0,
    temperature_average_min: 40,
    humidity_average_min: 40,
    humidifier_check: false,
    humidifier_check_delay_min: 10,
    humidifier_check_tolerance: 10.0,
    shutdown_on_battery_low: false,
  },
  mithermometer: { warn_after_min: 2 },
}

/** The settings answer; `compressor_check` is not set up, as after a fresh start. */
export function makeSettings(program: string | null = null): Settings {
  return {
    values: {
      ...structuredClone(VALUES),
      switch: {},
      buzzer: {},
      notifications: { events: {} },
      system: { language: 'de' },
    } as Settings['values'],
    source: 'database',
    problems: [],
    problems_en: [],
    program,
  }
}
