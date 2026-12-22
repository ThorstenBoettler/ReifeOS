<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The system page: WLAN, backup and the rest follow in step 4.6; version and hardware now. -->
<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'

import PlaceholderPanel from '@/components/PlaceholderPanel.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useHardwareName } from '@/composables/useHardwareName'
import { useSystemStore } from '@/stores/system'

const system = useSystemStore()
const hardware = useHardwareName()
const { t, locale } = useI18n()
const describe = useErrorText()

const started = computed(() =>
  system.info
    ? new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' }).format(
        system.info.started_at * 1000,
      )
    : '',
)
const problem = computed(() => (system.problem ? describe(system.problem) : null))

onMounted(() => void system.load())
</script>

<template>
  <div class="stack">
    <section class="panel about" aria-labelledby="about-title">
      <div class="panel-h">
        <h2 id="about-title">{{ t('system.title') }}</h2>
      </div>
      <dl v-if="system.info">
        <dt>{{ t('system.version') }}</dt>
        <dd data-test="version">{{ system.info.version }}</dd>
        <dt>{{ t('system.hardware') }}</dt>
        <dd data-test="hardware">{{ hardware }}</dd>
        <dt>{{ t('system.started') }}</dt>
        <dd>{{ started }}</dd>
      </dl>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <p class="links">
        <a href="/api/docs">{{ t('system.apiDocs') }}</a>
      </p>
    </section>
    <PlaceholderPanel page="system" />
  </div>
</template>

<style scoped>
.stack {
  display: grid;
  gap: 18px;
  max-width: 40rem;
}

dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 20px;
  padding: 14px 20px 0;
}

dt {
  color: var(--ink-2);
}

.problem,
.links {
  padding: 14px 20px 0;
}

.about {
  padding-bottom: 18px;
}
</style>
