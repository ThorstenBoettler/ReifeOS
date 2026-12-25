<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Regelung": everything of Pi-Ager's settings page that is about the control
  (mode, setpoints, switching points, fans, light, UV, defrosting, monitoring). Changes
  wait in the bar for unsaved changes until they are saved together; the bar says whether
  that worked. A running program's hint appears as soon as a value it sets is changed.
-->
<script setup lang="ts">
import { Info } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import type { Outcome } from '@/components/form/outcome'
import UnsavedBar from '@/components/form/UnsavedBar.vue'
import {
  CONTROL_SECTIONS,
  PHASE_PATHS,
  type Section,
  type SectionKey,
  type Values,
} from '@/components/settings/fields'
import { useProgramHint } from '@/components/settings/programHint'
import SettingsField from '@/components/settings/SettingsField.vue'
import { useChangeSummary } from '@/components/settings/summary'
import { mergePatch, useDraft } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'
import { useServiceText } from '@/composables/useServiceText'
import { useLive } from '@/stores/live'

type Patch = Omit<components['schemas']['SettingsChange'], 'program_phase'>

const { t } = useI18n()
const serviceText = useServiceText()
const describeError = useErrorText()
const live = useLive()
const program = useProgramHint(computed(() => live.status))
const summarize = useChangeSummary(CONTROL_SECTIONS)

const { saved, draft, dirty, paths, take, discard } = useDraft<Values>()
const answered = ref<{ problems: string[]; problems_en: string[] }>()
const problems = computed(() => {
  const { problems = [], problems_en = [] } = answered.value ?? {}
  return problems.map((german, index) => serviceText(german, problems_en[index] ?? german))
})
const loadError = ref<string | null>(null)
const busy = ref(false)
const outcome = ref<Outcome | null>(null)
const inPhase = ref(false)
let fade: ReturnType<typeof setTimeout> | undefined

async function load(): Promise<void> {
  loadError.value = null
  try {
    const answer = unwrap(await api.GET('/api/settings'))
    take(answer.values)
    answered.value = answer
  } catch (error) {
    loadError.value = describeError(error)
  }
}
onMounted(load)

const summary = computed(() => summarize(paths.value, saved.value, draft.value))
const phaseChanged = computed(() => paths.value.some((path) => PHASE_PATHS.includes(path)))
const programHint = computed(() => (phaseChanged.value ? program.hint.value : ''))

/** Sends the changes, and `extra` (e.g. a part to set up with its defaults). */
async function save(extra: Patch = {}): Promise<void> {
  const patch = { ...(mergePatch(saved.value, draft.value) as Patch | undefined), ...extra }
  busy.value = true
  clearTimeout(fade)
  try {
    const answer = unwrap(
      await api.PATCH('/api/settings', {
        body: { ...patch, program_phase: inPhase.value && programHint.value !== '' },
      }),
    )
    const what = answer.changed ? summary.value : ''
    const phase = inPhase.value && programHint.value ? ` ${program.savedLabel.value}` : ''
    take(answer.values)
    answered.value = answer
    inPhase.value = false
    outcome.value = {
      ok: true,
      text: (what ? t('form.saved', { what }) : t('form.savedSame')) + phase,
    }
    fade = setTimeout(() => (outcome.value = null), 6000)
  } catch (error) {
    outcome.value = { ok: false, text: describeError(error) }
  } finally {
    busy.value = false
  }
}

function setUp(part: SectionKey): void {
  void save({ [part]: {} })
}

function drop(): void {
  discard()
  outcome.value = null
  inPhase.value = false
}

/** Sections whose part is stored; a missing part shows its set-up once. */
const shown = computed(() => {
  const values = draft.value
  if (!values) return []
  const seen = new Set<SectionKey>()
  return CONTROL_SECTIONS.flatMap((section: Section) => {
    const missing = values[section.part] === null
    if (missing && seen.has(section.part)) return []
    seen.add(section.part)
    return [{ section, missing, fields: section.fields.filter((f) => !f.when || f.when(values)) }]
  })
})
</script>

<template>
  <div class="settings">
    <p v-if="loadError" class="problem" role="alert">
      {{ loadError }}
      <button type="button" class="btn sm" @click="load">{{ t('form.retry') }}</button>
    </p>

    <div v-if="program.run.value" class="note panel" data-test="program-note">
      <Info aria-hidden="true" />
      <p>
        {{
          t('settings.program.running', {
            name: program.run.value.program_name,
            n: program.phase.value,
          })
        }}
      </p>
    </div>
    <ul v-if="problems.length" class="problems panel" role="alert">
      <li v-for="text in problems" :key="text" class="problem">{{ text }}</li>
    </ul>

    <template v-if="draft">
      <section
        v-for="{ section, missing, fields } in shown"
        :key="section.key"
        class="panel"
        :aria-labelledby="`section-${section.key}`"
        :data-test="`section-${section.key}`"
      >
        <header class="panel-h">
          <h2 :id="`section-${section.key}`">
            {{ t(missing ? `settings.parts.${section.part}` : `settings.sections.${section.key}`) }}
          </h2>
        </header>
        <div v-if="missing" class="missing">
          <p class="hint">{{ t(`settings.missing.${section.part}`) }}</p>
          <button
            type="button"
            class="btn"
            :disabled="busy"
            :data-test="`set-up-${section.part}`"
            @click="setUp(section.part)"
          >
            {{ t('settings.setUp') }}
          </button>
        </div>
        <div v-else class="fields">
          <SettingsField v-for="field in fields" :key="field.path" :field="field" :values="draft" />
        </div>
      </section>
    </template>

    <UnsavedBar
      v-model:in-phase="inPhase"
      :dirty="dirty"
      :summary="summary"
      :busy="busy"
      :outcome="outcome"
      :program-hint="programHint"
      :phase-label="program.phaseLabel.value"
      @save="save()"
      @discard="drop"
    />
  </div>
</template>

<style scoped>
.settings {
  display: grid;
  gap: 18px;
  max-width: 820px;
}

.note {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 16px;
  background: var(--surface-2);
}

.note .lucide {
  flex: none;
  margin-top: 2px;
  color: var(--accent);
}

.problems {
  display: grid;
  gap: 6px;
  padding: 12px 16px;
}

.missing {
  display: grid;
  justify-items: start;
  gap: 12px;
  padding: 10px 20px 20px;
}

.fields {
  display: grid;
  padding: 2px 20px 6px;
}

@media (width < 560px) {
  .fields {
    padding: 2px 14px 6px;
  }
}
</style>
