<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  New versions without a new SD card (step 5.2): which version runs, the newest on GitHub,
  install it. While the update runs the service stops for a minute or two, so the panel
  keeps asking and loads the page again once the new version answers.
-->
<script setup lang="ts">
import { Download, ExternalLink, RefreshCw } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { parseChangelog } from '@/components/changelog'
import ChangelogBlocks from '@/components/ChangelogBlocks.vue'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'

type UpdateInfo = components['schemas']['UpdateInfo']
type Stage = components['schemas']['StatusOut']['stage']

const FINAL: readonly Stage[] = ['done', 'failed', 'rolled_back']

const props = withDefaults(
  defineProps<{
    /** Asked again this often while an update runs. */
    pollMs?: number
    /** Loads the page again (a new version brings new pages). */
    reload?: () => void
  }>(),
  { pollMs: 3000, reload: () => window.location.reload() },
)

const { t, locale } = useI18n()
const serviceText = useServiceText()
const format = useFormat()
const describeError = useErrorText()

const info = ref<UpdateInfo | null>(null)
const problem = ref<string | null>(null)
/** The version this page came with; another one after an update means: load again. */
const loadedWith = ref<string | null>(null)
/** An update was started here and has not ended yet as far as this page knows. */
const following = ref(false)
const checking = useAction()
const starting = useAction()
const asking = ref(false)
let poll: ReturnType<typeof setTimeout> | undefined

function take(next: UpdateInfo): void {
  info.value = next
  loadedWith.value ??= next.current
  // also one started elsewhere, e.g. with `sudo reifeos update install`
  if (next.running) following.value = true
  clearTimeout(poll)
  const ended = next.last !== null && FINAL.includes(next.last.stage)
  if (next.running || (following.value && !ended))
    poll = setTimeout(() => void load(), props.pollMs)
  else if (following.value) {
    following.value = false
    if (next.current !== loadedWith.value) setTimeout(() => props.reload(), 1500)
  }
}

async function load(): Promise<void> {
  try {
    take(unwrap(await api.GET('/api/system/update')))
    problem.value = null
  } catch (error) {
    if (following.value) {
      // the service is restarting: keep asking
      clearTimeout(poll)
      poll = setTimeout(() => void load(), props.pollMs)
      return
    }
    problem.value = describeError(error)
  }
}
onMounted(() => void load())
onBeforeUnmount(() => clearTimeout(poll))

async function check(): Promise<void> {
  await checking.run(async () => {
    take(unwrap(await api.POST('/api/system/update/check')))
  })
}

async function install(): Promise<void> {
  const version = info.value?.latest?.version
  if (!version) return
  const done = await starting.run(async () => {
    unwrap(await api.POST('/api/system/update', { body: { version } }))
    following.value = true
  })
  if (done) {
    asking.value = false
    await load()
  }
}

const latest = computed(() => info.value?.latest ?? null)
const notes = computed(() => {
  const english = locale.value === 'de' ? '' : latest.value?.notes_en
  return parseChangelog(english || (latest.value?.notes ?? ''))
})
const whatsNew = computed(() =>
  latest.value?.notes_since
    ? t('system.update.whatsNewSince', { version: latest.value.notes_since })
    : t('system.update.whatsNew', { version: latest.value?.version ?? '' }),
)
const canInstall = computed(
  () =>
    !!info.value &&
    info.value.newer &&
    !info.value.problem &&
    !info.value.running &&
    !following.value,
)
const published = computed(() =>
  latest.value?.published_at ? format.date(Date.parse(latest.value.published_at) / 1000) : '',
)
const checked = computed(() =>
  info.value?.checked_at ? format.dayTime(info.value.checked_at) : null,
)
const updated = computed(
  () =>
    !following.value &&
    info.value !== null &&
    loadedWith.value !== null &&
    info.value.current !== loadedWith.value,
)
const restarting = computed(() => following.value && info.value?.current === loadedWith.value)
const last = computed(() => {
  const status = info.value?.last
  if (!status || info.value?.running) return null
  return {
    ok: status.stage === 'done',
    text: t('system.update.last', {
      when: format.dayTime(status.updated_at),
      message: serviceText(status.message, status.message_en),
    }),
  }
})
</script>

<template>
  <section class="panel" aria-labelledby="update-title">
    <div class="panel-h">
      <h2 id="update-title">{{ t('system.update.title') }}</h2>
    </div>
    <div class="body">
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <template v-if="info">
        <dl>
          <dt>{{ t('system.update.current') }}</dt>
          <dd data-test="update-current">{{ info.current }}</dd>
          <dt>{{ t('system.update.latest') }}</dt>
          <dd data-test="update-latest">
            <template v-if="latest">
              {{ t('system.update.release', { version: latest.version, when: published }) }}
              <a :href="latest.url" target="_blank" rel="noopener" class="release"
                >{{ t('system.update.notes') }}<ExternalLink aria-hidden="true"
              /></a>
            </template>
            <template v-else>{{ t('system.update.notChecked') }}</template>
          </dd>
        </dl>
        <p v-if="info.check_error" class="problem" role="alert" data-test="update-check-error">
          {{
            t('system.update.checkFailed', {
              message: serviceText(info.check_error, info.check_error_en),
            })
          }}
        </p>
        <p v-else-if="latest && !info.newer" class="hint" data-test="update-up-to-date">
          {{ t('system.update.upToDate') }}
        </p>
        <p v-if="info.problem" class="hint" data-test="update-problem">
          {{
            t('system.update.impossible', { reason: serviceText(info.problem, info.problem_en) })
          }}
        </p>
        <details v-if="info.newer && latest?.notes" class="notes">
          <summary>{{ whatsNew }}</summary>
          <div class="notes-text" data-test="update-notes"><ChangelogBlocks :blocks="notes" /></div>
        </details>
        <div v-if="info.running" class="running" role="status" data-test="update-running">
          <RefreshCw class="spin" aria-hidden="true" />
          {{
            info.last
              ? serviceText(info.last.message, info.last.message_en)
              : t('system.update.starting')
          }}
        </div>
        <p v-else-if="restarting" class="running" role="status">
          <RefreshCw class="spin" aria-hidden="true" />
          {{ t('system.update.restarting') }}
        </p>
        <p v-if="updated" class="ok" role="status" data-test="update-reloading">
          {{ t('system.update.reloading', { version: info.current }) }}
        </p>
        <div class="buttons">
          <button
            type="button"
            class="btn"
            :disabled="checking.busy.value || info.running"
            data-test="update-check"
            @click="check"
          >
            <RefreshCw aria-hidden="true" />
            {{ t('system.update.check') }}
          </button>
          <button
            v-if="canInstall && latest"
            type="button"
            class="btn primary"
            data-test="update-install"
            @click="asking = true"
          >
            <Download aria-hidden="true" />
            {{ t('system.update.install', { version: latest.version }) }}
          </button>
        </div>
        <p v-if="info.auto_check" class="hint">
          {{
            checked ? t('system.update.daily', { when: checked }) : t('system.update.dailyNever')
          }}
        </p>
        <OutcomeLine :outcome="checking.outcome.value" />
        <OutcomeLine :outcome="last" />
      </template>
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('system.update.confirmTitle', { version: latest?.version ?? '' })"
      :text="t('system.update.confirmText')"
      :confirm="t('system.update.confirm')"
      :icon="Download"
      :busy="starting.busy.value"
      :problem="starting.outcome.value?.ok === false ? starting.outcome.value.text : null"
      test-id="update"
      @confirm="install"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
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

.hint,
.problem,
.ok {
  margin: 0;
}

.release {
  margin-left: 8px;
  white-space: nowrap;
}

.release svg {
  width: 14px;
  height: 14px;
  margin-left: 4px;
  vertical-align: -1px;
}

.notes summary {
  cursor: pointer;
}

.notes-text {
  margin-top: 10px;
  line-height: 1.55;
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

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
