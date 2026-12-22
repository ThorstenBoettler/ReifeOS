// SPDX-License-Identifier: GPL-3.0-only
/**
 * A form's working copy: what the service has (`saved`) and what the user is changing
 * (`draft`). Both are plain JSON, as the API sends them; `dirty` says whether they differ,
 * and {@link mergePatch} gives exactly the changes for a PATCH.
 */
import { computed, ref, type Ref } from 'vue'

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
type JsonObject = { [key: string]: Json }

function isObject(value: unknown): value is JsonObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** A deep copy; also of Vue's reactive objects. */
export function clone<T>(value: T): T {
  return value === undefined ? value : (JSON.parse(JSON.stringify(value)) as T)
}

export function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

/**
 * The JSON Merge Patch (RFC 7396) from `before` to `after`: objects member by member,
 * lists and values whole; `undefined` if nothing changed.
 */
export function mergePatch(before: unknown, after: unknown): Json | undefined {
  if (isObject(before) && isObject(after)) {
    const patch: JsonObject = {}
    for (const [key, value] of Object.entries(after)) {
      const part = mergePatch(before[key], value)
      if (part !== undefined) patch[key] = part
    }
    for (const key of Object.keys(before)) if (!(key in after)) patch[key] = null
    return Object.keys(patch).length ? patch : undefined
  }
  return same(before, after) ? undefined : clone(after as Json)
}

/** The paths of the values that differ ("climate.setpoint_temperature"); lists count whole. */
export function changedPaths(before: unknown, after: unknown, prefix = ''): string[] {
  if (isObject(before) && isObject(after)) {
    const keys = new Set([...Object.keys(before), ...Object.keys(after)])
    return [...keys].flatMap((key) =>
      changedPaths(before[key], after[key], prefix ? `${prefix}.${key}` : key),
    )
  }
  return same(before, after) ? [] : [prefix]
}

/** The value at a dotted path, or `undefined`. */
export function valueAt(source: unknown, path: string): unknown {
  let value = source
  for (const key of path.split('.')) {
    if (!isObject(value)) return undefined
    value = value[key]
  }
  return value
}

/** Sets the value at a dotted path; the objects on the way must exist. */
export function setValueAt(target: unknown, path: string, value: unknown): void {
  const keys = path.split('.')
  const last = keys.pop()!
  let object = target
  for (const key of keys) {
    if (!isObject(object)) return
    object = object[key]
  }
  if (isObject(object)) object[last] = value as Json
}

export function useDraft<T>() {
  const saved = ref(null) as Ref<T | null>
  const draft = ref(null) as Ref<T | null>

  /** New values from the service: the form starts again from them. */
  function take(value: T): void {
    saved.value = clone(value)
    draft.value = clone(value)
  }

  function discard(): void {
    draft.value = clone(saved.value)
  }

  const dirty = computed(() => saved.value !== null && !same(saved.value, draft.value))
  const paths = computed(() => changedPaths(saved.value, draft.value))

  return { saved, draft, dirty, paths, take, discard }
}
