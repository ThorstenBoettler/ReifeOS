<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The demo mode (0.22.0): a simulated cabinet instead of the real one, with data of its own.
  As for the parts the system helper writes the configuration and restarts the service, the
  panel waits for it (restart.ts). Then the whole page loads again (AppShell): everything
  on it came from the other cabinet.
-->
<script setup lang="ts">
import { FlaskConical, LoaderCircle, RotateCw } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useSystemStore } from '@/stores/system'

import type { HardwareOut } from './draft'
import { useRestart } from './restart'

const props = defineProps<{ settings: HardwareOut['settings'] }>()
/** The service runs again: load everything anew. */
const emit = defineEmits<{ restarted: [] }>()
const { t } = useI18n()
const system = useSystemStore()
const asking = ref(false)
const action = useAction()
const restart = useRestart()

/** `simulator`: it stands in the configuration, without data of its own. */
const mode = computed(() => {
  if (props.settings.demo === true) return 'on'
  return props.settings.backend === 'simulator' ? 'simulator' : 'off'
})

async function confirm(): Promise<void> {
  let before = 0
  let restarting = false
  const done = await action.run(async () => {
    before = unwrap(await api.GET('/api/system')).started_at
    const body = { enabled: mode.value === 'off' }
    restarting = unwrap(await api.PUT('/api/system/demo', { body })).restarting
  })
  if (!done) return
  asking.value = false
  if (restarting && !(await restart.wait(before))) return
  await system.reload()
  emit('restarted')
}
</script>

<template>
  <section class="panel" aria-labelledby="demo-title" data-test="demo">
    <div class="panel-h">
      <h2 id="demo-title">{{ t('demo.title') }}</h2>
      <span class="state" data-test="demo-state">{{ t(`demo.state.${mode}`) }}</span>
    </div>
    <div class="body">
      <p>{{ t(`demo.about.${mode}`) }}</p>
      <p v-if="mode === 'off'">{{ t('demo.warning') }}</p>
      <div>
        <button
          type="button"
          class="btn"
          :disabled="restart.waiting.value"
          data-test="demo-switch"
          @click="asking = true"
        >
          <FlaskConical v-if="mode === 'off'" aria-hidden="true" />
          {{ t(`demo.switch.${mode}`) }}
        </button>
      </div>
      <p v-if="restart.waiting.value" class="waiting" role="status" data-test="demo-restarting">
        <LoaderCircle class="spin" aria-hidden="true" />
        {{ t('hardware.parts.restarting') }}
      </p>
      <OutcomeLine :outcome="restart.outcome.value" />
    </div>
    <ConfirmDialog
      v-model:open="asking"
      :title="t(`demo.confirmTitle.${mode}`)"
      :text="t(`demo.confirmText.${mode}`)"
      :confirm="t(`demo.switch.${mode}`)"
      :icon="RotateCw"
      :busy="action.busy.value"
      :problem="action.outcome.value?.ok === false ? action.outcome.value.text : null"
      test-id="demo-dialog"
      @confirm="confirm"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 6px 20px 20px;
}

.body p {
  margin: 0;
  color: var(--ink-2);
}

.state {
  margin-left: auto;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 600;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
}

.spin {
  width: 18px;
  height: 18px;
  animation: spin 1s linear infinite;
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
</style>
