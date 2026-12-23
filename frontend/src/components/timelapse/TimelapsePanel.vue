<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Timelapses of the curing (0.5.0): record one, set how often, and watch what there is.
  The list loads again whenever the service has taken a picture or a program starts or ends.
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'

import { api, unwrap } from '@/api/client'
import { useErrorText } from '@/composables/useErrorText'
import { useLive } from '@/stores/live'

import RecordingCard from './RecordingCard.vue'
import type { Timelapse, Timelapses } from './timelapse'
import TimelapseDialog from './TimelapseDialog.vue'
import TimelapseList from './TimelapseList.vue'

/** For what the live connection does not tell (it was away, the card is full). */
const RELOAD_MS = 60_000

const describeError = useErrorText()
const live = useLive()

const state = shallowRef<Timelapses | null>(null)
const problem = ref<string | null>(null)
/** The one that is being watched. */
const watched = shallowRef<Timelapse | null>(null)
const watching = ref(false)

async function load(): Promise<void> {
  try {
    state.value = unwrap(await api.GET('/api/timelapses'))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}

function tick(): void {
  if (document.visibilityState === 'visible') void load()
}
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  void load()
  timer = setInterval(tick, RELOAD_MS)
  document.addEventListener('visibilitychange', tick)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', tick)
})

const taking = computed(() => live.status?.camera_light ?? false)
watch(taking, (now, before) => {
  if (before && !now) void load()
})
watch(
  () => live.event,
  (event) => {
    if (event?.kind.startsWith('timelapse_')) void load()
  },
)

function open(timelapse: Timelapse): void {
  watched.value = timelapse
  watching.value = true
}
</script>

<template>
  <div class="timelapses">
    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <template v-if="state">
      <RecordingCard :state="state" :taking="taking" @changed="state = $event" @watch="open" />
      <TimelapseList :state="state" @changed="state = $event" @watch="open" />
    </template>
    <TimelapseDialog v-if="watched" v-model:open="watching" :timelapse="watched" />
  </div>
</template>

<style scoped>
.timelapses {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
}
</style>
