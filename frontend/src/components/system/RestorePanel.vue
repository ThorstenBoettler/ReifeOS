<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Putting back a backup (0.16.0): pick one on the NAS or a file of this device, look at what
  is in it, confirm. Loading and checking run in the service, so the panel keeps asking how
  far they are, also after the page was closed meanwhile. The change stops the service for a
  minute or two. Afterwards nobody is logged in any more: the first answer is a 401, and the
  login page says why (session.ts).
-->
<script setup lang="ts">
import { FileUp, FolderOpen, History, RefreshCw } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, ApiError, apiError, OfflineError, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'
import { useAuthStore } from '@/stores/auth'

type RestoreOut = components['schemas']['RestoreOut']
type RestoreFile = components['schemas']['RestoreFile']

const props = withDefaults(
  defineProps<{
    /** Asked again this often while something is going on. */
    pollMs?: number
  }>(),
  { pollMs: 1500 },
)

const { t } = useI18n()
const auth = useAuthStore()
const format = useFormat()
const serviceText = useServiceText()
const describeError = useErrorText()

const state = ref<RestoreOut | null>(null)
const problem = ref<string | null>(null)
/** The change was started, here or elsewhere, and has not ended as far as this page knows. */
const following = ref(false)
/** … and the service does not answer right now. */
const away = ref(false)
/** This browser is sending a file. */
const sending = ref(false)
const files = ref<RestoreFile[] | null>(null)
const picker = ref<HTMLInputElement | null>(null)
const withConfig = ref(true)
const asking = ref(false)
const listing = useAction()
const getting = useAction()
const discarding = useAction()
const starting = useAction()
let poll: ReturnType<typeof setTimeout> | undefined

function askAgain(): void {
  clearTimeout(poll)
  poll = setTimeout(() => void load(), props.pollMs)
}

function take(next: RestoreOut): void {
  state.value = next
  away.value = false
  following.value = next.running
  auth.restoring = next.running
  clearTimeout(poll)
  if (next.running || sending.value || ['loading', 'checking'].includes(next.phase)) askAgain()
}

async function load(): Promise<void> {
  try {
    take(unwrap(await api.GET('/api/system/restore')))
    problem.value = null
  } catch (error) {
    if (!following.value) problem.value = describeError(error)
    else if (!(error instanceof ApiError && error.status === 401)) {
      away.value = true
      askAgain()
    }
  }
}
onMounted(() => void load())
onBeforeUnmount(() => clearTimeout(poll))

const contents = computed(() => state.value?.contents ?? null)
const busy = computed(
  () =>
    following.value ||
    sending.value ||
    getting.busy.value ||
    ['loading', 'checking'].includes(state.value?.phase ?? 'idle'),
)

async function list(): Promise<void> {
  files.value = null
  await listing.run(async () => {
    files.value = unwrap(await api.GET('/api/system/restore/files')).files
  })
}

function begin(): void {
  listing.outcome.value = null
  discarding.outcome.value = null
  starting.outcome.value = null
  withConfig.value = true
}

async function fetchFile(file: RestoreFile): Promise<void> {
  begin()
  await getting.run(async () => {
    const body = { name: file.name, bytes: file.bytes }
    take(unwrap(await api.POST('/api/system/restore/fetch', { body })))
    files.value = null
  })
}

async function sendFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = '' // so that the same file can be picked again
  if (!file) return
  begin()
  files.value = null
  sending.value = true
  askAgain() // how much has arrived
  await getting.run(async () => {
    try {
      take(await upload(file))
    } finally {
      sending.value = false
    }
  })
  if (getting.outcome.value) await load() // the one from before is gone
}

async function upload(file: File): Promise<RestoreOut> {
  const name = encodeURIComponent(file.name.slice(0, 200))
  // the file is the body itself; openapi-fetch would make JSON of it
  const response = await fetch(`/api/system/restore/upload?name=${name}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file,
  }).catch(() => {
    throw new OfflineError()
  })
  const body: unknown = await response.json().catch(() => undefined)
  if (response.ok) return body as RestoreOut
  // the service takes files of any size
  if (response.status === 413) throw new ApiError(413, t('system.restore.proxy'))
  throw apiError(response.status, body)
}

async function discard(): Promise<void> {
  await discarding.run(async () => {
    take(unwrap(await api.DELETE('/api/system/restore')))
  })
}

const canTakeConfig = computed(() => contents.value?.config === 'different')

async function start(): Promise<void> {
  const done = await starting.run(async () => {
    const body = { config: canTakeConfig.value && withConfig.value }
    take(unwrap(await api.POST('/api/system/restore', { body })))
  })
  if (done) asking.value = false
}

const progress = computed(() => {
  const now = state.value
  if (now?.phase === 'checking') return t('system.restore.checking')
  if (now?.phase !== 'loading') return null
  const received = format.size(now.received)
  return now.total
    ? t('system.restore.loading', { file: now.file, received, total: format.size(now.total) })
    : t('system.restore.loadingSome', { file: now.file, received })
})
const changing = computed(() => {
  if (!following.value) return null
  if (away.value) return t('system.restore.restarting')
  const step = state.value?.last
  return step ? serviceText(step.message, step.message_en) : t('system.restore.starting')
})
const unusable = computed(() => {
  const now = state.value
  if (!now?.problem || busy.value || getting.outcome.value) return null
  const message = serviceText(now.problem, now.problem_en)
  return { ok: false, text: t('system.restore.failed', { message }) }
})
const last = computed(() => {
  const status = state.value?.last
  if (!status || following.value) return null
  return {
    ok: status.stage === 'done',
    text: t('system.restore.last', {
      when: format.dayTime(status.updated_at),
      message: serviceText(status.message, status.message_en),
    }),
  }
})

const made = computed(() => (contents.value ? format.dateTime(contents.value.created_at) : ''))
const measured = computed(() => {
  const { measured_from: from = null, measured_to: to = null } = contents.value ?? {}
  if (from === null || to === null) return t('system.restore.none')
  return t('system.restore.range', { from: format.dateTime(from), to: format.dateTime(to) })
})
const program = computed(() => {
  const { program: name, program_phase: phase, program_phases: phases } = contents.value ?? {}
  if (!name) return t('system.restore.programNone')
  return phase
    ? t('system.restore.programPhase', { name, phase, phases })
    : t('system.restore.programGoesOn', { name })
})
</script>

<template>
  <section class="panel" aria-labelledby="restore-title">
    <div class="panel-h">
      <h2 id="restore-title">{{ t('system.restore.title') }}</h2>
    </div>
    <div class="body">
      <p class="hint">{{ t('system.restore.about') }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <template v-if="state">
        <p v-if="changing" class="running" role="status" data-test="restore-running">
          <RefreshCw class="spin" aria-hidden="true" />
          {{ changing }}
        </p>
        <div v-else class="buttons">
          <button
            type="button"
            class="btn"
            :disabled="busy || listing.busy.value"
            data-test="restore-nas"
            @click="list"
          >
            <FolderOpen aria-hidden="true" />
            {{ listing.busy.value ? t('system.restore.listing') : t('system.restore.fromNas') }}
          </button>
          <button
            type="button"
            class="btn"
            :disabled="busy"
            data-test="restore-file"
            @click="picker?.click()"
          >
            <FileUp aria-hidden="true" />
            {{ t('system.restore.fromFile') }}
          </button>
          <input
            ref="picker"
            type="file"
            hidden
            accept=".gz,.tgz,.tar,application/gzip,application/x-gzip,application/x-tar"
            data-test="restore-picker"
            @change="sendFile"
          />
        </div>
        <OutcomeLine :outcome="listing.outcome.value" />
        <OutcomeLine :outcome="getting.outcome.value" />
        <OutcomeLine :outcome="unusable" />

        <template v-if="files && !busy">
          <h3 id="restore-files" class="sub">{{ t('system.restore.onNas') }}</h3>
          <p v-if="!files.length" class="hint">{{ t('system.restore.nothing') }}</p>
          <ul v-else class="list" aria-labelledby="restore-files" tabindex="0">
            <li v-for="file in files" :key="file.name">
              <button type="button" class="pick" data-test="restore-pick" @click="fetchFile(file)">
                <span class="when">{{ format.dateTime(file.at) }}</span>
                <span v-if="file.auto" class="badge">{{ t('system.restore.auto') }}</span>
                <span class="size">{{ format.size(file.bytes) }}</span>
                <span class="name">{{ file.name }}</span>
              </button>
            </li>
          </ul>
        </template>

        <div v-if="progress" class="progress" role="status" data-test="restore-progress">
          <span>{{ progress }}</span>
          <progress
            v-if="state.phase === 'loading' && state.total"
            :value="state.received"
            :max="state.total"
            :aria-label="t('system.restore.title')"
          />
          <progress v-else :aria-label="t('system.restore.title')" />
        </div>

        <div v-if="contents && !following" class="ready" data-test="restore-contents">
          <h3 class="sub">{{ t('system.restore.ready') }}</h3>
          <dl>
            <dt>{{ t('system.restore.made') }}</dt>
            <dd>
              {{
                t('system.restore.madeBy', {
                  when: made,
                  host: contents.host,
                  version: contents.version,
                })
              }}
            </dd>
            <dt>{{ t('system.restore.file') }}</dt>
            <dd class="file">{{ state.file }}</dd>
            <dt>{{ t('system.restore.users') }}</dt>
            <dd>{{ contents.users.join(', ') }}</dd>
            <dt>{{ t('system.restore.measured') }}</dt>
            <dd>{{ measured }}</dd>
            <dt>{{ t('system.restore.program') }}</dt>
            <dd>{{ program }}</dd>
            <dt>{{ t('system.restore.control') }}</dt>
            <dd :class="{ warn: !contents.control }">
              {{
                contents.control ? t('system.restore.controlOn') : t('system.restore.controlOff')
              }}
            </dd>
            <dt>{{ t('system.restore.credentials') }}</dt>
            <dd>
              {{
                contents.credentials
                  ? t('system.restore.credentialsYes')
                  : t('system.restore.credentialsNo')
              }}
            </dd>
          </dl>
          <div v-if="canTakeConfig" class="option">
            <ToggleSwitch id="restore-config" v-model="withConfig" data-test="restore-config" />
            <label for="restore-config">
              {{ t('system.restore.config') }}
              <span class="hint">{{
                t('system.restore.configHint', { keys: contents.config_changes.join(', ') })
              }}</span>
            </label>
          </div>
          <p v-else-if="contents.config === 'unusable' && !state.impossible" class="hint">
            {{ t('system.restore.configKept') }}
          </p>
          <p v-if="state.impossible" class="hint" data-test="restore-impossible">
            {{ serviceText(state.impossible, state.impossible_en) }}
          </p>
          <div class="buttons">
            <button
              type="button"
              class="btn primary"
              :disabled="busy || !!state.impossible"
              data-test="restore-start"
              @click="asking = true"
            >
              <History aria-hidden="true" />
              {{ t('system.restore.start') }}
            </button>
            <button
              type="button"
              class="btn ghost"
              :disabled="busy || discarding.busy.value"
              data-test="restore-discard"
              @click="discard"
            >
              {{ t('system.restore.discard') }}
            </button>
          </div>
          <OutcomeLine :outcome="discarding.outcome.value" />
        </div>
        <OutcomeLine :outcome="last" />
      </template>
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('system.restore.confirmTitle', { when: made })"
      :text="t('system.restore.confirmText')"
      :confirm="t('system.restore.confirm')"
      :icon="History"
      :busy="starting.busy.value"
      :problem="starting.outcome.value?.ok === false ? starting.outcome.value.text : null"
      test-id="restore"
      @confirm="start"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.hint,
.problem {
  margin: 0;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.sub {
  margin: 6px 0 0;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 650;
}

.list {
  max-height: 21rem;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  list-style: none;
}

.list li + li {
  border-top: 1px solid var(--line);
}

.pick {
  display: grid;
  grid-template-columns: max-content 1fr max-content;
  align-items: center;
  gap: 2px 10px;
  width: 100%;
  padding: 9px 14px;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.pick:hover {
  background: var(--surface-2);
}

.badge {
  justify-self: start;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.pick .size {
  grid-column: 3;
  color: var(--ink-2);
}

.pick .name {
  grid-column: 1 / -1;
  overflow-wrap: anywhere;
  color: var(--ink-2);
  font-size: 13px;
}

.progress {
  display: grid;
  gap: 6px;
  overflow-wrap: anywhere;
}

.progress progress {
  width: 100%;
  accent-color: var(--accent);
}

.ready {
  display: grid;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}

dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 20px;
  margin: 0;
}

dt {
  color: var(--ink-2);
}

dd {
  margin: 0;
}

.file {
  overflow-wrap: anywhere;
}

.warn {
  font-weight: 650;
}

.option {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.option .hint {
  display: block;
  overflow-wrap: anywhere;
}

.running {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
}

.running svg {
  width: 16px;
  height: 16px;
  flex: none;
}

.spin {
  animation: spin 1.2s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .spin {
    animation: none;
  }
}

@media (width < 560px) {
  dl {
    grid-template-columns: 1fr;
    gap: 0;
  }

  dd + dt {
    margin-top: 8px;
  }
}
</style>
