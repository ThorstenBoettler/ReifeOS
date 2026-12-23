<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- "Was ist neu": the changelog of the repository, bundled with the interface (Pi-Ager: Changelog). -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import changelog from '../../../CHANGELOG.md?raw'
import { parseChangelog } from '@/components/changelog'
import ChangelogBlocks from '@/components/ChangelogBlocks.vue'

const { t } = useI18n()
// the title and the words before the first version are for readers of the file
const all = parseChangelog(changelog)
const blocks = all.slice(
  Math.max(
    0,
    all.findIndex((block) => block.kind === 'version'),
  ),
)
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
