<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  One aging program to change (mockup 2): name, description and phases, saved together
  from the bar for unsaved changes. Changes to the running program take effect at once
  for its current phase and from their start for later ones (step 4.5, see the service).
  A viewer can only read and export it.
-->
<script setup lang="ts">
import { ChevronDown, Copy, Download, Info, Square, Trash2 } from '@lucide/vue'
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuPortal,
  DropdownMenuRoot,
  DropdownMenuTrigger,
} from 'reka-ui'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import { save as saveFile } from '@/components/events/download'
import type { Outcome } from '@/components/form/outcome'
import UnsavedBar from '@/components/form/UnsavedBar.vue'
import { useDraft } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'
import type { Status } from '@/stores/live'

import { createProgram } from './create'
import { toCsv } from './csv'
import { toJson } from './json'
import PhaseTable from './PhaseTable.vue'
import { usePhaseText, type Program, type ProgramDraft } from './phases'
import StartDialog from './StartDialog.vue'

const props = defineProps<{
  /** The stored program; `null` for a new one, which starts from `initial`. */
  program: Program | null
  initial?: ProgramDraft
  run: NonNullable<Status['program']> | null
}>()
const emit = defineEmits<{ saved: [program: Program]; removed: []; copied: [program: Program] }>()
const { t } = useI18n()
const auth = useAuthStore()
const text = usePhaseText()
const format = useFormat()
const describeError = useErrorText()

const { saved, draft, dirty, take, discard } = useDraft<ProgramDraft>()
const busy = ref(false)
const outcome = ref<Outcome | null>(null)
const problem = ref<string | null>(null)
const removing = ref(false)
const stopping = ref(false)
let fade: ReturnType<typeof setTimeout> | undefined

function fromProgram(program: Program): ProgramDraft {
  return { name: program.name, description: program.description, phases: program.phases }
}

watch(
  () => props.program,
  (program, before) => {
    // a new list from the service does not throw away what is being changed
    if (program && dirty.value && program.id === before?.id) return
    if (program) take(fromProgram(program))
    else if (props.initial) {
      take(props.initial)
      // a new program is unsaved from the start
      saved.value = { name: '', description: '', phases: [] }
    }
  },
  { immediate: true },
)

const isNew = computed(() => props.program === null)
const running = computed(() =>
  props.run?.running && props.program && props.run.program_id === props.program.id
    ? props.run
    : null,
)
const current = computed(() => (running.value ? (running.value.phase ?? 1) - 1 : null))
const summary = computed(() =>
  isNew.value ? t('programs.newUnsaved') : text.changes(saved.value, draft.value),
)
const days = computed(() => {
  const hours = (draft.value?.phases ?? []).reduce((sum, p) => sum + p.duration_hours, 0)
  return Math.ceil(hours / 24)
})

/** "Läuft seit 12. Dez., 14:00, gerade in Phase 3 (Tag 4 von 10). …" */
const runText = computed(() => {
  const r = running.value
  if (!r) return ''
  const phase = r.phases[(r.phase ?? 1) - 1]
  const where =
    phase && r.hour
      ? phase.duration_hours % 24 === 0
        ? t('program.dayOf', {
            day: Math.floor((r.hour - 1) / 24) + 1,
            days: phase.duration_hours / 24,
          })
        : t('program.hourOf', { hour: r.hour, hours: phase.duration_hours })
      : ''
  return t('programs.runningSince', {
    since: format.dayTime(r.started_at),
    n: r.phase ?? r.start_phase,
    where,
  })
})

function flash(next: Outcome): void {
  clearTimeout(fade)
  outcome.value = next
  if (next.ok) fade = setTimeout(() => (outcome.value = null), 6000)
}

async function save(): Promise<void> {
  if (!draft.value) return
  const body = { ...draft.value, name: draft.value.name.trim() }
  const what = summary.value
  busy.value = true
  try {
    const program = props.program
      ? unwrap(
          await api.PUT('/api/programs/{program_id}', {
            params: { path: { program_id: props.program.id } },
            body,
          }),
        )
      : unwrap(await api.POST('/api/programs', { body }))
    take(fromProgram(program))
    flash({ ok: true, text: t('form.saved', { what }) })
    emit('saved', program)
  } catch (error) {
    flash({ ok: false, text: describeError(error) })
  } finally {
    busy.value = false
  }
}

function drop(): void {
  outcome.value = null
  // a new program that is dropped is gone
  if (isNew.value) {
    take(saved.value!)
    emit('removed')
  } else discard()
}

async function copy(): Promise<void> {
  if (!props.program) return
  problem.value = null
  const ending = t('programs.copyName', { name: '' })
  try {
    emit(
      'copied',
      await createProgram(fromProgram(props.program), (n) => (n === 1 ? ending : `${ending} ${n}`)),
    )
  } catch (error) {
    problem.value = describeError(error)
  }
}

function exportJson(): void {
  if (!props.program) return
  const blob = new Blob([toJson(props.program)], { type: 'application/json' })
  saveFile(blob, `${props.program.name}.json`)
}

function exportCsv(): void {
  if (!props.program) return
  const blob = new Blob([toCsv(props.program.phases)], { type: 'text/csv;charset=utf-8' })
  saveFile(blob, `${props.program.name}.csv`)
}

async function remove(): Promise<void> {
  if (!props.program) return
  busy.value = true
  problem.value = null
  try {
    unwrap(
      await api.DELETE('/api/programs/{program_id}', {
        params: { path: { program_id: props.program.id } },
      }),
    )
    removing.value = false
    take(fromProgram(props.program))
    emit('removed')
  } catch (error) {
    problem.value = describeError(error)
    removing.value = false
  } finally {
    busy.value = false
  }
}

async function stop(): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    unwrap(await api.DELETE('/api/program-run'))
    stopping.value = false
  } catch (error) {
    problem.value = describeError(error)
    stopping.value = false
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section v-if="draft" class="editor panel" data-test="program-editor">
    <header class="top">
      <div class="names">
        <input
          v-model="draft.name"
          class="title"
          maxlength="100"
          :readonly="!auth.mayOperate"
          :aria-label="t('programs.name')"
          :placeholder="t('programs.name')"
          data-test="program-name"
        />
        <textarea
          v-if="auth.mayOperate || draft.description"
          v-model="draft.description"
          :readonly="!auth.mayOperate"
          class="about"
          rows="1"
          maxlength="5000"
          :aria-label="t('programs.description')"
          :placeholder="t('programs.descriptionHint')"
        ></textarea>
        <p class="hint">
          {{
            t(
              'programs.length',
              { days: t('program.days', days), phases: draft.phases.length },
              draft.phases.length,
            )
          }}
        </p>
      </div>
      <div v-if="program" class="actions">
        <StartDialog v-if="auth.mayOperate" :program="program" :run="run" :disabled="dirty" />
        <button
          v-if="running && auth.mayOperate"
          type="button"
          class="btn"
          data-test="stop-program"
          @click="stopping = true"
        >
          <Square aria-hidden="true" />{{ t('programs.stop') }}
        </button>
        <button
          v-if="auth.mayOperate"
          type="button"
          class="btn"
          data-test="copy-program"
          @click="copy"
        >
          <Copy aria-hidden="true" />{{ t('programs.copy') }}
        </button>
        <DropdownMenuRoot>
          <DropdownMenuTrigger class="btn" data-test="export-program">
            <Download aria-hidden="true" />{{ t('programs.export') }}
            <ChevronDown aria-hidden="true" />
          </DropdownMenuTrigger>
          <DropdownMenuPortal>
            <DropdownMenuContent
              class="menu panel"
              align="start"
              :side-offset="4"
              :collision-padding="8"
            >
              <DropdownMenuItem class="item" @select="exportJson">
                <span>
                  {{ t('programs.exportJson') }}
                  <span class="hint">{{ t('programs.exportJsonHint') }}</span>
                </span>
              </DropdownMenuItem>
              <DropdownMenuItem class="item" @select="exportCsv">
                <span>
                  {{ t('programs.exportCsv') }}
                  <span class="hint">{{ t('programs.exportCsvHint') }}</span>
                </span>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenuPortal>
        </DropdownMenuRoot>
        <button
          v-if="auth.mayOperate"
          type="button"
          class="btn ghost"
          :aria-label="t('programs.remove')"
          data-test="remove-program"
          @click="removing = true"
        >
          <Trash2 aria-hidden="true" />
        </button>
      </div>
    </header>

    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <div v-if="running" class="note" data-test="run-note">
      <Info aria-hidden="true" />
      <p>{{ runText }} {{ auth.mayOperate ? t('programs.runningEdits') : '' }}</p>
    </div>

    <PhaseTable v-model="draft.phases" :current="current" :readonly="!auth.mayOperate" />

    <UnsavedBar
      :dirty="dirty"
      :summary="summary"
      :busy="busy"
      :outcome="outcome"
      @save="save"
      @discard="drop"
    />

    <AlertDialogRoot v-model:open="removing">
      <AlertDialogPortal>
        <AlertDialogOverlay class="dialog-overlay" />
        <AlertDialogContent class="dialog panel">
          <AlertDialogTitle class="title">
            {{ t('programs.removeTitle', { name: program?.name }) }}
          </AlertDialogTitle>
          <AlertDialogDescription class="text">
            {{ running ? t('programs.removeRunning') : t('programs.removeText') }}
          </AlertDialogDescription>
          <div class="buttons">
            <AlertDialogCancel class="btn">{{ t('overview.cancel') }}</AlertDialogCancel>
            <AlertDialogAction
              class="btn primary"
              :disabled="busy"
              data-test="remove-confirm"
              @click.prevent="remove"
            >
              <Trash2 aria-hidden="true" />{{ t('programs.remove') }}
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialogPortal>
    </AlertDialogRoot>

    <AlertDialogRoot v-model:open="stopping">
      <AlertDialogPortal>
        <AlertDialogOverlay class="dialog-overlay" />
        <AlertDialogContent class="dialog panel">
          <AlertDialogTitle class="title">
            {{ t('programs.stopTitle', { name: program?.name }) }}
          </AlertDialogTitle>
          <AlertDialogDescription class="text">{{ t('programs.stopText') }}</AlertDialogDescription>
          <div class="buttons">
            <AlertDialogCancel class="btn">{{ t('overview.cancel') }}</AlertDialogCancel>
            <AlertDialogAction
              class="btn primary"
              :disabled="busy"
              data-test="stop-confirm"
              @click.prevent="stop"
            >
              <Square aria-hidden="true" />{{ t('programs.stop') }}
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialogPortal>
    </AlertDialogRoot>
  </section>
</template>

<style scoped>
.editor {
  display: grid;
  gap: 16px;
  min-width: 0;
  padding: 20px 22px;
}

.top {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px 20px;
}

.names {
  display: grid;
  flex: 1 1 300px;
  gap: 2px;
  min-width: 0;
}

.title,
.about {
  width: 100%;
  margin: 0 -6px;
  padding: 2px 6px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--ink);
  font: inherit;
}

.title {
  font-size: 24px;
  font-weight: 650;
}

.about {
  color: var(--ink-2);
  font-size: 14px;
  field-sizing: content;
  resize: none;
}

.title:not(:read-only):hover,
.about:not(:read-only):hover {
  border-color: var(--line);
}

.title:focus-visible,
.about:focus-visible {
  border-color: var(--accent);
  outline: none;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.note {
  display: flex;
  gap: 10px;
  padding: 12px 16px;
  border-radius: var(--radius);
  background: var(--surface-2);
  font-size: 14px;
}

.note .lucide {
  flex: none;
  margin-top: 2px;
  color: var(--accent);
}

@media (width < 560px) {
  .editor {
    padding: 16px 12px;
  }

  .title {
    font-size: 20px;
  }
}
</style>
