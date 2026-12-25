<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "System": what of Pi-Ager's page "Admin" is about the Pi itself. WLAN,
  hotspot, clock, languages, backup, updates, restart; version and hardware of the service on top.
-->
<script setup lang="ts">
import { ExternalLink } from '@lucide/vue'
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import BackupPanel from '@/components/system/BackupPanel.vue'
import HotspotPanel from '@/components/system/HotspotPanel.vue'
import LanguagePanel from '@/components/system/LanguagePanel.vue'
import LanguagesPanel from '@/components/system/LanguagesPanel.vue'
import { useNetwork } from '@/components/system/network'
import PowerPanel from '@/components/system/PowerPanel.vue'
import RestorePanel from '@/components/system/RestorePanel.vue'
import TimePanel from '@/components/system/TimePanel.vue'
import UpdatePanel from '@/components/system/UpdatePanel.vue'
import WifiPanel from '@/components/system/WifiPanel.vue'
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

const network = useNetwork()

onMounted(() => {
  void system.load()
  void network.load()
})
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
        <RouterLink to="/manual" data-test="system-manual">{{
          t('pages.manual.title')
        }}</RouterLink>
        <RouterLink to="/changelog" data-test="system-changelog">{{
          t('pages.changelog.title')
        }}</RouterLink>
        <!-- a window of its own: the app on the phone has no button back. With "opener" the
             page can close itself (backend: reifeos/api/docs.html). -->
        <a href="/api/docs" target="_blank" rel="opener" data-test="system-api-docs"
          >{{ t('system.apiDocs') }}<ExternalLink aria-hidden="true"
        /></a>
      </p>
    </section>
    <WifiPanel
      :status="network.status.value"
      :problem="network.problem.value"
      @reload="network.load"
    />
    <HotspotPanel
      v-if="network.status.value"
      :status="network.status.value"
      @reload="network.load"
    />
    <TimePanel />
    <LanguagePanel />
    <LanguagesPanel />
    <section v-if="system.demo" class="panel" aria-labelledby="no-backup-title">
      <div class="panel-h">
        <h2 id="no-backup-title">{{ t('system.backup.title') }}</h2>
      </div>
      <p class="no-backup" data-test="no-backup">{{ t('demo.noBackup') }}</p>
    </section>
    <template v-else-if="system.info">
      <BackupPanel />
      <RestorePanel />
    </template>
    <UpdatePanel />
    <PowerPanel />
  </div>
</template>

<style scoped>
.stack {
  display: grid;
  gap: 18px;
  max-width: 46rem;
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
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  padding: 14px 20px 0;
}

.links svg {
  width: 14px;
  height: 14px;
  margin-left: 5px;
  vertical-align: -1px;
}

.no-backup {
  margin: 0;
  padding: 6px 20px 20px;
  color: var(--ink-2);
}

.about {
  padding-bottom: 18px;
}
</style>
