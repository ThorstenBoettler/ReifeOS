<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  A current picture from the cabinet, again on request or every 30 seconds, to save, and
  the light switch beside it, as on Pi-Ager's webcam page (the cabinet is dark with the
  door shut).
-->
<script setup lang="ts">
import { Camera, Download, Lightbulb, LightbulbOff, RefreshCw } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { api, unwrap } from '@/api/client'
import { save, stamp } from '@/components/events/download'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'
import { useLive } from '@/stores/live'

/** Each picture takes the Pi about a second, so not more often than this. */
const AUTO_MS = 30_000

const { t } = useI18n()
const format = useFormat()
const describeError = useErrorText()
const live = useLive()
const auth = useAuthStore()

const picture = shallowRef<Blob | null>(null)
const url = ref<string | null>(null)
const takenAt = ref<Date | null>(null)
const loading = ref(false)
const none = ref(false)
const problem = ref<string | null>(null)
const auto = ref(false)
const switching = ref(false)

function show(blob: Blob): void {
  if (url.value) URL.revokeObjectURL(url.value)
  picture.value = blob
  url.value = URL.createObjectURL(blob)
  takenAt.value = new Date()
}

async function take(): Promise<void> {
  if (loading.value) return
  loading.value = true
  try {
    const result = await api.GET('/api/camera', { parseAs: 'blob' })
    if (result.response.status === 503) {
      none.value = true
      return
    }
    none.value = false
    show(unwrap<Blob>(result))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    loading.value = false
  }
}

let timer: ReturnType<typeof setInterval> | undefined
function tick(): void {
  if (document.visibilityState === 'visible') void take()
}
watch(auto, (on) => {
  clearInterval(timer)
  if (on) timer = setInterval(tick, AUTO_MS)
})

onMounted(take)
onBeforeUnmount(() => {
  clearInterval(timer)
  if (url.value) URL.revokeObjectURL(url.value)
})

const manualLight = computed(() => live.status?.manual_light ?? false)
const lightOn = computed(() => live.status?.relays.light ?? false)
const lightState = computed(() => {
  if (manualLight.value) return 'manual'
  if (!lightOn.value) return 'timerOff'
  return live.status?.camera_light ? 'camera' : 'timerOn'
})

async function toggleLight(): Promise<void> {
  switching.value = true
  try {
    unwrap(await api.PUT('/api/control/light', { body: { on: !manualLight.value } }))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    switching.value = false
  }
}

function download(): void {
  if (picture.value && takenAt.value) {
    save(picture.value, `reifeos-webcam-${stamp(takenAt.value)}.jpg`)
  }
}
</script>

<template>
  <div class="page">
    <section class="panel camera" aria-labelledby="camera-title">
      <div class="panel-h">
        <h2 id="camera-title">{{ t('webcam.title') }}</h2>
        <p v-if="takenAt" class="taken" data-test="webcam-taken">
          {{ t('webcam.taken', { time: format.dayTime(takenAt.getTime() / 1000) }) }}
        </p>
      </div>
      <p v-if="none" class="empty" data-test="webcam-none">
        <Camera aria-hidden="true" />
        <span>
          {{ t('webcam.none') }}
          <RouterLink v-if="auth.isAdmin" to="/settings/hardware">{{
            t('webcam.toHardware')
          }}</RouterLink>
        </span>
      </p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <div v-if="!none" class="frame" :class="{ loading }">
        <img v-if="url" :src="url" :alt="t('webcam.alt')" data-test="webcam-picture" />
        <p v-else class="wait">{{ t('webcam.taking') }}</p>
      </div>
      <div v-if="!none" class="tools">
        <button
          type="button"
          class="btn primary"
          :disabled="loading"
          data-test="webcam-take"
          @click="take"
        >
          <RefreshCw aria-hidden="true" :class="{ spin: loading }" />
          {{ t('webcam.take') }}
        </button>
        <button
          type="button"
          class="btn"
          :disabled="!picture"
          data-test="webcam-save"
          @click="download"
        >
          <Download aria-hidden="true" />
          {{ t('webcam.save') }}
        </button>
        <label class="auto">
          <ToggleSwitch v-model="auto" data-test="webcam-auto" />
          {{ t('webcam.auto') }}
        </label>
      </div>
    </section>

    <section class="panel light" aria-labelledby="light-title">
      <div class="panel-h">
        <h2 id="light-title">{{ t('webcam.light.title') }}</h2>
      </div>
      <div class="light-row">
        <component
          :is="lightOn ? Lightbulb : LightbulbOff"
          class="bulb"
          :class="{ on: lightOn }"
          aria-hidden="true"
        />
        <p data-test="light-state">{{ t(`webcam.light.${lightState}`) }}</p>
        <button
          v-if="auth.mayOperate"
          type="button"
          class="btn"
          :disabled="switching || !live.status"
          data-test="light-toggle"
          @click="toggleLight"
        >
          {{
            manualLight
              ? t('webcam.light.auto')
              : lightOn
                ? t('webcam.light.keepOn')
                : t('webcam.light.on')
          }}
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.page {
  display: grid;
  gap: 18px;
}

.panel-h {
  flex-wrap: wrap;
}

.taken {
  margin-left: auto;
  font-size: 13px;
  color: var(--ink-2);
}

.empty,
.problem {
  margin: 12px 20px 16px;
}

.empty {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ink-2);
}

.frame {
  display: grid;
  place-items: center;
  min-height: 12rem;
  margin: 14px 20px 0;
  overflow: hidden;
  border-radius: var(--radius);
  background: var(--surface-2);
}

.frame img {
  display: block;
  width: 100%;
  height: auto;
  transition: opacity 0.2s;
}

.frame.loading img {
  opacity: 0.7;
}

.wait {
  color: var(--ink-2);
}

.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  padding: 14px 20px 18px;
}

.auto {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: var(--ink-2);
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    rotate: 360deg;
  }
}

@media (prefers-reduced-motion: reduce) {
  .spin {
    animation: none;
  }
}

.light-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 14px;
  padding: 12px 20px 18px;
}

.light-row p {
  flex: 1;
  min-width: 12rem;
}

.bulb {
  width: 22px;
  height: 22px;
  color: var(--ink-3);
}

.bulb.on {
  color: color-mix(in srgb, var(--warn) 85%, var(--ink));
}
</style>
