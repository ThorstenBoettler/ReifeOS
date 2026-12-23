// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import openapi from '../../../openapi.json?raw'

import {
  COMMENT_MAX,
  DESCRIPTION_MAX,
  FileError,
  fromJson,
  LIMITS,
  looksLikeJson,
  NAME_MAX,
  PHASES_MAX,
  toJson,
  type FileProblem,
} from './json'
import { newPhase, type ProgramDraft } from './phases'

const SALAMI: ProgramDraft = {
  name: 'Salami 50/50: „mild“',
  description: 'Kaliber 60\nStarterkultur T-SPX',
  phases: [
    {
      comment: 'Angären\nTür zu lassen',
      duration_hours: 24,
      mode: 4,
      temperature: 19.5,
      humidity: 93,
      circulation_duration_s: 605,
      circulation_period_s: 3600,
      exhaust_duration_s: 0,
      exhaust_period_s: 28_800,
    },
    { ...newPhase(), duration_hours: 72, humidity: 85 },
  ],
}

interface AnyFile {
  version?: unknown
  note?: string
  program?: unknown
}
interface AnyProgram {
  name: string
  description?: string
  phases: unknown[]
}

/** The file for `SALAMI` with a change, as someone could make it by hand. */
function changed(change: (file: AnyFile, program: AnyProgram) => void): string {
  const file = JSON.parse(toJson(SALAMI))
  change(file, file.program)
  return JSON.stringify(file)
}

function problemOf(text: string): FileProblem {
  try {
    fromJson(text)
  } catch (error) {
    if (error instanceof FileError) return error.problem
    throw error
  }
  throw new Error('the file was taken')
}

describe('aging programs as ReifeOS files', () => {
  it('keeps everything', () => {
    expect(fromJson(toJson(SALAMI))).toEqual(SALAMI)
  })

  // Files of version 1 are out there: this text must stay readable for good.
  it('reads version 1', () => {
    const file = `{
  "format": "reifeos-reifeprogramm",
  "version": 1,
  "program": {
    "name": "Salami 50/50: „mild“",
    "description": "Kaliber 60\\nStarterkultur T-SPX",
    "phases": [
      {
        "comment": "Angären\\nTür zu lassen",
        "duration_hours": 24,
        "mode": 4,
        "temperature": 19.5,
        "humidity": 93,
        "circulation_duration_s": 605,
        "circulation_period_s": 3600,
        "exhaust_duration_s": 0,
        "exhaust_period_s": 28800
      },
      {
        "duration_hours": 72,
        "humidity": 85
      }
    ]
  }
}
`
    expect(fromJson(file)).toEqual(SALAMI)
    expect(toJson(SALAMI)).toBe(file)
  })

  it('takes what editors and people make of it', () => {
    const file = changed((f, program) => {
      program.name = '  Coppa '
      delete program.description
      program.phases[1] = { ...(program.phases[1] as object), temperature: null }
      f.note = 'von Rudi'
    })
    expect(fromJson('\uFEFF\n' + file)).toEqual({ ...SALAMI, name: 'Coppa', description: '' })
  })

  it('tells JSON from CSV', () => {
    expect(looksLikeJson(toJson(SALAMI))).toBe(true)
    expect(looksLikeJson('\uFEFF [1]')).toBe(true)
    expect(looksLikeJson('modus,setpoint_humidity')).toBe(false)
  })

  it('refuses other files', () => {
    expect(problemOf(toJson(SALAMI).slice(0, -20))).toEqual({ key: 'json' })
    expect(problemOf('[]')).toEqual({ key: 'format' })
    expect(problemOf('{"name": "Salami", "phases": []}')).toEqual({ key: 'format' })
    expect(problemOf(changed((f) => delete f.version))).toEqual({ key: 'format' })
    expect(problemOf(changed((f) => delete f.program))).toEqual({ key: 'format' })
    expect(problemOf(changed((_, program) => (program.phases[0] = 24)))).toEqual({ key: 'format' })
  })

  it('refuses a newer version before it looks at the rest', () => {
    const file = changed((f) => {
      f.version = 2
      f.program = { parts: [] }
    })
    expect(problemOf(file)).toEqual({ key: 'newer' })
  })

  it('names the field that does not fit', () => {
    const phase = (values: object) =>
      problemOf(changed((_, program) => Object.assign(program.phases[1] as object, values)))
    expect(phase({ temperatur: 14 })).toEqual({ key: 'unknown', phase: 2, field: 'temperatur' })
    expect(phase({ humidity: 96 })).toMatchObject({ key: 'number', field: 'humidity', max: 95 })
    expect(phase({ humidity: '85' })).toMatchObject({ key: 'number', phase: 2 })
    expect(phase({ mode: 2.5 })).toMatchObject({ key: 'whole', field: 'mode', min: 0, max: 4 })
    expect(phase({ duration_hours: null })).toMatchObject({ key: 'whole', field: 'duration_hours' })
    expect(phase({ comment: 7 })).toMatchObject({ key: 'text', field: 'comment' })
  })

  it('checks the program itself', () => {
    const program = (values: object) =>
      problemOf(changed((_, program) => Object.assign(program, values)))
    expect(program({ name: ' ' })).toEqual({ key: 'name', max: 100 })
    expect(program({ name: 'x'.repeat(101) })).toEqual({ key: 'name', max: 100 })
    expect(program({ phases: [] })).toEqual({ key: 'phases', max: 200 })
    expect(program({ phases: Array(201).fill({ duration_hours: 1 }) })).toMatchObject({
      key: 'phases',
    })
    expect(program({ author: 'Rudi' })).toEqual({ key: 'unknown', field: 'author' })
  })

  it('has the limits of the service', () => {
    interface SchemaPart {
      type?: string
      minimum?: number
      maximum?: number
      anyOf?: SchemaPart[]
    }
    const { ProgramIn, PhaseModel } = JSON.parse(openapi).components.schemas
    const { comment, ...numbers } = PhaseModel.properties
    const limits = Object.entries<SchemaPart>(numbers).map(([field, schema]) => {
      const { type, minimum: min, maximum: max } = schema.anyOf?.[0] ?? schema
      return [field, { min, max, ...(type === 'integer' ? { whole: true } : {}) }]
    })
    expect(Object.fromEntries(limits)).toEqual(LIMITS)
    expect(comment.maxLength).toBe(COMMENT_MAX)
    expect(ProgramIn.properties.name.maxLength).toBe(NAME_MAX)
    expect(ProgramIn.properties.description.maxLength).toBe(DESCRIPTION_MAX)
    expect(ProgramIn.properties.phases.maxItems).toBe(PHASES_MAX)
  })
})
