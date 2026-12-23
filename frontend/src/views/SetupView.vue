<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The setup assistant on the hotspot of the first start (step 5.1). The password is already
  set (the login page), here come the emergency hotspot and the WLAN. The WLAN is last:
  switching to it ends the hotspot, and with it this page.
-->
<script setup lang="ts">
import { CircleCheck, Lock, RadioTower, Wifi } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { ApiError, api, unwrap } from '@/api/client'
import AppLogo from '@/components/AppLogo.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import type { WifiNetwork } from '@/components/system/network'
import { useErrorText } from '@/composables/useErrorText'

/** In the WLAN the service listens on this port; port 80 leads to it only in the hotspot. */
const SERVICE_PORT = '8080'

type Step = 'hotspot' | 'wifi' | 'done'
const STEPS: Step[] = ['hotspot', 'wifi', 'done']

const router = useRouter()
const { t } = useI18n()
const describe = useErrorText()

const step = ref<Step>('hotspot')
const number = computed(() => STEPS.indexOf(step.value) + 1)
const busy = ref(false)
const problem = ref<string | null>(null)
const hostname = ref('reifeos')

// the emergency hotspot
const hotspot = ref({ ssid: 'ReifeOS', password: '' })
const hotspotSet = ref(false)

async function saveHotspot(): Promise<void> {
  problem.value = null
  if (hotspot.value.password.length < 8) {
    problem.value = t('setup.hotspot.short')
    return
  }
  busy.value = true
  try {
    unwrap(await api.PUT('/api/system/network/hotspot', { body: hotspot.value }))
    hotspotSet.value = true
    await toWifi()
  } catch (error) {
    problem.value = describe(error)
  } finally {
    busy.value = false
  }
}

// the WLAN
const networks = ref<WifiNetwork[] | null>(null)
/** Not one from the list: name typed in, maybe hidden. */
const manual = ref(false)
const wifi = ref({ ssid: '', password: '', country: 'DE', hidden: false })

async function toWifi(): Promise<void> {
  problem.value = null
  step.value = 'wifi'
  try {
    // in the hotspot the Pi can not search: this is the list from just before it
    const found = unwrap(await api.POST('/api/system/network/scan'))
    networks.value = [...found].sort((a, b) => b.signal - a.signal)
  } catch (error) {
    networks.value = []
    if (!(error instanceof ApiError && error.status === 409)) problem.value = describe(error)
  }
  if (!networks.value.length) manual.value = true
}

function choose(ssid: string): void {
  manual.value = false
  wifi.value = { ...wifi.value, ssid, hidden: false }
  problem.value = null
}

function typeIn(): void {
  manual.value = true
  wifi.value = { ...wifi.value, ssid: '' }
  problem.value = null
}

async function connect(): Promise<void> {
  problem.value = null
  const body = { ...wifi.value, ssid: wifi.value.ssid.trim(), country: wifi.value.country.trim() }
  if (!body.ssid) {
    problem.value = t('setup.wifi.noName')
    return
  }
  if (body.password.length < 8) {
    problem.value = t('setup.wifi.short')
    return
  }
  busy.value = true
  try {
    unwrap(await api.PUT('/api/system/network/wifi', { body }))
    wifi.value.ssid = body.ssid
    step.value = 'done'
  } catch (error) {
    problem.value = describe(error)
  } finally {
    busy.value = false
  }
}

const address = computed(() => {
  const name = hostname.value.includes('.') ? hostname.value : `${hostname.value}.local`
  return `http://${name}:${SERVICE_PORT}`
})

async function leave(): Promise<void> {
  await router.replace('/')
}

onMounted(async () => {
  const [system, network] = await Promise.allSettled([
    api.GET('/api/system').then(unwrap),
    api.GET('/api/system/network').then(unwrap),
  ])
  if (system.status === 'fulfilled') hostname.value = system.value.hostname
  if (network.status === 'fulfilled') {
    const status = network.value
    if (status.hotspot.ssid) hotspot.value.ssid = status.hotspot.ssid
    hotspotSet.value = status.hotspot.configured
    if (status.wifi?.country) wifi.value.country = status.wifi.country
  }
})
</script>

<template>
  <main class="setup">
    <section class="card panel" aria-labelledby="setup-title">
      <p class="brand">
        <AppLogo />
        <span class="wordmark">{{ t('app.name') }}</span>
        <span class="count" data-test="setup-step">
          {{ t('setup.step', { n: number, of: STEPS.length }) }}
        </span>
      </p>

      <form v-if="step === 'hotspot'" novalidate @submit.prevent="saveHotspot">
        <h1 id="setup-title"><RadioTower aria-hidden="true" /> {{ t('setup.hotspot.title') }}</h1>
        <p class="hint">{{ t('setup.hotspot.text') }}</p>
        <p v-if="hotspotSet" class="hint" data-test="hotspot-there">
          {{ t('setup.hotspot.there', { ssid: hotspot.ssid }) }}
        </p>
        <TextField id="hotspot-ssid" v-model="hotspot.ssid" :label="t('setup.hotspot.ssid')" />
        <TextField
          id="hotspot-password"
          v-model="hotspot.password"
          type="password"
          autocomplete="new-password"
          :label="t('setup.hotspot.password')"
          :hint="t('setup.hotspot.passwordHint')"
        />
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <button type="submit" class="btn primary wide" :disabled="busy">
          {{ busy ? t('login.busy') : t('setup.hotspot.save') }}
        </button>
        <button type="button" class="btn ghost wide" data-test="skip-hotspot" @click="toWifi">
          {{ hotspotSet ? t('setup.hotspot.keep') : t('setup.hotspot.skip') }}
        </button>
        <p v-if="!hotspotSet" class="hint small">{{ t('setup.hotspot.skipHint') }}</p>
      </form>

      <form v-else-if="step === 'wifi'" novalidate @submit.prevent="connect">
        <h1 id="setup-title"><Wifi aria-hidden="true" /> {{ t('setup.wifi.title') }}</h1>
        <p class="hint">{{ t('setup.wifi.text') }}</p>
        <p v-if="networks === null" class="hint">{{ t('login.busy') }}</p>
        <template v-else>
          <ul v-if="networks.length" class="list" :aria-label="t('setup.wifi.found')">
            <li v-for="network in networks" :key="network.ssid + network.channel">
              <button
                type="button"
                class="pick"
                :aria-pressed="!manual && wifi.ssid === network.ssid"
                :data-test="`pick-${network.ssid}`"
                @click="choose(network.ssid)"
              >
                <span class="name">{{ network.ssid }}</span>
                <Lock v-if="network.security" class="lock" :aria-label="network.security" />
              </button>
            </li>
            <li>
              <button type="button" class="pick other" :aria-pressed="manual" @click="typeIn">
                {{ t('setup.wifi.other') }}
              </button>
            </li>
          </ul>
          <p v-else class="hint" data-test="no-list">{{ t('setup.wifi.noList') }}</p>

          <template v-if="manual">
            <TextField id="wifi-ssid" v-model="wifi.ssid" :label="t('system.wifi.ssid')" />
            <div class="switch-row">
              <label class="label" for="wifi-hidden">{{ t('system.wifi.hiddenSwitch') }}</label>
              <ToggleSwitch id="wifi-hidden" v-model="wifi.hidden" />
            </div>
          </template>
          <template v-if="manual || wifi.ssid">
            <TextField
              id="wifi-password"
              v-model="wifi.password"
              type="password"
              autocomplete="off"
              :label="
                manual
                  ? t('system.wifi.password')
                  : t('setup.wifi.passwordFor', { ssid: wifi.ssid })
              "
              :hint="t('system.wifi.passwordHint')"
            />
            <TextField
              id="wifi-country"
              v-model="wifi.country"
              :label="t('system.wifi.country')"
              :hint="t('system.wifi.countryHint')"
            />
            <p class="hint small">{{ t('setup.wifi.switchHint') }}</p>
          </template>
        </template>
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <button v-if="manual || wifi.ssid" type="submit" class="btn primary wide" :disabled="busy">
          {{ busy ? t('login.busy') : t('setup.wifi.connect') }}
        </button>
        <button type="button" class="btn ghost wide" data-test="skip-wifi" @click="leave">
          {{ t('setup.wifi.later') }}
        </button>
      </form>

      <div v-else class="done">
        <h1 id="setup-title"><CircleCheck aria-hidden="true" /> {{ t('setup.done.title') }}</h1>
        <p class="hint">{{ t('setup.done.text', { ssid: wifi.ssid }) }}</p>
        <p class="address" data-test="setup-address">{{ address }}</p>
        <p class="hint">{{ t('setup.done.local') }}</p>
        <p class="hint">{{ t('setup.done.fallback') }}</p>
        <p v-if="!hotspotSet" class="hint">{{ t('setup.done.noEmergency') }}</p>
      </div>
    </section>
  </main>
</template>

<style scoped>
.setup {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 24px 16px;
}

.card {
  width: min(100%, 440px);
  padding: 28px 28px 24px;
  box-shadow: var(--shadow);
}

form,
.done {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 18px;
}

.brand .wordmark {
  font-size: 22px;
}

.count {
  margin-left: auto;
  color: var(--ink-3);
  font-size: 13px;
}

h1 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 22px;
  font-weight: 650;
  font-stretch: 108%;
  letter-spacing: -0.01em;
}

h1 svg {
  width: 22px;
  height: 22px;
  color: var(--accent);
}

.wide {
  height: 42px;
}

.btn.primary.wide {
  margin-top: 8px;
}

.small {
  font-size: 12.5px;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.list li {
  border-top: 1px solid var(--line);
}

.list li:first-child {
  border-top: 0;
}

.pick {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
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

.pick[aria-pressed='true'] {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.other {
  color: var(--ink-2);
}

.name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lock {
  width: 15px;
  height: 15px;
  color: var(--ink-3);
}

.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.address {
  padding: 12px;
  border-radius: var(--radius);
  background: var(--surface-2);
  font-size: 18px;
  font-weight: 650;
  text-align: center;
  overflow-wrap: anywhere;
  user-select: all;
}
</style>
