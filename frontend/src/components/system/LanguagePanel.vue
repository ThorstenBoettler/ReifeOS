<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The system language: what ReifeOS writes on its own, its messages and the log of the
  service (in English if the choice is an uploaded language). A choice counts at once. The
  language of the interface is another one, each browser has its own (LanguageSwitch).
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { isBuiltIn } from '@/i18n'
import { useLanguagesStore } from '@/stores/languages'

const { t } = useI18n()
const describeError = useErrorText()

const languages = useLanguagesStore()
const options = computed(() =>
  languages.all.map(({ code, name }) => ({ value: code, label: name })),
)
const language = ref<string | null>(null)
const problem = ref<string | null>(null)
const action = useAction()

onMounted(async () => {
  try {
    language.value = unwrap(await api.GET('/api/settings')).values.system.language
  } catch (error) {
    problem.value = describeError(error)
  }
})

async function choose(wanted: string): Promise<void> {
  const before = language.value
  language.value = wanted
  const done = await action.run(async () => {
    const body = { system: { language: wanted }, program_phase: false }
    language.value = unwrap(await api.PATCH('/api/settings', { body })).values.system.language
    if (isBuiltIn(wanted)) return t(`system.language.saved.${wanted}`)
    const name = options.value.find((option) => option.value === wanted)?.label
    return t('system.language.saved.other', { name })
  })
  if (!done) language.value = before
}
</script>

<template>
  <section class="panel" aria-labelledby="language-title">
    <div class="panel-h">
      <h2 id="language-title">{{ t('system.language.title') }}</h2>
    </div>
    <div class="body">
      <p class="hint">{{ t('system.language.about') }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <ChoiceGroup
        v-if="language"
        :model-value="language"
        :label="t('system.language.title')"
        :options="options"
        :disabled="action.busy.value"
        row
        data-test="system-language"
        @update:model-value="choose"
      />
      <OutcomeLine :outcome="action.outcome.value" />
    </div>
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 4px 20px 20px;
}

.hint {
  margin: 0;
}
</style>
