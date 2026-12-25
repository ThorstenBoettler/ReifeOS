<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  More languages than German and English (0.21.0): download a file with every text, have it
  translated, upload it. The service checks each text and leaves out what would not work;
  those are listed here with the reason. What is missing is in English.
-->
<script setup lang="ts">
import { Download, FileUp, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { nameFrom, save } from '@/components/events/download'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'
import { useLanguagesStore, type Language, type UploadedLanguage } from '@/stores/languages'

import { newLanguages } from './languages'

type UploadOut = components['schemas']['UploadOut']

const i18n = useI18n()
const { t, locale } = i18n
const format = useFormat()
const serviceText = useServiceText()
const languages = useLanguagesStore()

const chosen = ref('')
const picker = ref<HTMLInputElement | null>(null)
const uploaded = ref<UploadOut | null>(null)
const doomed = ref<UploadedLanguage | null>(null)
const asking = ref(false)
const downloading = useAction()
const uploading = useAction()
const deleting = useAction()
const deleted = ref<string | null>(null)

const others = computed(() =>
  newLanguages(
    locale.value,
    languages.uploaded.map((language) => language.code),
  ),
)

function state({ translated, total }: UploadedLanguage): string {
  return translated === total
    ? t('system.languages.complete', { total: format.count(total) })
    : t('system.languages.partly', {
        translated: format.count(translated),
        total: format.count(total),
      })
}

async function download({ code, name }: Language, missing = false): Promise<void> {
  await downloading.run(async () => {
    const result = await api.GET('/api/languages/{code}/file', {
      params: { path: { code }, query: { name, missing } },
      parseAs: 'blob',
    })
    save(unwrap<Blob>(result), nameFrom(result.response) ?? `reifeos-${code}.json`)
  })
}

async function downloadNew(): Promise<void> {
  const language = others.value.find(({ code }) => code === chosen.value)
  if (language) await download(language)
}

async function upload(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = '' // so that the same file can be picked again
  if (!file) return
  uploaded.value = null
  deleted.value = null
  await uploading.run(async () => {
    // the file as it is: the service says what is wrong with one that is no JSON
    const done = unwrap(await api.PUT('/api/languages', { body: {}, bodySerializer: () => file }))
    uploaded.value = done
    await languages.refresh(i18n)
    return t('system.languages.done', {
      name: done.language.name,
      added: format.count(done.added),
      changed: format.count(done.changed),
      removed: format.count(done.removed),
    })
  })
}

function ask(language: UploadedLanguage): void {
  doomed.value = language
  deleting.outcome.value = null
  asking.value = true
}

async function remove(): Promise<void> {
  const { code, name } = doomed.value!
  const done = await deleting.run(async () => {
    unwrap(await api.DELETE('/api/languages/{code}', { params: { path: { code } } }))
    await languages.refresh(i18n)
  })
  if (!done) return
  asking.value = false
  uploaded.value = null
  uploading.outcome.value = null
  deleted.value = name
}
</script>

<template>
  <section class="panel" aria-labelledby="languages-title">
    <div class="panel-h">
      <h2 id="languages-title">{{ t('system.languages.title') }}</h2>
    </div>
    <div class="body">
      <p class="hint">{{ t('system.languages.about') }}</p>

      <ul v-if="languages.uploaded.length" class="list" data-test="languages">
        <li v-for="language in languages.uploaded" :key="language.code">
          <div class="what">
            <strong :lang="language.code">{{ language.name }}</strong>
            <span class="hint">{{ state(language) }}</span>
          </div>
          <div class="buttons">
            <button
              v-if="language.translated < language.total"
              type="button"
              class="btn sm"
              :disabled="downloading.busy.value"
              :aria-label="t('system.languages.missingOf', { name: language.name })"
              :data-test="`language-missing-${language.code}`"
              @click="download(language, true)"
            >
              <Download aria-hidden="true" />
              {{ t('system.languages.missing') }}
            </button>
            <button
              type="button"
              class="btn sm"
              :disabled="downloading.busy.value"
              :aria-label="t('system.languages.fileOf', { name: language.name })"
              :data-test="`language-file-${language.code}`"
              @click="download(language)"
            >
              <Download aria-hidden="true" />
              {{ t('system.languages.file') }}
            </button>
            <button
              type="button"
              class="btn sm ghost"
              :aria-label="t('system.languages.removeOf', { name: language.name })"
              :data-test="`language-delete-${language.code}`"
              @click="ask(language)"
            >
              <Trash2 aria-hidden="true" />
              {{ t('system.languages.remove') }}
            </button>
          </div>
        </li>
      </ul>
      <OutcomeLine
        :outcome="
          deleted ? { ok: true, text: t('system.languages.removed', { name: deleted }) } : null
        "
      />

      <div class="new">
        <label class="label" for="language-new">{{ t('system.languages.new') }}</label>
        <div class="row">
          <select id="language-new" v-model="chosen" class="input" data-test="language-new">
            <option value="" disabled>{{ t('system.languages.choose') }}</option>
            <option v-for="{ code, label } in others" :key="code" :value="code">{{ label }}</option>
          </select>
          <button
            type="button"
            class="btn"
            :disabled="!chosen || downloading.busy.value"
            data-test="language-template"
            @click="downloadNew"
          >
            <Download aria-hidden="true" />
            {{ t('system.languages.template') }}
          </button>
        </div>
      </div>
      <OutcomeLine :outcome="downloading.outcome.value" />

      <p class="hint">{{ t('system.languages.hint') }}</p>
      <div>
        <button
          type="button"
          class="btn"
          :disabled="uploading.busy.value"
          data-test="language-upload"
          @click="picker?.click()"
        >
          <FileUp aria-hidden="true" />
          {{
            uploading.busy.value ? t('system.languages.uploading') : t('system.languages.upload')
          }}
        </button>
        <input
          ref="picker"
          type="file"
          hidden
          accept=".json,application/json"
          data-test="language-picker"
          @change="upload"
        />
      </div>
      <OutcomeLine :outcome="uploading.outcome.value" />
      <template v-if="uploaded">
        <p v-if="uploaded.unknown" class="hint">
          {{ t('system.languages.unknown', uploaded.unknown) }}
        </p>
        <div v-if="uploaded.broken" class="broken" data-test="language-broken">
          <p class="problem">{{ t('system.languages.broken', uploaded.broken) }}</p>
          <ul class="list scrolling" tabindex="0">
            <li v-for="text in uploaded.broken_texts" :key="text.id">
              <span>{{ serviceText(text.german, text.english) }}</span>
              <span v-if="text.translation" class="translation">{{ text.translation }}</span>
              <span class="hint">{{ serviceText(text.reason, text.reason_en) }}</span>
            </li>
          </ul>
          <p v-if="uploaded.broken > uploaded.broken_texts.length" class="hint">
            {{ t('system.languages.brokenMore', uploaded.broken - uploaded.broken_texts.length) }}
          </p>
        </div>
      </template>
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('system.languages.removeTitle', { name: doomed?.name })"
      :text="t('system.languages.removeText')"
      :confirm="t('system.languages.remove')"
      :icon="Trash2"
      :busy="deleting.busy.value"
      :problem="deleting.outcome.value?.ok === false ? deleting.outcome.value.text : null"
      test-id="language-remove"
      @confirm="remove"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 4px 20px 20px;
}

.hint,
.problem {
  margin: 0;
}

.list {
  margin: 0;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  list-style: none;
}

.list li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  padding: 10px 14px;
}

.list li + li {
  border-top: 1px solid var(--line);
}

.what {
  display: grid;
  flex: 1 1 14rem;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.new {
  display: grid;
  gap: 4px;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  max-width: 34rem;
}

.row .input {
  flex: 1 1 14rem;
  min-width: 0;
}

.broken {
  display: grid;
  gap: 8px;
}

.scrolling {
  max-height: 21rem;
  overflow-y: auto;
}

.broken li {
  display: grid;
  justify-content: stretch;
  gap: 2px;
  overflow-wrap: anywhere;
}

.translation {
  color: var(--ink-2);
}
</style>
