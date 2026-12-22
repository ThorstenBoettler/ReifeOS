<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Starting a program, also from a later phase and hour ("Neu starten ab …", mockup 2).
  If another program runs, it ends first; the dialog says so.
-->
<script setup lang="ts">
import { Play, RotateCcw } from '@lucide/vue'
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
  DialogTrigger,
} from 'reka-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import NumberInput from '@/components/form/NumberInput.vue'
import { useErrorText } from '@/composables/useErrorText'
import type { Status } from '@/stores/live'

import { usePhaseText, type Program } from './phases'

const props = defineProps<{
  program: Program
  run: NonNullable<Status['program']> | null
  disabled?: boolean
}>()
const emit = defineEmits<{ started: [] }>()
const { t } = useI18n()
const text = usePhaseText()
const describeError = useErrorText()

const open = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)
const phase = ref(1)
const hour = ref<number | null>(1)

const running = computed(() => (props.run?.running ? props.run : null))
const again = computed(() => running.value?.program_id === props.program.id)
const hours = computed(() => props.program.phases[phase.value - 1]?.duration_hours ?? 1)

function start(next: boolean): void {
  open.value = next
  if (!next) return
  problem.value = null
  phase.value = again.value ? Math.min(running.value?.phase ?? 1, props.program.phases.length) : 1
  hour.value = 1
}

async function go(): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    if (running.value) unwrap(await api.DELETE('/api/program-run'))
    unwrap(
      await api.POST('/api/program-run', {
        body: {
          program_id: props.program.id,
          phase: phase.value,
          hour: Math.min(Math.max(1, hour.value ?? 1), hours.value),
        },
      }),
    )
    open.value = false
    emit('started')
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <DialogRoot :open="open" @update:open="start">
    <DialogTrigger class="btn" :disabled="disabled" data-test="start-program">
      <RotateCcw v-if="again" aria-hidden="true" />
      <Play v-else aria-hidden="true" />
      {{ again ? t('programs.restart') : t('programs.start') }}
    </DialogTrigger>
    <DialogPortal>
      <DialogOverlay class="dialog-overlay" />
      <DialogContent class="dialog panel">
        <DialogTitle class="title">
          {{ t('programs.startTitle', { name: program.name }) }}
        </DialogTitle>
        <DialogDescription class="text">
          {{
            running
              ? t('programs.startEnds', { name: running.program_name })
              : t('programs.startText')
          }}
        </DialogDescription>
        <div class="fields">
          <label class="field">
            <span class="label">{{ t('programs.startPhase') }}</span>
            <select v-model.number="phase" class="input" data-test="start-phase">
              <option v-for="(p, index) in program.phases" :key="index" :value="index + 1">
                {{ index + 1 }}. {{ text.name(p, index) }} ({{ text.duration(p.duration_hours) }})
              </option>
            </select>
          </label>
          <div class="field">
            <span class="label">{{ t('programs.startHour', { hours }) }}</span>
            <NumberInput
              v-model="hour"
              :label="t('programs.startHourLabel')"
              :min="1"
              :max="hours"
            />
          </div>
        </div>
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <div class="buttons">
          <DialogClose class="btn">{{ t('overview.cancel') }}</DialogClose>
          <button
            type="button"
            class="btn primary"
            :disabled="busy"
            data-test="start-confirm"
            @click="go"
          >
            <Play aria-hidden="true" />
            {{ t('programs.startNow') }}
          </button>
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.fields {
  display: grid;
  gap: 12px;
  margin-top: 16px;
}

.field {
  display: grid;
  gap: 4px;
}
</style>
