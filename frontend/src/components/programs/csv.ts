// SPDX-License-Identifier: GPL-3.0-only
// Portiert aus Pi-Ager (https://github.com/Tronje-the-Falconer/Pi-Ager),
// Dateien var/www/modules/write_table_db.php (Export) und var/www/modules/database.php
// (import_csv_to_sqlite), Commit 9caf293.
// Copyright (C) Pi-Ager-Autoren, siehe README.
/**
 * Aging programs as CSV files in the format of Pi-Ager's "Reifetabelle" export, so that
 * files go both ways.
 *
 * One row per phase: mode, humidity, temperature, the fan times in minutes (the program
 * keeps seconds), the hours and the comment in single quotes. An empty field keeps the
 * value of the phase before. The program's name is the file's name.
 */
import type { components } from '@/api/schema'

type Phase = components['schemas']['PhaseModel']

export const CSV_HEADER = [
  'modus',
  'setpoint_humidity',
  'setpoint_temperature',
  'circulation_air_duration',
  'circulation_air_period',
  'exhaust_air_duration',
  'exhaust_air_period',
  'hours',
  'comment',
] as const

const FAN_FIELDS = [
  'circulation_duration_s',
  'circulation_period_s',
  'exhaust_duration_s',
  'exhaust_period_s',
] as const

/** A field as fputcsv writes it: in double quotes only where needed. */
function field(value: string): string {
  return /[",\r\n\s]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value
}

function number(value: number | null | undefined, divide = 1): string {
  if (value === null || value === undefined) return ''
  return String(Math.round((value / divide) * 100) / 100)
}

export function toCsv(phases: Phase[]): string {
  const rows = phases.map((phase) => {
    const comment = phase.comment ? `'${phase.comment.replaceAll("'", "''")}'` : ''
    return [
      number(phase.mode),
      number(phase.humidity),
      number(phase.temperature),
      ...FAN_FIELDS.map((name) => number(phase[name], 60)),
      String(phase.duration_hours),
      comment,
    ]
      .map(field)
      .join(',')
  })
  return [CSV_HEADER.join(','), ...rows].join('\n') + '\n'
}

/** The fields of one line (RFC 4180, as fgetcsv reads it). */
function splitLine(line: string): string[] {
  const fields: string[] = []
  let current = ''
  let quoted = false
  for (let i = 0; i < line.length; i++) {
    const char = line[i]!
    if (quoted) {
      if (char === '"' && line[i + 1] === '"') {
        current += '"'
        i++
      } else if (char === '"') quoted = false
      else current += char
    } else if (char === '"') quoted = true
    else if (char === ',') {
      fields.push(current)
      current = ''
    } else current += char
  }
  fields.push(current)
  return fields
}

export interface CsvProblem {
  /** `programs.csv.<key>` */
  key: 'header' | 'empty' | 'value'
  line?: number
  column?: string
}

/** A file that does not fit, with what is wrong where. */
export class CsvError extends Error {
  constructor(readonly problem: CsvProblem) {
    super(JSON.stringify(problem))
    this.name = 'CsvError'
  }
}

/** The phases of a CSV file; {@link CsvError} names the line and column that do not fit. */
export function fromCsv(text: string): Phase[] {
  const lines = text
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
  const header = splitLine(lines[0] ?? '').map((name) =>
    name.replaceAll(/[^A-Za-z0-9_]/g, '').toLowerCase(),
  )
  if (header.join(',') !== CSV_HEADER.join(',')) throw new CsvError({ key: 'header' })
  if (lines.length < 2) throw new CsvError({ key: 'empty' })
  return lines.slice(1).map((line, index) => {
    const fields = splitLine(line)
    // Pi-Ager splits its own lines at every comma, also in a comment
    const values = [...fields.slice(0, 8), fields.slice(8).join(',')]
    const read = (at: number, divide = 1): number | null => {
      const raw = (values[at] ?? '').trim()
      if (raw === '' || raw.toUpperCase() === 'NULL') return null
      const value = Number(raw.replace(',', '.'))
      if (!Number.isFinite(value))
        throw new CsvError({ key: 'value', line: index + 2, column: CSV_HEADER[at] })
      return Math.round(value * divide * 100) / 100
    }
    const comment = (values[8] ?? '').trim()
    const hours = read(7)
    return {
      mode: read(0),
      humidity: read(1),
      temperature: read(2),
      circulation_duration_s: read(3, 60),
      circulation_period_s: read(4, 60),
      exhaust_duration_s: read(5, 60),
      exhaust_period_s: read(6, 60),
      duration_hours: hours ?? 1,
      comment: (/^'.*'$/s.test(comment) ? comment.slice(1, -1) : comment).replaceAll("''", "'"),
    }
  })
}

/** "Salami 28 Tage.csv" → "Salami 28 Tage" */
export function nameOf(fileName: string): string {
  return fileName
    .replace(/\.csv$/i, '')
    .trim()
    .slice(0, 100)
}
