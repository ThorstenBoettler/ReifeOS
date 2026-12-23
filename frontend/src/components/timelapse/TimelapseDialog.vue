<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Watch a timelapse and make a video of it. The player paints the pictures on a canvas
  exactly as they will be in the video, with day and time in the corner if wanted.
-->
<script setup lang="ts">
import { Clapperboard, Download, Pause, Play, Share2 } from '@lucide/vue'
import {
  DialogClose,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'
import { computed, onBeforeUnmount, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import { save } from '@/components/events/download'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'

import { fit, Frames, paint } from './frames'
import {
  dayOf,
  DEFAULT_SPEED,
  END_HOLD_S,
  fileName,
  SPEEDS,
  useTimelapseText,
  type Picture,
  type Speed,
  type Timelapse,
} from './timelapse'
import { makeVideo, method, type Video } from './video'

const props = defineProps<{ timelapse: Timelapse }>()
const open = defineModel<boolean>('open', { required: true })

const { t } = useI18n()
const format = useFormat()
const text = useTimelapseText()
const describeError = useErrorText()
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const how = method()

const pictures = shallowRef<Picture[]>([])
const problem = ref<string | null>(null)
const index = ref(0)
const playing = ref(false)
const speed = ref<Speed>(DEFAULT_SPEED)
const stamped = ref(true)

let frames: Frames | null = null
/** Counts what was asked to be shown; a late picture that nobody waits for is dropped. */
let asked = 0

const last = computed(() => pictures.value.length - 1)
const length = computed(() => text.length(pictures.value.length / speed.value + END_HOLD_S))

/** "Tag 12, 3. Jan., 14:00" for the picture at `at`. */
function stamp(at: number): string {
  const { taken_at } = pictures.value[at]!
  return t('timelapse.stamp', {
    day: dayOf(props.timelapse.started_at, taken_at),
    time: format.dayTime(taken_at),
  })
}
const label = (at: number) => (stamped.value ? stamp(at) : null)

async function show(at: number): Promise<void> {
  if (!frames) return
  const mine = ++asked
  try {
    const bitmap = await frames.get(at)
    if (mine !== asked || !bitmap || !canvas.value) return
    if (canvas.value.width !== (bitmap.width & ~1)) fit(canvas.value, bitmap)
    paint(canvas.value, bitmap, label(at))
    problem.value = null
  } catch (error) {
    if (mine !== asked) return
    playing.value = false
    problem.value = describeError(error)
  }
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, Math.max(0, ms)))

async function play(): Promise<void> {
  if (index.value >= last.value) index.value = 0
  playing.value = true
  let due = performance.now()
  while (playing.value && open.value) {
    await show(index.value) // as soon as it is there: a slow WLAN slows the film down
    due = Math.max(due + 1000 / speed.value, performance.now())
    await pause(due - performance.now())
    if (!playing.value) return
    if (index.value >= last.value) playing.value = false
    else index.value++
  }
}

function toggle(): void {
  if (playing.value) playing.value = false
  else void play()
}

function seek(event: Event): void {
  playing.value = false
  index.value = Number((event.target as HTMLInputElement).value)
  void show(index.value)
}
watch(stamped, () => void show(index.value))

async function load(): Promise<void> {
  close()
  problem.value = null
  try {
    pictures.value = unwrap(
      await api.GET('/api/timelapses/{timelapse_id}/pictures', {
        params: { path: { timelapse_id: props.timelapse.id } },
      }),
    )
  } catch (error) {
    problem.value = describeError(error)
    return
  }
  if (!pictures.value.length || !open.value) return
  frames = new Frames(
    props.timelapse.id,
    pictures.value.map(({ number }) => number),
  )
  index.value = last.value // how it looks now, until someone presses play
  await show(index.value)
}

function close(): void {
  playing.value = false
  asked++
  frames?.close()
  frames = null
  cancel()
  drop()
}

// --- the video ---------------------------------------------------------------------------

const making = ref<number | null>(null)
const failed = ref<string | null>(null)
const video = shallowRef<{ file: File; url: string } | null>(null)
let abort: AbortController | null = null

async function make(): Promise<void> {
  playing.value = false
  failed.value = null
  making.value = 0
  abort = new AbortController()
  const { signal } = abort
  const own = new Frames(
    props.timelapse.id,
    pictures.value.map(({ number }) => number),
  )
  try {
    const made = await makeVideo({
      frames: own,
      speed: speed.value,
      label,
      signal,
      progress: (done) => (making.value = done),
    })
    if (!signal.aborted) keep(made)
  } catch (error) {
    if (!signal.aborted) failed.value = t('timelapse.failed', { reason: describeError(error) })
  } finally {
    own.close()
    if (!signal.aborted) making.value = null
  }
}

function keep({ blob, extension }: Video): void {
  const file = new File([blob], fileName(props.timelapse, extension), { type: blob.type })
  video.value = { file, url: URL.createObjectURL(file) }
}

function cancel(): void {
  abort?.abort()
  abort = null
  making.value = null
}

function drop(): void {
  if (video.value) URL.revokeObjectURL(video.value.url)
  video.value = null
  failed.value = null
}

/** The phone's own sheet: into the photos, to WhatsApp. Only over HTTPS. */
const shareable = computed(
  () => video.value !== null && (navigator.canShare?.({ files: [video.value.file] }) ?? false),
)
async function share(): Promise<void> {
  if (!video.value) return
  try {
    await navigator.share({ files: [video.value.file] })
  } catch (error) {
    // closing the sheet is no failure
    if ((error as Error).name !== 'AbortError') failed.value = describeError(error)
  }
}

// last, because it runs at once and needs everything above
watch(
  () => open.value && props.timelapse.id,
  (id) => (id ? void load() : close()),
  { immediate: true, flush: 'post' },
)
onBeforeUnmount(close)
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogOverlay class="dialog-overlay" />
      <DialogContent
        class="dialog panel timelapse-dialog"
        data-test="timelapse-dialog"
        :aria-describedby="''"
      >
        <DialogTitle class="title">{{ timelapse.name }}</DialogTitle>
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>

        <template v-if="video">
          <video
            class="screen"
            :src="video.url"
            controls
            autoplay
            muted
            playsinline
            data-test="video"
          />
          <p class="hint" role="status">
            {{ t('timelapse.ready', { size: format.size(video.file.size) }) }}
          </p>
          <p v-if="failed" class="problem" role="alert">{{ failed }}</p>
          <div class="buttons">
            <button type="button" class="btn ghost again" data-test="video-again" @click="drop">
              {{ t('timelapse.again') }}
            </button>
            <DialogClose class="btn">{{ t('timelapse.close') }}</DialogClose>
            <button v-if="shareable" type="button" class="btn" @click="share">
              <Share2 aria-hidden="true" />{{ t('timelapse.share') }}
            </button>
            <button
              type="button"
              class="btn primary"
              data-test="video-save"
              @click="save(video.file, video.file.name)"
            >
              <Download aria-hidden="true" />{{ t('timelapse.save') }}
            </button>
          </div>
        </template>

        <template v-else>
          <canvas
            ref="canvas"
            class="screen"
            width="640"
            height="480"
            role="img"
            :aria-label="pictures.length ? stamp(index) : timelapse.name"
            data-test="screen"
          />
          <div class="player">
            <button
              type="button"
              class="btn"
              :disabled="!pictures.length || making !== null"
              :aria-label="playing ? t('timelapse.pause') : t('timelapse.play')"
              data-test="play"
              @click="toggle"
            >
              <Pause v-if="playing" aria-hidden="true" />
              <Play v-else aria-hidden="true" />
            </button>
            <input
              type="range"
              min="0"
              :max="Math.max(0, last)"
              :value="index"
              :disabled="!pictures.length || making !== null"
              :aria-label="t('timelapse.slider')"
              :aria-valuetext="pictures.length ? stamp(index) : undefined"
              data-test="slider"
              @input="seek"
            />
          </div>
          <p v-if="pictures.length" class="hint where" data-test="where">
            <span>{{ stamp(index) }}</span>
            <span>{{ t('timelapse.position', { n: index + 1, count: pictures.length }) }}</span>
          </p>

          <fieldset class="options" :disabled="making !== null">
            <legend class="label">{{ t('timelapse.speed') }}</legend>
            <ChoiceGroup
              v-model="speed"
              :label="t('timelapse.speed')"
              :options="SPEEDS.map((value) => ({ value, label: t(`timelapse.speeds.${value}`) }))"
              :disabled="making !== null"
              row
            />
            <label class="stamp">
              <ToggleSwitch v-model="stamped" :disabled="making !== null" data-test="stamped" />
              {{ t('timelapse.showStamp') }}
            </label>
          </fieldset>

          <div v-if="making !== null" class="making" role="status">
            <progress :value="making" max="1" />
            <span>{{ t('timelapse.making', { percent: Math.floor(making * 100) }) }}</span>
          </div>
          <p v-if="failed" class="problem" role="alert">{{ failed }}</p>
          <p v-if="how === 'record'" class="hint" data-test="real-time">
            {{ t('timelapse.makeHintRecord') }}
          </p>
          <p v-else-if="how === null" class="hint">{{ t('timelapse.unsupported') }}</p>

          <div class="buttons">
            <button
              v-if="making !== null"
              type="button"
              class="btn"
              data-test="video-cancel"
              @click="cancel"
            >
              {{ t('timelapse.cancel') }}
            </button>
            <template v-else>
              <DialogClose class="btn">{{ t('timelapse.close') }}</DialogClose>
              <button
                type="button"
                class="btn primary"
                :disabled="!pictures.length || how === null"
                data-test="video-make"
                @click="make"
              >
                <Clapperboard aria-hidden="true" />{{ t('timelapse.make', { length }) }}
              </button>
            </template>
          </div>
        </template>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.timelapse-dialog {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  width: min(96vw, 680px);
  max-height: calc(100dvh - 24px);
  overflow-y: auto;
}

.timelapse-dialog .title,
.timelapse-dialog .problem,
.timelapse-dialog .hint {
  margin: 0;
}

.title {
  overflow-wrap: anywhere;
}

.screen {
  display: block;
  width: 100%;
  height: auto;
  /* what is below it stays in view, also on a low screen */
  max-height: max(240px, calc(100dvh - 28rem));
  object-fit: contain;
  border-radius: var(--radius);
  background: #000;
}

video.screen {
  max-height: max(200px, calc(100dvh - 14rem));
}

.player {
  display: flex;
  align-items: center;
  gap: 12px;
}

.player .btn {
  flex: none;
  width: 44px;
  padding: 0;
}

.player input {
  flex: 1;
  min-width: 0;
  accent-color: var(--accent);
}

.where {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 2px 12px;
}

.options {
  display: grid;
  gap: 6px;
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.options legend {
  padding: 0;
  margin-bottom: 4px;
}

.stamp {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
  cursor: pointer;
}

.making {
  display: grid;
  gap: 6px;
}

.making progress {
  width: 100%;
  height: 10px;
  accent-color: var(--accent);
}

.timelapse-dialog .buttons {
  flex-wrap: wrap;
  margin-top: 4px;
}

.again {
  margin-right: auto;
}
</style>
