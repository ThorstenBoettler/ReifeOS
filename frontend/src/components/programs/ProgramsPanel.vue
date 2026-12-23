<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The aging programs (mockup 2): the list with a search on the left, the chosen program
  to change on the right. On the phone the list and the program are one after the other
  (`?id=` picks the program). New programs start empty or from a file: one that ReifeOS
  exported (JSON) or a Pi-Ager CSV file.
-->
<script setup lang="ts">
import { ArrowLeft, Plus, Search, Upload } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { api, unwrap } from '@/api/client'
import { createProgram } from '@/components/programs/create'
import { CsvError, fromCsv, nameOf } from '@/components/programs/csv'
import { FileError, fromJson, looksLikeJson } from '@/components/programs/json'
import ProgramEditor from '@/components/programs/ProgramEditor.vue'
import { newPhase, type Program, type ProgramDraft } from '@/components/programs/phases'
import { useErrorText } from '@/composables/useErrorText'
import { useAuthStore } from '@/stores/auth'
import { useLive } from '@/stores/live'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const live = useLive()
const auth = useAuthStore()
const describeError = useErrorText()

const programs = ref<Program[] | null>(null)
const problem = ref<string | null>(null)
const search = ref('')
const file = ref<HTMLInputElement | null>(null)

const run = computed(() => live.status?.program ?? null)
const runningId = computed(() => (run.value?.running ? run.value.program_id : null))

/** Counts changes to the list on this page (save, import, copy, delete). */
let changes = 0

async function load(): Promise<void> {
  const before = changes
  try {
    const list = unwrap(await api.GET('/api/programs'))
    // the answer was on its way while a program was saved here: it may lack that one
    if (changes !== before) return await load()
    programs.value = list
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(load)

/** `?id=3`, `?id=new` or nothing (wide screens then show the running or first one). */
const chosen = computed(() => {
  const id = route.query.id
  if (typeof id !== 'string' || (id === 'new' && !auth.mayOperate)) return null
  return id
})
const creating = computed(() => chosen.value === 'new')
const program = computed(() => {
  const list = programs.value ?? []
  if (chosen.value && chosen.value !== 'new')
    return list.find((p) => String(p.id) === chosen.value) ?? null
  if (chosen.value === null) return list.find((p) => p.id === runningId.value) ?? list[0] ?? null
  return null
})

const shown = computed(() => {
  const words = search.value.trim().toLowerCase()
  const list = programs.value ?? []
  return words ? list.filter((p) => p.name.toLowerCase().includes(words)) : list
})

const summary = computed(() => {
  const count = programs.value?.length ?? 0
  return t('programs.count', count) + (runningId.value ? t('programs.oneRunning') : '')
})

function days(p: Program): string {
  const n = p.phases.length
  return t('programs.length', { days: t('program.days', Math.ceil(p.hours / 24)), phases: n }, n)
}

function pick(id: number | 'new' | null): void {
  void router.push({ query: id === null ? {} : { id: String(id) } })
}

const initial = computed<ProgramDraft>(() => ({
  name: t('programs.newName'),
  description: '',
  phases: [{ ...newPhase(), mode: 3, temperature: 15, humidity: 80 }],
}))

/** A new editor for each program; a new program keeps its editor (and its message). */
const editorKey = ref(0)
let keep = false
watch(chosen, () => {
  if (!keep) editorKey.value++
  keep = false
})

function saved(next: Program): void {
  changes++
  const list = programs.value ?? []
  const at = list.findIndex((p) => p.id === next.id)
  programs.value = at < 0 ? [...list, next] : list.map((p) => (p.id === next.id ? next : p))
  if (creating.value) {
    keep = true
    void router.replace({ query: { id: String(next.id) } })
  }
}

function removed(): void {
  changes++
  if (program.value && !creating.value)
    programs.value = (programs.value ?? []).filter((p) => p.id !== program.value!.id)
  void router.replace({ query: {} })
}

function copied(next: Program): void {
  changes++
  programs.value = [...(programs.value ?? []), next]
  pick(next.id)
}

/** The endings to try when the name in a file is taken: none, " (importiert)", … */
function importedEnding(n: number): string {
  if (n === 1) return ''
  const ending = t('programs.importedName', { name: '' })
  return n === 2 ? ending : `${ending} ${n - 1}`
}

async function importProgram(chosenFile: File): Promise<Program> {
  const text = await chosenFile.text()
  if (looksLikeJson(text)) return await createProgram(fromJson(text), importedEnding)
  // the name is the file's name: if it is taken, the service says so
  const body = { name: nameOf(chosenFile.name), description: '', phases: fromCsv(text) }
  return unwrap(await api.POST('/api/programs', { body }))
}

function describeImport(error: unknown): string {
  if (error instanceof CsvError) return t(`programs.csv.${error.problem.key}`, { ...error.problem })
  if (error instanceof FileError) {
    const { key, phase } = error.problem
    const where = phase ? t('program.phase', { n: phase }) : t('programs.file.program')
    return t(`programs.file.${key}`, { ...error.problem, where })
  }
  return describeError(error)
}

async function importFile(): Promise<void> {
  const chosenFile = file.value?.files?.[0]
  if (!chosenFile) return
  problem.value = null
  try {
    copied(await importProgram(chosenFile))
  } catch (error) {
    problem.value = describeImport(error)
  } finally {
    if (file.value) file.value.value = ''
  }
}

// the list follows a program that was renamed elsewhere
watch(runningId, () => void load())
</script>

<template>
  <div class="programs" :class="{ picked: chosen !== null }">
    <aside class="list">
      <div v-if="auth.mayOperate" class="tools">
        <button type="button" class="btn primary" data-test="new-program" @click="pick('new')">
          <Plus aria-hidden="true" />{{ t('programs.new') }}
        </button>
        <button type="button" class="btn" data-test="import-program" @click="file?.click()">
          <Upload aria-hidden="true" />{{ t('programs.import') }}
        </button>
        <input
          ref="file"
          type="file"
          accept=".json,.csv,application/json,text/csv"
          class="visually-hidden"
          tabindex="-1"
          data-test="program-file"
          @change="importFile"
        />
      </div>
      <p class="hint">{{ summary }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <label class="search">
        <Search aria-hidden="true" />
        <input
          v-model="search"
          class="input"
          type="search"
          :placeholder="t('programs.search')"
          :aria-label="t('programs.search')"
        />
      </label>
      <nav :aria-label="t('pages.programs.title')">
        <ul>
          <li v-for="p in shown" :key="p.id">
            <a
              :href="`/programs?id=${p.id}`"
              class="item"
              :class="{ active: program?.id === p.id && !creating }"
              :aria-current="program?.id === p.id ? 'page' : undefined"
              @click.prevent="pick(p.id)"
            >
              <span class="name">
                {{ p.name }}
                <span v-if="p.id === runningId" class="badge">{{ t('programs.running') }}</span>
              </span>
              <span class="hint">{{ days(p) }}</span>
            </a>
          </li>
        </ul>
        <p v-if="programs && !shown.length" class="hint empty">
          {{
            search
              ? t('programs.noMatch')
              : t(auth.mayOperate ? 'programs.none' : 'programs.noneYet')
          }}
        </p>
      </nav>
    </aside>

    <div class="detail">
      <button v-if="chosen !== null" type="button" class="btn ghost back" @click="pick(null)">
        <ArrowLeft aria-hidden="true" />{{ t('programs.back') }}
      </button>
      <ProgramEditor
        v-if="creating || program"
        :key="editorKey"
        :program="creating ? null : program"
        :initial="initial"
        :run="run"
        @saved="saved"
        @removed="removed"
        @copied="copied"
      />
    </div>
  </div>
</template>

<style scoped>
.programs {
  display: grid;
  grid-template-columns: minmax(220px, 270px) minmax(0, 1fr);
  align-items: start;
  gap: 24px;
}

.list {
  display: grid;
  gap: 10px;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.search {
  position: relative;
  display: flex;
  align-items: center;
}

.search .lucide {
  position: absolute;
  left: 12px;
  color: var(--ink-3);
}

.search .input {
  padding-left: 38px;
}

nav ul {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.item {
  display: grid;
  gap: 2px;
  padding: 10px 12px;
  border-radius: var(--radius);
  color: var(--ink);
  text-decoration: none;
}

.item:hover {
  background: var(--surface);
  color: var(--ink);
}

.item.active {
  background: var(--surface);
  box-shadow:
    inset 3px 0 0 var(--accent),
    var(--shadow);
}

.name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.badge {
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.empty {
  padding: 10px 12px;
}

.back {
  display: none;
}

@media (width < 900px) {
  .programs {
    grid-template-columns: minmax(0, 1fr);
  }

  .picked .list {
    display: none;
  }

  .programs:not(.picked) .detail {
    display: none;
  }

  .back {
    display: inline-flex;
    justify-self: start;
    margin-bottom: 8px;
    padding-left: 4px;
  }
}
</style>
