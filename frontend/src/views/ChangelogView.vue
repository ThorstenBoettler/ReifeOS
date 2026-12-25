<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  "Was ist neu": the changelog of the repository in the language of the interface, bundled
  with it (Pi-Ager: Changelog).
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import english from '../../../CHANGELOG.en.md?raw'
import german from '../../../CHANGELOG.md?raw'
import { parseChangelog } from '@/components/changelog'
import ChangelogBlocks from '@/components/ChangelogBlocks.vue'

const { t, locale } = useI18n()
const blocks = computed(() => {
  const all = parseChangelog(locale.value === 'en' ? english : german)
  // the title and the words before the first version are for readers of the file
  const first = all.findIndex((block) => block.kind === 'version')
  return all.slice(Math.max(0, first))
})
</script>

<template>
  <article class="panel changelog" data-test="changelog">
    <p class="hint">{{ t('changelog.note') }}</p>
    <ChangelogBlocks :blocks="blocks" />
  </article>
</template>

<style scoped>
.changelog {
  max-width: 48rem;
  padding: 18px 24px 22px;
  line-height: 1.55;
}
</style>
