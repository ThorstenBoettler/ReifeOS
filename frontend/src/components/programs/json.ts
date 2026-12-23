// SPDX-License-Identifier: GPL-3.0-only
/**
 * Aging programs as ReifeOS files: everything a program has, in one JSON file.
 *
 * Unlike the CSV file for Pi-Ager (`csv.ts`) it keeps the program's name whatever the file
 * is called, the description, comments of several lines and fan times to the second. The
 * fields are those of the API; what a phase leaves out stays as in the phase before.
 * For people who write such files by hand: docs/reifeprogramm-datei.md.
 *
 * `version` counts up when an older ReifeOS could not read a file any more or would get it
 * wrong, also for a new field: the reader refuses fields it does not know. Files of older
 * versions must stay readable.
 */
import type { Phase, ProgramDraft } from './phases'

export const FORMAT = 'reifeos-reifeprogramm'
export const VERSION = 1

export const NAME_MAX = 100
export const DESCRIPTION_MAX = 5000
export const COMMENT_MAX = 2000
export const PHASES_MAX = 200

interface Limits {
  min: number
  max: number
  whole?: true
}

const SECONDS: Limits = { min: 0, max: 86_400, whole: true }

/** What the service takes (`PhaseModel`), in the order the file names it. */
export const LIMITS: Record<Exclude<keyof Phase, 'comment'>, Limits> = {
  duration_hours: { min: 1, max: 100_000, whole: true },
  mode: { min: 0, max: 4, whole: true },
  temperature: { min: -11, max: 60 },
  humidity: { min: 0, max: 95 },
  circulation_duration_s: SECONDS,
  circulation_period_s: SECONDS,
  exhaust_duration_s: SECONDS,
  exhaust_period_s: SECONDS,
}
const FIELDS = Object.keys(LIMITS) as (keyof typeof LIMITS)[]

export interface FileProblem {
  /** `programs.file.<key>` */
  key: 'json' | 'format' | 'newer' | 'phases' | 'unknown' | 'number' | 'whole' | 'text' | 'name'
  /** From 1; missing where the program itself is meant. */
  phase?: number
  field?: string
  min?: number
  max?: number
}

/** A file that does not fit, with what is wrong where. */
export class FileError extends Error {
  constructor(readonly problem: FileProblem) {
    super(JSON.stringify(problem))
    this.name = 'FileError'
  }
}

/** Whether a file is meant as JSON and not as CSV. */
export function looksLikeJson(text: string): boolean {
  return /^\uFEFF?\s*[{[]/.test(text)
}

export function toJson(program: ProgramDraft): string {
  const phases = program.phases.map((phase) => ({
    ...(phase.comment ? { comment: phase.comment } : {}),
    ...Object.fromEntries(FIELDS.flatMap((key) => (phase[key] == null ? [] : [[key, phase[key]]]))),
  }))
  const { name, description } = program
  const file = { format: FORMAT, version: VERSION, program: { name, description, phases } }
  return JSON.stringify(file, null, 2) + '\n'
}

type JsonObject = Record<string, unknown>

function isObject(value: unknown): value is JsonObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** A misspelt field would silently keep the value of the phase before. */
function refuseUnknown(object: JsonObject, known: readonly string[], phase?: number): void {
  const field = Object.keys(object).find((key) => !known.includes(key))
  if (field !== undefined) throw new FileError({ key: 'unknown', phase, field })
}

function readText(object: JsonObject, field: string, max: number, phase?: number): string {
  const value = object[field] ?? ''
  if (typeof value !== 'string' || value.length > max)
    throw new FileError({ key: 'text', phase, field, max })
  return value
}

function readNumber(object: JsonObject, field: keyof typeof LIMITS, phase: number): number | null {
  const value = object[field] ?? null
  // only the duration cannot stay as before
  if (value === null && field !== 'duration_hours') return null
  const { min, max, whole } = LIMITS[field]
  if (
    typeof value !== 'number' ||
    value < min ||
    value > max ||
    (whole && !Number.isInteger(value))
  )
    throw new FileError({ key: whole ? 'whole' : 'number', phase, field, min, max })
  return value
}

function readPhase(value: unknown, phase: number): Phase {
  if (!isObject(value)) throw new FileError({ key: 'format' })
  refuseUnknown(value, ['comment', ...FIELDS], phase)
  const numbers = Object.fromEntries(
    FIELDS.map((field) => [field, readNumber(value, field, phase)]),
  )
  return {
    ...(numbers as Omit<Phase, 'comment'>),
    comment: readText(value, 'comment', COMMENT_MAX, phase),
  }
}

/** The program in a file; {@link FileError} says what does not fit. */
export function fromJson(text: string): ProgramDraft {
  let file: unknown
  try {
    file = JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch {
    throw new FileError({ key: 'json' })
  }
  if (!isObject(file) || file.format !== FORMAT) throw new FileError({ key: 'format' })
  if (!Number.isInteger(file.version)) throw new FileError({ key: 'format' })
  if ((file.version as number) > VERSION) throw new FileError({ key: 'newer' })
  const program = file.program
  if (!isObject(program)) throw new FileError({ key: 'format' })
  refuseUnknown(program, ['name', 'description', 'phases'])
  const name = typeof program.name === 'string' ? program.name.trim() : ''
  if (!name || name.length > NAME_MAX) throw new FileError({ key: 'name', max: NAME_MAX })
  const phases = program.phases
  if (!Array.isArray(phases) || !phases.length || phases.length > PHASES_MAX)
    throw new FileError({ key: 'phases', max: PHASES_MAX })
  return {
    name,
    description: readText(program, 'description', DESCRIPTION_MAX),
    phases: phases.map((phase, index) => readPhase(phase, index + 1)),
  }
}
