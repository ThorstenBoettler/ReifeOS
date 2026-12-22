// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import { CsvError, fromCsv, nameOf, toCsv } from './csv'

// as Pi-Ager 4.1.3 exports a table (fan times in minutes, comment in single quotes)
const PI_AGER = `modus,setpoint_humidity,setpoint_temperature,circulation_air_duration,circulation_air_period,exhaust_air_duration,exhaust_air_period,hours,comment
4,93,20,10,60,10,480,24,'Angären'
,90,19,,,,,24,
3,85,16,15,45,5,120,72,'Trocknen, langsam'
`

describe('aging programs as CSV', () => {
  it('reads a table that Pi-Ager exported', () => {
    const phases = fromCsv(PI_AGER)
    expect(phases).toHaveLength(3)
    expect(phases[0]).toEqual({
      mode: 4,
      humidity: 93,
      temperature: 20,
      circulation_duration_s: 600,
      circulation_period_s: 3600,
      exhaust_duration_s: 600,
      exhaust_period_s: 28800,
      duration_hours: 24,
      comment: 'Angären',
    })
    expect(phases[1]).toMatchObject({
      mode: null,
      humidity: 90,
      exhaust_period_s: null,
      comment: '',
    })
    // Pi-Ager splits a comment at its commas
    expect(phases[2]!.comment).toBe('Trocknen, langsam')
  })

  it('writes what it reads', () => {
    const phases = fromCsv(PI_AGER)
    phases[0]!.temperature = 19.5
    phases[0]!.comment = "Rudi's Salami"
    const again = fromCsv(toCsv(phases))
    expect(again).toEqual(phases)
    // fputcsv puts a field with a space or comma in double quotes
    expect(toCsv(phases).split('\n')[1]).toBe(`4,93,19.5,10,60,10,480,24,"'Rudi''s Salami'"`)
    expect(toCsv(phases).split('\n')[3]).toBe('3,85,16,15,45,5,120,72,"\'Trocknen, langsam\'"')
  })

  it('names what does not fit', () => {
    expect(() => fromCsv('name,hours\n1,2')).toThrow(CsvError)
    expect(() => fromCsv(PI_AGER.split('\n')[0]!)).toThrow(/empty/)
    try {
      fromCsv(PI_AGER.replace('93,20', 'x,20'))
      expect.unreachable()
    } catch (error) {
      expect((error as CsvError).problem).toEqual({
        key: 'value',
        line: 2,
        column: 'setpoint_humidity',
      })
    }
  })

  it('takes the name from the file', () => {
    expect(nameOf('Salami 28 Tage.CSV')).toBe('Salami 28 Tage')
  })
})
