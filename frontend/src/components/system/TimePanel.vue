<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The Pi's clock and time zone (Pi-Ager's "Date/Time"). The Pi has no clock with a battery:
  without internet, e.g. in the hotspot, it gets the time of this device here.
-->
<script setup lang="ts">
import { Clock } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'

type TimeStatus = components['schemas']['TimeStatus']

const { t, locale } = useI18n()
const describeError = useErrorText()

const status = ref<TimeStatus | null>(null)
/** The Pi's clock minus this device's, in seconds. */
const offset = ref(0)
const problem = ref<string | null>(null)
const zones = ref<string[]>([])
const zone = ref('')
const now = ref(Date.now())
const action = useAction()
let ticker: ReturnType<typeof setInterval> | undefined

function take(next: TimeStatus): void {
  status.value = next
  offset.value = next.time - Date.now() / 1000
  zone.value = next.timezone
}

async function load(): Promise<void> {
  try {
    const [time, list] = await Promise.all([
      api.GET('/api/system/time'),
      api.GET('/api/system/time/zones'),
    ])
    zones.value = unwrap(list)
    take(unwrap(time))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}

onMounted(() => {
  void load()
  ticker = setInterval(() => (now.value = Date.now()), 1000)
})
onBeforeUnmount(() => clearInterval(ticker))

const piTime = computed(() => {
  if (!status.value) return ''
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'full',
    timeStyle: 'medium',
    timeZone: status.value.timezone,
  }).format(now.value + offset.value * 1000)
})
/** Minutes the Pi is off this device's clock, when it is more than one. */
const apart = computed(() => Math.round(offset.value / 60))

async function setZone(): Promise<void> {
  await action.run(async () => {
    take(unwrap(await api.PUT('/api/system/time/zone', { body: { zone: zone.value } })))
    return t('system.time.zoneSet', { zone: zone.value })
  })
}

async function setClock(): Promise<void> {
  await action.run(async () => {
    const time = Math.round(Date.now() / 1000)
    take(unwrap(await api.PUT('/api/system/time', { body: { time } })))
    return t('system.time.clockSet')
  })
}
</script>

<template>
  <section class="panel" aria-labelledby="time-title">
    <div class="panel-h">
      <h2 id="time-title">{{ t('system.time.title') }}</h2>
    </div>
    <div class="body">
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <template v-if="status">
        <p class="clock" data-test="pi-time"><Clock aria-hidden="true" /> {{ piTime }}</p>
        <p class="hint">
          {{ status.synchronized ? t('system.time.synced') : t('system.time.notSynced') }}
          <template v-if="Math.abs(apart) >= 1">
            {{ t('system.time.apart', { n: Math.abs(apart) }, Math.abs(apart)) }}
          </template>
        </p>
        <div class="zone">
          <label class="label" for="time-zone">{{ t('system.time.zone') }}</label>
          <div class="row">
            <select id="time-zone" v-model="zone" class="input" data-test="time-zone">
              <option v-for="name in zones" :key="name" :value="name">{{ name }}</option>
            </select>
            <button
              type="button"
              class="btn"
              :disabled="action.busy.value || zone === status.timezone"
              data-test="time-zone-save"
              @click="setZone"
            >
              {{ t('form.save') }}
            </button>
          </div>
        </div>
        <div>
          <button
            type="button"
            class="btn"
            :disabled="action.busy.value || status.synchronized"
            data-test="time-set"
            @click="setClock"
          >
            {{ t('system.time.setClock') }}
          </button>
          <p v-if="status.synchronized" class="hint">{{ t('system.time.setClockSynced') }}</p>
        </div>
        <OutcomeLine :outcome="action.outcome.value" />
      </template>
    </div>
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.clock {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.clock .lucide {
  width: 20px;
  height: 20px;
  color: var(--ink-2);
}

.hint {
  margin: 4px 0 0;
}

.zone {
  display: grid;
  gap: 4px;
}

.row {
  display: flex;
  gap: 8px;
  max-width: 30rem;
}

.row .input {
  flex: 1;
  min-width: 0;
}
</style>
