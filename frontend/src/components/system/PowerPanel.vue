<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Restart or shut down the Pi (Pi-Ager's "reboot & shutdown"), each after a question. -->
<script setup lang="ts">
import { Power, RotateCcw } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useFormat } from '@/composables/useFormat'

const { t } = useI18n()
const format = useFormat()
const asking = ref<'reboot' | 'poweroff' | null>(null)
const action = useAction()
const result = ref<{ ok: boolean; text: string } | null>(null)

const open = computed({
  get: () => asking.value !== null,
  set: (next: boolean) => {
    if (!next) asking.value = null
  },
})

async function confirm(): Promise<void> {
  const what = asking.value
  if (!what) return
  const path = what === 'reboot' ? '/api/system/reboot' : '/api/system/poweroff'
  const done = await action.run(async () => {
    const answer = unwrap(await api.POST(path))
    result.value = {
      ok: true,
      text: t(`system.power.${what}Started`, { s: format.decimalOrWhole(answer.in_s) }),
    }
  })
  if (done) asking.value = null
}
</script>

<template>
  <section class="panel" aria-labelledby="power-title">
    <div class="panel-h">
      <h2 id="power-title">{{ t('system.power.title') }}</h2>
    </div>
    <div class="body">
      <div class="buttons">
        <button type="button" class="btn" data-test="reboot" @click="asking = 'reboot'">
          <RotateCcw aria-hidden="true" />
          {{ t('system.power.reboot') }}
        </button>
        <button type="button" class="btn" data-test="poweroff" @click="asking = 'poweroff'">
          <Power aria-hidden="true" />
          {{ t('system.power.poweroff') }}
        </button>
      </div>
      <OutcomeLine :outcome="result" />
    </div>
    <ConfirmDialog
      v-model:open="open"
      :title="t(`system.power.${asking ?? 'reboot'}Title`)"
      :text="t(`system.power.${asking ?? 'reboot'}Text`)"
      :confirm="t(`system.power.${asking ?? 'reboot'}`)"
      :icon="asking === 'poweroff' ? Power : RotateCcw"
      :busy="action.busy.value"
      :problem="action.outcome.value?.ok === false ? action.outcome.value.text : null"
      test-id="power"
      @confirm="confirm"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
