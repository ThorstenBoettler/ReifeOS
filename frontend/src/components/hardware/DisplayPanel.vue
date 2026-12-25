<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The Nextion display (Pi-Ager's "Nextion Display Firmware"): which one answers, and new
  firmware onto it. ReifeOS brings the right one for the model along, with its own pages or
  Pi-Ager's; a .tft or .zip of one's own works as well. The control keeps running meanwhile;
  only the display is dark for a few minutes.
-->
<script setup lang="ts">
import { MonitorUp, Upload } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, apiError, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'

type FirmwareOut = components['schemas']['FirmwareOut']
type Look = components['schemas']['NewLook']

const props = defineProps<{
  /** The [hardware] settings, to tell why the service has no display to ask. */
  settings?: Record<string, unknown>
}>()

const { t } = useI18n()
const serviceText = useServiceText()
const format = useFormat()
const describeError = useErrorText()

const state = ref<FirmwareOut | null>(null)
/** No display in this service (503), or another reason it can't be asked. */
const absent = ref(false)
const problem = ref<string | null>(null)
/** What the person chose; until then the first one there is for the display. */
const chosen = ref<Look | null>(null)
const look = computed<Look>({
  get: () => chosen.value ?? state.value?.looks[0] ?? 'original',
  set: (value) => (chosen.value = value),
})
const file = ref<File | null>(null)
const asking = ref(false)
/** The question is about the person's own file, not the firmware that comes with ReifeOS. */
const own = ref(false)
const upload = useAction()
let poll: ReturnType<typeof setTimeout> | undefined

function take(next: FirmwareOut): void {
  state.value = next
  clearTimeout(poll)
  if (next.running) poll = setTimeout(() => void load(), 1000)
}

async function load(): Promise<void> {
  const result = await api.GET('/api/display/firmware')
  if (result.response.status === 503) {
    absent.value = true
    return
  }
  try {
    take(unwrap(result))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(() => void load().catch((error: unknown) => (problem.value = describeError(error))))
onBeforeUnmount(() => clearTimeout(poll))

function pick(event: Event): void {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  upload.outcome.value = null
}

function ask(withFile: boolean): void {
  own.value = withFile
  upload.outcome.value = null
  asking.value = true
}

async function sendFile(content: File): Promise<FirmwareOut> {
  // the file is the body itself; openapi-fetch would make JSON of it
  const response = await fetch('/api/display/firmware', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: content,
  })
  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok) throw apiError(response.status, body)
  return body as FirmwareOut
}

async function send(): Promise<void> {
  const done = await upload.run(async () => {
    take(
      own.value && file.value
        ? await sendFile(file.value)
        : unwrap(
            await api.POST('/api/display/firmware', { params: { query: { look: look.value } } }),
          ),
    )
  })
  if (done) {
    asking.value = false
    file.value = null
  }
}

// The simulator imitates the display unless [simulator] real_display drives a real one;
// only a real display has a state and takes firmware.
const absentText = computed(() =>
  props.settings?.display === true &&
  (props.settings.backend === 'simulator' || props.settings.demo === true)
    ? t('hardware.display.simulated')
    : t('hardware.display.none'),
)

const looks = computed(() =>
  (state.value?.looks ?? []).map((value) => ({
    value,
    label: t(`hardware.display.looks.${value}`),
  })),
)
const hint = computed(() => {
  // `NX3224K028` from `NX3224K028_011R`
  const model = state.value?.model?.split('_')[0]
  if (!model) return null
  if (!looks.value.length) return t('hardware.display.noneFor', { model })
  if (!state.value?.looks.includes('reifeos')) return t('hardware.display.notForF', { model })
  return t(`hardware.display.about.${look.value}`)
})

const percent = computed(() =>
  state.value && state.value.total > 0
    ? Math.floor((state.value.sent / state.value.total) * 100)
    : 0,
)
const last = computed(() => {
  const done = state.value?.last
  if (!done || state.value?.running) return null
  return {
    ok: done.ok,
    text: t(done.ok ? 'hardware.display.done' : 'hardware.display.failed', {
      when: format.dayTime(done.at),
      message: serviceText(done.message, done.message_en),
    }),
  }
})
</script>

<template>
  <section class="panel" aria-labelledby="display-title">
    <div class="panel-h">
      <h2 id="display-title">{{ t('hardware.display.title') }}</h2>
    </div>
    <div class="body">
      <p v-if="absent" class="hint" data-test="no-display">{{ absentText }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <template v-if="state">
        <dl class="facts">
          <dt>{{ t('hardware.display.state') }}</dt>
          <dd>
            {{
              state.connected ? t('hardware.display.connected') : t('hardware.display.notConnected')
            }}
          </dd>
          <template v-if="state.model">
            <dt>{{ t('hardware.display.model') }}</dt>
            <dd>{{ state.model }}</dd>
          </template>
          <template v-if="state.look">
            <dt>{{ t('hardware.display.look') }}</dt>
            <dd data-test="display-look">{{ t(`hardware.display.lookNow.${state.look}`) }}</dd>
          </template>
          <template v-if="state.firmware">
            <dt>{{ t('hardware.display.version') }}</dt>
            <dd>{{ state.firmware }}</dd>
          </template>
        </dl>
        <div v-if="state.running" class="progress" role="status">
          <progress :value="state.sent" :max="state.total" />
          <span>{{ t('hardware.display.sending', { percent }) }}</span>
        </div>
        <template v-else>
          <h3>{{ t('hardware.display.new') }}</h3>
          <ChoiceGroup
            v-if="looks.length"
            v-model="look"
            :label="t('hardware.display.new')"
            :options="looks"
            :disabled="!state.connected"
          />
          <p v-if="hint" class="hint" data-test="display-hint">{{ hint }}</p>
          <button
            v-if="looks.length"
            type="button"
            class="btn install"
            :disabled="!state.connected"
            data-test="display-install"
            @click="ask(false)"
          >
            <Upload aria-hidden="true" />
            {{ t('hardware.display.upload') }}
          </button>
          <details>
            <summary>{{ t('hardware.display.own') }}</summary>
            <p class="hint">{{ t('hardware.display.ownHint') }}</p>
            <div class="row">
              <input
                type="file"
                accept=".tft,.zip"
                :aria-label="t('hardware.display.own')"
                class="file"
                :disabled="!state.connected"
                data-test="display-file"
                @change="pick"
              />
              <button
                type="button"
                class="btn"
                :disabled="!file || !state.connected"
                data-test="display-upload"
                @click="ask(true)"
              >
                <Upload aria-hidden="true" />
                {{ t('hardware.display.ownUpload') }}
              </button>
            </div>
          </details>
        </template>
        <OutcomeLine :outcome="upload.outcome.value" />
        <OutcomeLine :outcome="last" />
      </template>
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('hardware.display.confirmTitle')"
      :text="
        t('hardware.display.confirmText', {
          name: own ? (file?.name ?? '') : t(`hardware.display.looks.${look}`),
        })
      "
      :confirm="t('hardware.display.upload')"
      :icon="MonitorUp"
      :busy="upload.busy.value"
      :problem="upload.outcome.value?.ok === false ? upload.outcome.value.text : null"
      test-id="display-confirm"
      @confirm="send"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 10px;
  padding: 12px 20px 20px;
}

.hint {
  margin: 0;
}

h3 {
  margin: 6px 0 0;
  font-size: 15px;
}

.install {
  justify-self: start;
}

summary {
  width: fit-content;
  color: var(--ink-2);
  cursor: pointer;
}

details .hint {
  margin: 8px 0;
}

.facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 20px;
  margin: 0 0 6px;
}

dt {
  color: var(--ink-2);
}

dd {
  margin: 0;
}

.row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.file {
  flex: 1;
  min-width: 0;
  font: inherit;
  font-size: 14px;
}

.progress {
  display: grid;
  gap: 6px;
}

progress {
  width: 100%;
  height: 10px;
  accent-color: var(--accent);
}
</style>
