<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The Pi's own WLAN (Pi-Ager's "Pi-Ager Accesspoint"): name and password, switch it on or
  off. While it runs, the Pi has left its WLAN and is at 10.42.0.1 in the hotspot.
-->
<script setup lang="ts">
import { Pencil, Power, PowerOff, RadioTower } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import FormDialog from '@/components/form/FormDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'

import type { NetworkStatus } from './network'

const props = defineProps<{ status: NetworkStatus | null }>()
const emit = defineEmits<{ reload: [] }>()
const { t } = useI18n()
const describeError = useErrorText()

const hotspot = computed(() => props.status?.hotspot ?? null)

// name and password
const editing = ref(false)
const form = ref({ ssid: '', password: '' })
const editBusy = ref(false)
const editProblem = ref<string | null>(null)
const result = useAction()

function edit(): void {
  form.value = { ssid: hotspot.value?.ssid ?? 'ReifeOS', password: '' }
  editProblem.value = null
  editing.value = true
}

async function save(): Promise<void> {
  editBusy.value = true
  editProblem.value = null
  try {
    unwrap(await api.PUT('/api/system/network/hotspot', { body: form.value }))
    editing.value = false
    result.outcome.value = { ok: true, text: t('system.hotspot.saved', { ssid: form.value.ssid }) }
    emit('reload')
  } catch (error) {
    editProblem.value = describeError(error)
  } finally {
    editBusy.value = false
  }
}

// on and off
const switching = ref<'start' | 'stop' | null>(null)
const switchAction = useAction()
const switchOpen = computed({
  get: () => switching.value !== null,
  set: (open: boolean) => {
    if (!open) switching.value = null
  },
})

async function confirmSwitch(): Promise<void> {
  const what = switching.value
  if (!what) return
  const path =
    what === 'start' ? '/api/system/network/hotspot/start' : '/api/system/network/hotspot/stop'
  const done = await switchAction.run(async () => {
    unwrap(await api.POST(path))
  })
  if (done) {
    switching.value = null
    result.outcome.value = {
      ok: true,
      text: t(what === 'start' ? 'system.hotspot.starting' : 'system.hotspot.stopping', {
        address: hotspot.value?.address ?? '10.42.0.1',
      }),
    }
  }
}
</script>

<template>
  <section class="panel" aria-labelledby="hotspot-title">
    <div class="panel-h">
      <h2 id="hotspot-title">{{ t('system.hotspot.title') }}</h2>
    </div>
    <div v-if="hotspot" class="body">
      <dl class="facts">
        <dt>{{ t('system.hotspot.state') }}</dt>
        <dd data-test="hotspot-state">
          <RadioTower v-if="hotspot.active" class="on" aria-hidden="true" />
          {{
            hotspot.active
              ? t(hotspot.open ? 'system.hotspot.open' : 'system.hotspot.active', {
                  address: hotspot.address,
                })
              : hotspot.configured
                ? t('system.hotspot.off')
                : t('system.hotspot.notSetUp')
          }}
        </dd>
        <template v-if="hotspot.ssid">
          <dt>{{ t('system.hotspot.ssid') }}</dt>
          <dd>{{ hotspot.ssid }}</dd>
        </template>
      </dl>
      <p class="hint">{{ t('system.hotspot.about') }}</p>
      <OutcomeLine :outcome="result.outcome.value" />
      <div class="buttons">
        <button type="button" class="btn" data-test="hotspot-edit" @click="edit">
          <Pencil aria-hidden="true" />
          {{ hotspot.configured ? t('system.hotspot.change') : t('system.hotspot.setUp') }}
        </button>
        <button
          v-if="!hotspot.active"
          type="button"
          class="btn"
          :disabled="!hotspot.configured"
          data-test="hotspot-start"
          @click="switching = 'start'"
        >
          <Power aria-hidden="true" />
          {{ t('system.hotspot.start') }}
        </button>
        <button
          v-else
          type="button"
          class="btn"
          data-test="hotspot-stop"
          @click="switching = 'stop'"
        >
          <PowerOff aria-hidden="true" />
          {{ t('system.hotspot.stop') }}
        </button>
      </div>
    </div>

    <FormDialog
      v-model:open="editing"
      :title="t('system.hotspot.editTitle')"
      :text="t('system.hotspot.editText')"
      :confirm="t('form.save')"
      :busy="editBusy"
      :problem="editProblem"
      :blocked="!form.ssid || form.password.length < 8"
      test-id="hotspot-dialog"
      @confirm="save"
    >
      <TextField id="hotspot-ssid" v-model="form.ssid" :label="t('system.hotspot.ssid')" />
      <TextField
        id="hotspot-password"
        v-model="form.password"
        type="password"
        autocomplete="new-password"
        :label="t('system.hotspot.password')"
        :hint="t('system.hotspot.passwordHint')"
      />
    </FormDialog>

    <ConfirmDialog
      v-model:open="switchOpen"
      :title="t(switching === 'stop' ? 'system.hotspot.stopTitle' : 'system.hotspot.startTitle')"
      :text="
        t(switching === 'stop' ? 'system.hotspot.stopText' : 'system.hotspot.startText', {
          ssid: hotspot?.ssid ?? '',
          address: hotspot?.address ?? '10.42.0.1',
        })
      "
      :confirm="t(switching === 'stop' ? 'system.hotspot.stop' : 'system.hotspot.start')"
      :busy="switchAction.busy.value"
      :problem="switchAction.outcome.value?.ok === false ? switchAction.outcome.value.text : null"
      test-id="hotspot-switch"
      @confirm="confirmSwitch"
    />
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 20px;
  margin: 0;
}

dt {
  color: var(--ink-2);
}

dd {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
}

.on {
  width: 18px;
  height: 18px;
  color: var(--good);
}

.hint {
  margin: 0;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
