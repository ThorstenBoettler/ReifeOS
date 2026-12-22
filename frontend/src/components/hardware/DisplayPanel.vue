<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The Nextion display (Pi-Ager's "Nextion Display Firmware"): which one answers, and new
  firmware onto it, a .tft or Pi-Ager's .zip. The service can put ReifeOS' own look into
  Pi-Ager's file first. The control keeps running meanwhile; only the display is dark for
  a few minutes.
-->
<script setup lang="ts">
import { Download, MonitorUp, Upload } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, ApiError, errorMessage, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'

type FirmwareOut = components['schemas']['FirmwareOut']

/** Pi-Ager's firmware files, in the version ReifeOS is based on. */
const PI_AGER_FILES =
  'https://github.com/Tronje-the-Falconer/Pi-Ager/raw/9caf2931457e36588232a1ed21092db63a19e759/var/www/nextion'
/** The models it has files for that can carry ReifeOS' look; the F models pack their pictures. */
const CONVERTIBLE = ['NX3224K024', 'NX3224K028', 'NX3224T024', 'NX3224T028']

const props = defineProps<{
  /** The [hardware] settings, to tell why the service has no display to ask. */
  settings?: Record<string, unknown>
}>()

const { t } = useI18n()
const format = useFormat()
const describeError = useErrorText()

const state = ref<FirmwareOut | null>(null)
/** No display in this service (503), or another reason it can't be asked. */
const absent = ref(false)
const problem = ref<string | null>(null)
const file = ref<File | null>(null)
const look = ref<'reifeos' | 'original'>('reifeos')
const asking = ref(false)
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

async function send(): Promise<void> {
  const chosen = file.value
  if (!chosen) return
  const done = await upload.run(async () => {
    // the file is the body itself; openapi-fetch would make JSON of it
    const response = await fetch(`/api/display/firmware?look=${look.value}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: chosen,
    })
    const body: unknown = await response.json().catch(() => undefined)
    if (!response.ok) throw new ApiError(response.status, errorMessage(body, response.status))
    take(body as FirmwareOut)
  })
  if (done) {
    asking.value = false
    file.value = null
  }
}

// The simulator imitates the display unless [simulator] real_display drives a real one;
// only a real display has a state and takes firmware.
const absentText = computed(() =>
  props.settings?.display === true && props.settings.backend === 'simulator'
    ? t('hardware.display.simulated')
    : t('hardware.display.none'),
)

const looks = computed(() => [
  { value: 'reifeos' as const, label: t('hardware.display.looks.reifeos') },
  { value: 'original' as const, label: t('hardware.display.looks.original') },
])

/** `NX3224K028` from `NX3224K028_011R`. */
const model = computed(() => state.value?.model?.split('_')[0] ?? '')
const download = computed(() =>
  CONVERTIBLE.includes(model.value) ? `${PI_AGER_FILES}/${model.value}/pi-ager.tft` : null,
)
const fileHint = computed(() => {
  if (look.value === 'original') return t('hardware.display.fileHint')
  if (/^NX\d+F/.test(model.value)) return t('hardware.display.notForF', { model: model.value })
  return t('hardware.display.convertHint')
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
      message: done.message,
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
          <template v-if="state.firmware">
            <dt>{{ t('hardware.display.firmware') }}</dt>
            <dd>{{ state.firmware }}</dd>
          </template>
          <template v-if="state.look">
            <dt>{{ t('hardware.display.look') }}</dt>
            <dd data-test="display-look">{{ t(`hardware.display.lookNow.${state.look}`) }}</dd>
          </template>
        </dl>
        <div v-if="state.running" class="progress" role="status">
          <progress :value="state.sent" :max="state.total" />
          <span>{{ t('hardware.display.sending', { percent }) }}</span>
        </div>
        <template v-else>
          <h3>{{ t('hardware.display.file') }}</h3>
          <ChoiceGroup
            v-model="look"
            :label="t('hardware.display.look')"
            :options="looks"
            :disabled="!state.connected"
          />
          <p class="hint" data-test="display-hint">
            {{ fileHint }}
            <a
              v-if="look === 'reifeos' && download"
              :href="download"
              target="_blank"
              rel="noreferrer"
              data-test="display-download"
              ><Download aria-hidden="true" />{{ t('hardware.display.download', { model }) }}</a
            >
          </p>
          <div class="row">
            <input
              id="display-file"
              type="file"
              accept=".tft,.zip"
              :aria-label="t('hardware.display.file')"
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
              @click="asking = true"
            >
              <Upload aria-hidden="true" />
              {{ t('hardware.display.upload') }}
            </button>
          </div>
        </template>
        <OutcomeLine :outcome="upload.outcome.value" />
        <OutcomeLine :outcome="last" />
      </template>
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('hardware.display.confirmTitle')"
      :text="t('hardware.display.confirmText', { file: file?.name ?? '' })"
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

a {
  color: var(--accent);
}

a :deep(svg) {
  width: 15px;
  height: 15px;
  margin-right: 4px;
  vertical-align: -2px;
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
