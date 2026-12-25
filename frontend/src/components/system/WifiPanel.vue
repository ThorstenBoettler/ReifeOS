<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The WLAN (Pi-Ager's "WLAN setup"): which one the Pi uses, the ones it knows, and a
  search for others to connect to. Switching cuts this page's connection for a moment;
  if the new WLAN does not come within 45 s, the Pi goes back to the old one.
-->
<script setup lang="ts">
import {
  Cable,
  Lock,
  RefreshCw,
  Search,
  Trash2,
  Wifi,
  WifiHigh,
  WifiLow,
  WifiZero,
} from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import FormDialog from '@/components/form/FormDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'

import { bars, type NetworkStatus, type WifiNetwork } from './network'

const props = defineProps<{ status: NetworkStatus | null; problem: string | null }>()
const emit = defineEmits<{ reload: [] }>()
const { t } = useI18n()
const serviceText = useServiceText()
const format = useFormat()
const describeError = useErrorText()

const SIGNAL = [WifiZero, WifiLow, WifiHigh, Wifi]

const wifi = computed(() => props.status?.wifi ?? null)
const connected = computed(() => wifi.value?.state === 'connected' && wifi.value.ssid !== '')
const cables = computed(
  () => props.status?.ethernet.filter((port) => port.addresses.length > 0) ?? [],
)
const change = computed(() => props.status?.last_change ?? null)

// searching
const search = useAction()
const found = ref<WifiNetwork[] | null>(null)
async function scan(): Promise<void> {
  await search.run(async () => {
    const networks = unwrap(await api.POST('/api/system/network/scan'))
    found.value = [...networks].sort((a, b) => b.signal - a.signal)
  })
}

// connecting
const connecting = ref(false)
const form = ref({ ssid: '', password: '', country: 'DE', hidden: false })
const connectBusy = ref(false)
const connectProblem = ref<string | null>(null)
const result = useAction()

function choose(ssid: string, hidden = false): void {
  form.value = { ssid, password: '', country: wifi.value?.country ?? 'DE', hidden }
  connectProblem.value = null
  connecting.value = true
}

async function connect(): Promise<void> {
  connectBusy.value = true
  connectProblem.value = null
  try {
    const answer = unwrap(await api.PUT('/api/system/network/wifi', { body: form.value }))
    connecting.value = false
    result.outcome.value = {
      ok: true,
      text: answer.switching
        ? t('system.wifi.switching', { ssid: form.value.ssid })
        : t('system.wifi.already', { ssid: form.value.ssid }),
    }
  } catch (error) {
    connectProblem.value = describeError(error)
  } finally {
    connectBusy.value = false
  }
}

// forgetting
const forgetting = ref<string | null>(null)
const forget = useAction()
const forgetOpen = computed({
  get: () => forgetting.value !== null,
  set: (open: boolean) => {
    if (!open) forgetting.value = null
  },
})
async function confirmForget(): Promise<void> {
  const name = forgetting.value
  if (!name) return
  const done = await forget.run(async () => {
    unwrap(await api.DELETE('/api/system/network/wifi/{name}', { params: { path: { name } } }))
  })
  if (done) {
    forgetting.value = null
    emit('reload')
  }
}
</script>

<template>
  <section class="panel" aria-labelledby="wifi-title">
    <div class="panel-h">
      <h2 id="wifi-title">{{ t('system.wifi.title') }}</h2>
      <button type="button" class="btn sm ghost reload" @click="emit('reload')">
        <RefreshCw aria-hidden="true" />
        <span class="visually-hidden">{{ t('system.reload') }}</span>
      </button>
    </div>
    <div class="body">
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <template v-if="status">
        <dl class="facts">
          <dt>{{ t('system.wifi.now') }}</dt>
          <dd v-if="!wifi">{{ t('system.wifi.none') }}</dd>
          <dd v-else-if="connected" data-test="wifi-ssid">
            <component :is="SIGNAL[bars(wifi.signal)]" class="signal" aria-hidden="true" />
            {{ wifi.ssid }}
            <span v-if="wifi.signal !== null" class="soft">
              {{ t('system.wifi.signal', { n: wifi.signal }) }}
            </span>
          </dd>
          <dd v-else>{{ t('system.wifi.notConnected') }}</dd>
          <template v-if="connected && wifi?.addresses.length">
            <dt>{{ t('system.wifi.address') }}</dt>
            <dd>{{ wifi.addresses.join(', ') }}</dd>
          </template>
          <template v-for="port in cables" :key="port.device">
            <dt>{{ t('system.wifi.cable') }}</dt>
            <dd><Cable class="signal" aria-hidden="true" /> {{ port.addresses.join(', ') }}</dd>
          </template>
        </dl>
        <OutcomeLine
          v-if="change && !result.outcome.value"
          :outcome="{
            ok: change.ok,
            text: t('system.wifi.lastChange', {
              when: format.dayTime(change.at),
              message: serviceText(change.message, change.message_en),
            }),
          }"
        />
        <OutcomeLine :outcome="result.outcome.value" />

        <h3 v-if="status.saved.length" class="sub">{{ t('system.wifi.saved') }}</h3>
        <ul v-if="status.saved.length" class="list">
          <li v-for="known in status.saved" :key="known.name" :data-test="`saved-${known.ssid}`">
            <span class="name">{{ known.ssid || known.name }}</span>
            <span v-if="known.active" class="badge">{{ t('system.wifi.inUse') }}</span>
            <button
              type="button"
              class="btn sm ghost"
              :disabled="known.active"
              :title="known.active ? t('system.wifi.forgetActive') : undefined"
              @click="forgetting = known.name"
            >
              <Trash2 aria-hidden="true" />
              <span class="visually-hidden">
                {{ t('system.wifi.forget', { ssid: known.ssid || known.name }) }}
              </span>
            </button>
          </li>
        </ul>

        <div class="buttons">
          <button
            type="button"
            class="btn"
            :disabled="search.busy.value"
            data-test="wifi-scan"
            @click="scan"
          >
            <Search aria-hidden="true" />
            {{ search.busy.value ? t('system.wifi.searching') : t('system.wifi.search') }}
          </button>
          <button type="button" class="btn ghost" @click="choose('', true)">
            {{ t('system.wifi.hidden') }}
          </button>
        </div>
        <OutcomeLine :outcome="search.outcome.value" />
        <ul v-if="found" class="list found" :aria-label="t('system.wifi.found')">
          <li v-if="!found.length" class="soft">{{ t('system.wifi.nothing') }}</li>
          <li v-for="network in found" :key="network.ssid + network.channel">
            <button
              type="button"
              class="pick"
              :data-test="`pick-${network.ssid}`"
              @click="choose(network.ssid)"
            >
              <component :is="SIGNAL[bars(network.signal)]" class="signal" aria-hidden="true" />
              <span class="name">{{ network.ssid }}</span>
              <Lock v-if="network.security" class="lock" :aria-label="network.security" />
              <span v-if="network.in_use" class="badge">{{ t('system.wifi.inUse') }}</span>
            </button>
          </li>
        </ul>
      </template>
    </div>

    <FormDialog
      v-model:open="connecting"
      :title="
        form.hidden
          ? t('system.wifi.hiddenTitle')
          : t('system.wifi.connectTitle', { ssid: form.ssid })
      "
      :text="t('system.wifi.connectText')"
      :confirm="t('system.wifi.connect')"
      :icon="Wifi"
      :busy="connectBusy"
      :problem="connectProblem"
      :blocked="!form.ssid || !form.password"
      test-id="wifi-dialog"
      @confirm="connect"
    >
      <TextField
        v-if="form.hidden"
        id="wifi-ssid"
        v-model="form.ssid"
        :label="t('system.wifi.ssid')"
      />
      <TextField
        id="wifi-password"
        v-model="form.password"
        type="password"
        autocomplete="new-password"
        :label="t('system.wifi.password')"
        :hint="t('system.wifi.passwordHint')"
      />
      <TextField
        id="wifi-country"
        v-model="form.country"
        :label="t('system.wifi.country')"
        :hint="t('system.wifi.countryHint')"
      />
      <div class="switch-row">
        <label class="label" for="wifi-hidden">{{ t('system.wifi.hiddenSwitch') }}</label>
        <ToggleSwitch id="wifi-hidden" v-model="form.hidden" />
      </div>
    </FormDialog>

    <ConfirmDialog
      v-model:open="forgetOpen"
      :title="t('system.wifi.forgetTitle', { ssid: forgetting ?? '' })"
      :text="t('system.wifi.forgetText')"
      :confirm="t('system.wifi.forgetConfirm')"
      :icon="Trash2"
      :busy="forget.busy.value"
      :problem="forget.outcome.value?.ok === false ? forget.outcome.value.text : null"
      test-id="forget-wifi"
      @confirm="confirmForget"
    />
  </section>
</template>

<style scoped>
.reload {
  margin-left: auto;
}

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
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

.signal {
  width: 18px;
  height: 18px;
  color: var(--ink-2);
}

.soft {
  color: var(--ink-3);
  font-size: 14px;
}

.sub {
  margin: 6px 0 0;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 650;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.list li {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  padding: 2px 6px 2px 12px;
  border-top: 1px solid var(--line);
}

.list li:first-child {
  border-top: 0;
}

.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.found li {
  padding: 0;
}

.pick {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  padding: 0 12px;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.pick:hover {
  background: var(--surface-2);
}

.lock {
  width: 15px;
  height: 15px;
  color: var(--ink-3);
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
