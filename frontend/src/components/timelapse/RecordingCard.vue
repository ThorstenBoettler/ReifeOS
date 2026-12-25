<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The recording: start one or see how the one that runs is doing, and how often there is a
  picture. The interval and the switch count at once, there is nothing to save.
-->
<script setup lang="ts">
import { Camera, CircleAlert, Play, Square, Video } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useAction } from '@/components/form/useAction'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'
import { useAuthStore } from '@/stores/auth'
import { useLiveStore } from '@/stores/live'

import {
  DEFAULT_SPEED,
  INTERVALS,
  OFTEN_MIN,
  picturesIn,
  pictureUrl,
  typicalBytes,
  useTimelapseText,
  type Timelapse,
  type Timelapses,
} from './timelapse'

const props = defineProps<{
  state: Timelapses
  /** A picture is being taken right now. */
  taking: boolean
}>()
const emit = defineEmits<{ changed: [state: Timelapses]; watch: [timelapse: Timelapse] }>()

const { t } = useI18n()
const serviceText = useServiceText()
const format = useFormat()
const text = useTimelapseText()
const live = useLiveStore()
const auth = useAuthStore()

const recording = computed(() => props.state.recording)
const program = computed(() => live.status?.program ?? null)
const interval = computed(() => props.state.settings.interval_min ?? 60)
const withProgram = computed(() => props.state.settings.with_program ?? false)
/** The usual intervals, and the one that is set if it is another. */
const intervals = computed(() =>
  [...new Set<number>([...INTERVALS, interval.value])].sort((a, b) => a - b),
)

const estimate = computed(() => {
  const pictures = picturesIn(28, interval.value)
  return t('timelapse.estimate', {
    pictures: format.grams(pictures),
    size: format.size(pictures * typicalBytes(props.state.timelapses)),
    length: text.length(pictures / DEFAULT_SPEED),
  })
})

const name = ref('')
const defaultName = computed(
  () =>
    program.value?.program_name ??
    t('timelapse.defaultName', { date: format.date(Date.now() / 1000) }),
)

const starting = useAction()
async function start(): Promise<void> {
  await starting.run(async () => {
    const body = { name: name.value.trim() }
    emit('changed', unwrap(await api.POST('/api/timelapses', { body })))
    name.value = ''
  })
}

const stopping = useAction()
const asking = ref(false)
async function stop(): Promise<void> {
  const id = recording.value?.id
  if (id === undefined) return
  const done = await stopping.run(async () => {
    const path = { timelapse_id: id }
    emit(
      'changed',
      unwrap(await api.POST('/api/timelapses/{timelapse_id}/stop', { params: { path } })),
    )
  })
  if (done) asking.value = false
}

const saving = useAction()
async function configure(change: { interval_min?: number; with_program?: boolean }): Promise<void> {
  await saving.run(async () => {
    const body = { ...props.state.settings, ...change }
    emit('changed', unwrap(await api.PUT('/api/timelapses/settings', { body })))
  })
}

function choose(event: Event): void {
  void configure({ interval_min: Number((event.target as HTMLSelectElement).value) })
}
</script>

<template>
  <section class="panel" aria-labelledby="recording-title">
    <div class="panel-h">
      <h2 id="recording-title">{{ t('timelapse.recording') }}</h2>
    </div>
    <div class="body">
      <p class="hint about">{{ t('timelapse.about') }}</p>

      <p v-if="!state.camera" class="none" data-test="timelapse-none">
        <Camera aria-hidden="true" />
        <span>
          {{ t('webcam.none') }}
          <RouterLink v-if="auth.isAdmin" to="/settings/hardware">{{
            t('webcam.toHardware')
          }}</RouterLink>
        </span>
      </p>

      <div v-if="recording" class="now" data-test="recording">
        <button
          v-if="recording.last_number"
          type="button"
          class="picture"
          :aria-label="t('timelapse.watchOf', { name: recording.name })"
          @click="emit('watch', recording)"
        >
          <img :src="pictureUrl(recording.id, recording.last_number)" alt="" />
        </button>
        <div v-else class="picture"><Camera aria-hidden="true" /></div>
        <div class="text">
          <h3>
            {{ recording.name }}
            <span class="badge running">{{ t('timelapse.running') }}</span>
          </h3>
          <p>
            {{ t('timelapse.pictures', recording.pictures)
            }}<template v-if="recording.last_at"
              >, {{ t('timelapse.last', { time: format.dayTime(recording.last_at) }) }}</template
            >
          </p>
          <p v-if="taking" class="hint" role="status">{{ t('timelapse.taking') }}</p>
          <p v-else-if="state.problem" class="problem trouble" data-test="recording-problem">
            <CircleAlert aria-hidden="true" />
            <span>{{
              t('timelapse.problem', {
                problem: serviceText(state.problem, state.problem_en ?? state.problem),
              })
            }}</span>
          </p>
          <p v-else-if="state.next_at" class="hint">
            {{ t('timelapse.next', { time: format.dayTime(state.next_at) }) }}
          </p>
          <p class="hint">
            {{
              recording.run_id === null
                ? t('timelapse.untilStopped')
                : t('timelapse.belongsToProgram')
            }}
          </p>
          <div class="buttons">
            <button
              type="button"
              class="btn"
              :disabled="!recording.pictures"
              data-test="recording-watch"
              @click="emit('watch', recording)"
            >
              <Play aria-hidden="true" />{{ t('timelapse.watch') }}
            </button>
            <button
              v-if="auth.mayOperate"
              type="button"
              class="btn"
              data-test="recording-stop"
              @click="asking = true"
            >
              <Square aria-hidden="true" />{{ t('timelapse.stop') }}
            </button>
          </div>
        </div>
      </div>

      <p v-else-if="state.camera && !auth.mayOperate" class="hint idle" data-test="recording-idle">
        {{ t('timelapse.idle') }}
      </p>
      <form v-else-if="state.camera" class="new" @submit.prevent="start">
        <TextField
          id="timelapse-name"
          v-model="name"
          :label="t('timelapse.name')"
          :placeholder="defaultName"
          :hint="
            program
              ? t('timelapse.endsWithProgram', { name: program.program_name })
              : t('timelapse.untilStopped')
          "
        />
        <button
          type="submit"
          class="btn primary"
          :disabled="starting.busy.value"
          data-test="recording-start"
        >
          <Video aria-hidden="true" />{{ t('timelapse.start') }}
        </button>
      </form>
      <OutcomeLine :outcome="starting.outcome.value" />
    </div>

    <div v-if="auth.mayOperate" class="settings">
      <div class="interval">
        <label class="label" for="timelapse-interval">{{ t('timelapse.interval') }}</label>
        <select
          id="timelapse-interval"
          class="input"
          :value="interval"
          :disabled="saving.busy.value"
          data-test="timelapse-interval"
          @change="choose"
        >
          <option v-for="minutes in intervals" :key="minutes" :value="minutes">
            {{ text.interval(minutes) }}
          </option>
        </select>
      </div>
      <div class="option">
        <ToggleSwitch
          id="timelapse-program"
          :model-value="withProgram"
          :disabled="saving.busy.value"
          data-test="timelapse-program"
          @update:model-value="configure({ with_program: $event })"
        />
        <label for="timelapse-program">
          {{ t('timelapse.withProgram') }}
          <span class="hint">{{ t('timelapse.withProgramHint') }}</span>
        </label>
      </div>
      <p class="hint" data-test="timelapse-estimate">{{ estimate }}</p>
      <p v-if="interval < OFTEN_MIN" class="hint" data-test="timelapse-often">
        {{ t('timelapse.often', { n: picturesIn(1, interval) }) }}
      </p>
      <OutcomeLine :outcome="saving.outcome.value" />
    </div>

    <ConfirmDialog
      v-model:open="asking"
      :title="t('timelapse.stopTitle')"
      :text="t('timelapse.stopText', { name: recording?.name ?? '' })"
      :confirm="t('timelapse.stop')"
      :icon="Square"
      :busy="stopping.busy.value"
      :problem="stopping.outcome.value?.text"
      test-id="stop-recording"
      @confirm="stop"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 14px;
  padding: 6px 20px 18px;
}

.about {
  max-width: 44rem;
}

.none {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ink-2);
}

.new {
  display: grid;
  gap: 12px;
  justify-items: start;
  max-width: 28rem;
}

.new > :first-child {
  width: 100%;
}

.now {
  display: grid;
  grid-template-columns: minmax(0, 15rem) minmax(0, 1fr);
  gap: 14px 20px;
}

.picture {
  display: grid;
  place-items: center;
  align-self: start;
  width: 100%;
  aspect-ratio: 4 / 3;
  padding: 0;
  overflow: hidden;
  border: 0;
  border-radius: var(--radius);
  background: var(--surface-2);
  color: var(--ink-3);
}

button.picture {
  cursor: pointer;
}

.picture img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.text {
  display: grid;
  gap: 4px;
  align-content: start;
}

h3 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 16px;
  font-weight: 650;
  overflow-wrap: anywhere;
}

.badge {
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.trouble {
  display: flex;
  gap: 8px;
  font-size: 14px;
}

.trouble .lucide {
  margin-top: 1px;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}

.settings {
  display: grid;
  gap: 14px;
  padding: 16px 20px 18px;
  border-top: 1px solid var(--line);
}

.interval {
  display: grid;
  gap: 4px;
  max-width: 16rem;
}

.option {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.option label {
  display: grid;
  gap: 1px;
  padding-top: 2px;
  cursor: pointer;
}

@media (width < 560px) {
  .now {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
