<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The backup onto an NFS share (Pi-Ager's "backup"), decided in step 3.5: only the data
  (database, configuration, access data) while the cabinet keeps running, no image of the
  SD card. Where it goes, how many to keep, and a backup now.
-->
<script setup lang="ts">
import { HardDriveUpload, Save } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import NumberInput from '@/components/form/NumberInput.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import { useAction } from '@/components/form/useAction'
import { same } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'

type BackupOut = components['schemas']['BackupOut']
interface Form {
  share: string
  options: string
  name: string
  keep: number | null
}

const { t, locale } = useI18n()
const format = useFormat()
const describeError = useErrorText()

const state = ref<BackupOut | null>(null)
const problem = ref<string | null>(null)
const form = ref<Form>({ share: '', options: 'soft', name: '', keep: 3 })
const saving = useAction()
const running = useAction()
let poll: ReturnType<typeof setTimeout> | undefined

function formOf(backup: BackupOut): Form {
  const settings = backup.settings
  return {
    share: settings.share ?? '',
    options: settings.options ?? 'soft',
    name: settings.name ?? '',
    keep: settings.keep ?? 3,
  }
}

function take(next: BackupOut, keepForm = false): void {
  state.value = next
  if (!keepForm) form.value = formOf(next)
  clearTimeout(poll)
  if (next.running) poll = setTimeout(() => void load(true), 2000)
}

async function load(keepForm = false): Promise<void> {
  try {
    take(unwrap(await api.GET('/api/system/backup')), keepForm)
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(() => void load())
onBeforeUnmount(() => clearTimeout(poll))

const changed = computed(() => state.value !== null && !same(form.value, formOf(state.value)))

async function save(): Promise<void> {
  await saving.run(async () => {
    const body = {
      share: form.value.share.trim() || null,
      options: form.value.options.trim() || 'soft',
      name: form.value.name.trim() || null,
      keep: form.value.keep ?? 3,
    }
    take(unwrap(await api.PUT('/api/system/backup', { body })))
    return t('system.backup.saved')
  })
}

async function start(): Promise<void> {
  await running.run(async () => {
    take(unwrap(await api.POST('/api/system/backup')), true)
  })
}

const size = (bytes: number) =>
  new Intl.NumberFormat(locale.value, {
    style: 'unit',
    unit: bytes >= 1e6 ? 'megabyte' : 'kilobyte',
    maximumFractionDigits: 1,
  }).format(bytes >= 1e6 ? bytes / 1e6 : bytes / 1e3)

const last = computed(() => {
  const done = state.value?.last
  if (!done) return null
  const when = format.dayTime(done.at)
  if (!done.ok)
    return { ok: false, text: t('system.backup.failed', { when, message: done.message }) }
  return {
    ok: true,
    text: t('system.backup.done', {
      when,
      file: done.file ?? '',
      size: done.bytes !== null ? size(done.bytes) : '–',
      seconds: format.decimal(done.seconds),
    }),
  }
})
</script>

<template>
  <section class="panel" aria-labelledby="backup-title">
    <div class="panel-h">
      <h2 id="backup-title">{{ t('system.backup.title') }}</h2>
    </div>
    <div class="body">
      <p class="hint">{{ t('system.backup.about') }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <form v-if="state" class="form" @submit.prevent="save">
        <TextField
          id="backup-share"
          v-model="form.share"
          :label="t('system.backup.share')"
          placeholder="nas.local:/volume1/backup"
          :hint="t('system.backup.shareHint')"
        />
        <div class="pair">
          <TextField
            id="backup-name"
            v-model="form.name"
            :label="t('system.backup.name')"
            :placeholder="state.file_name"
            :hint="t('system.backup.nameHint')"
          />
          <div class="keep">
            <label class="label" for="backup-keep">{{ t('system.backup.keep') }}</label>
            <NumberInput
              id="backup-keep"
              v-model="form.keep"
              :label="t('system.backup.keep')"
              :min="1"
              :max="100"
            />
          </div>
        </div>
        <TextField
          id="backup-options"
          v-model="form.options"
          :label="t('system.backup.options')"
          :hint="t('system.backup.optionsHint')"
        />
        <div class="buttons">
          <button
            type="submit"
            class="btn"
            :disabled="!changed || saving.busy.value"
            data-test="backup-save"
          >
            <Save aria-hidden="true" />
            {{ t('form.save') }}
          </button>
          <button
            type="button"
            class="btn primary"
            :disabled="!state.settings.share || state.running || changed || running.busy.value"
            data-test="backup-start"
            @click="start"
          >
            <HardDriveUpload aria-hidden="true" />
            {{ state.running ? t('system.backup.running') : t('system.backup.now') }}
          </button>
        </div>
        <p v-if="changed" class="hint">{{ t('system.backup.saveFirst') }}</p>
        <OutcomeLine :outcome="saving.outcome.value" />
        <OutcomeLine :outcome="running.outcome.value" />
        <OutcomeLine v-if="!state.running" :outcome="last" />
      </form>
    </div>
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.hint {
  margin: 0;
}

.form {
  display: grid;
  gap: 14px;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 9rem;
  gap: 14px;
}

.keep {
  display: grid;
  align-content: start;
  gap: 4px;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (width < 560px) {
  .pair {
    grid-template-columns: 1fr;
  }
}
</style>
