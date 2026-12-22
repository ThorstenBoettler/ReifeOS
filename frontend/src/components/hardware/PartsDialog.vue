<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Changing the parts in the cabinet (Pi-Ager's "change sensors" and the switches for
  scales, display and webcam). The system helper writes them into the configuration and
  restarts the service; the page waits for it (restart.ts).
-->
<script setup lang="ts">
import { RotateCw } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import FormDialog from '@/components/form/FormDialog.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'

import type { HardwareOut } from './draft'

type PartsIn = components['schemas']['HardwareIn']
interface Form {
  sensor_type: string
  sensor_address: number | null
  external_sensor: boolean
  external_sensor_type: string
  external_sensor_address: number | null
  mithermometer: string
  meat_probes: number
  current_sensor: boolean
  scales: number
  display: boolean
  camera: boolean
}

const MITHERMOMETER = 'mithermometer'

const props = defineProps<{ state: HardwareOut }>()
/** The service restarts; `before` is when the one now running started. */
const emit = defineEmits<{ restarting: [before: number] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
const describeError = useErrorText()

const form = ref<Form | null>(null)
const busy = ref(false)
const problem = ref<string | null>(null)

const text = (value: unknown, fallback = '') => (typeof value === 'string' ? value : fallback)
const number = (value: unknown, fallback: number | null = null) =>
  typeof value === 'number' ? value : fallback

function formOf(settings: HardwareOut['settings']): Form {
  return {
    sensor_type: text(settings.sensor_type, 'sht3x'),
    sensor_address: number(settings.sensor_address),
    external_sensor: settings.external_sensor === true,
    external_sensor_type: text(settings.external_sensor_type, 'sht3x'),
    external_sensor_address: number(settings.external_sensor_address),
    mithermometer: text(settings.mithermometer),
    meat_probes: number(settings.meat_probes, 0) ?? 0,
    current_sensor: settings.current_sensor === true,
    scales: number(settings.scales, 0) ?? 0,
    display: settings.display === true,
    camera: settings.camera === true,
  }
}

watch(
  open,
  (now) => {
    if (!now) return
    form.value = formOf(props.state.settings)
    problem.value = null
  },
  { immediate: true },
)

const hex = (value: number) => `0x${value.toString(16).padStart(2, '0')}`
const types = computed(() => props.state.sensor_types)
/** The addresses of a type; the first is its usual one and stands for "not set". */
function addresses(type: string): { value: number | null; label: string }[] {
  const kind = types.value.find((k) => k.value === type)
  if (!kind) return [{ value: null, label: t('hardware.parts.usual') }]
  return kind.addresses.map((address, i) => ({
    value: i === 0 ? null : address,
    label: i === 0 ? `${hex(address)} (${t('hardware.parts.usual')})` : hex(address),
  }))
}
const probeCounts = computed(() => (form.value?.current_sensor ? [0, 1, 2, 3] : [0, 1, 2, 3, 4]))

// an address the new type doesn't have goes back to its usual one
watch(
  () => form.value?.sensor_type,
  (type) => {
    const f = form.value
    if (f && type && !addresses(type).some((a) => a.value === f.sensor_address))
      f.sensor_address = null
  },
)
watch(
  () => form.value?.external_sensor_type,
  (type) => {
    const f = form.value
    if (f && type && !addresses(type).some((a) => a.value === f.external_sensor_address))
      f.external_sensor_address = null
  },
)
watch(
  () => form.value?.current_sensor,
  (on) => {
    if (form.value && on && form.value.meat_probes > 3) form.value.meat_probes = 3
  },
)

function body(f: Form): PartsIn {
  const mi = f.external_sensor_type === MITHERMOMETER
  return {
    sensor_type: f.sensor_type as PartsIn['sensor_type'],
    sensor_address: f.sensor_address,
    external_sensor: f.external_sensor,
    external_sensor_type: f.external_sensor_type as PartsIn['external_sensor_type'],
    external_sensor_address: mi ? null : f.external_sensor_address,
    mithermometer: f.mithermometer.trim() || null,
    meat_probes: f.meat_probes,
    current_sensor: f.current_sensor,
    scales: f.scales,
    display: f.display,
    camera: f.camera,
  }
}

async function save(): Promise<void> {
  if (!form.value) return
  busy.value = true
  problem.value = null
  try {
    const before = unwrap(await api.GET('/api/system')).started_at
    const answer = unwrap(await api.PUT('/api/system/hardware', { body: body(form.value) }))
    open.value = false
    if (answer.restarting) emit('restarting', before)
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('hardware.parts.changeTitle')"
    :text="t('hardware.parts.changeText')"
    :confirm="t('hardware.parts.saveRestart')"
    :icon="RotateCw"
    :busy="busy"
    :problem="problem"
    wide
    test-id="parts-dialog"
    @confirm="save"
  >
    <template v-if="form">
      <div class="pair">
        <div class="row">
          <label class="label" for="parts-sensor">{{ t('hardware.parts.sensor') }}</label>
          <select id="parts-sensor" v-model="form.sensor_type" class="input">
            <option v-for="kind in types" :key="kind.value" :value="kind.value">
              {{ kind.label }}
            </option>
          </select>
        </div>
        <div class="row">
          <label class="label" for="parts-sensor-address">{{ t('hardware.parts.address') }}</label>
          <select id="parts-sensor-address" v-model="form.sensor_address" class="input">
            <option
              v-for="option in addresses(form.sensor_type)"
              :key="String(option.value)"
              :value="option.value"
            >
              {{ option.label }}
            </option>
          </select>
        </div>
      </div>

      <div class="switch-row">
        <label class="label" for="parts-external">{{ t('hardware.parts.external') }}</label>
        <ToggleSwitch id="parts-external" v-model="form.external_sensor" />
      </div>
      <div v-if="form.external_sensor" class="pair">
        <div class="row">
          <label class="label" for="parts-external-type">{{
            t('hardware.parts.externalType')
          }}</label>
          <select id="parts-external-type" v-model="form.external_sensor_type" class="input">
            <option v-for="kind in types" :key="kind.value" :value="kind.value">
              {{ kind.label }}
            </option>
            <option :value="MITHERMOMETER">{{ t('hardware.parts.mithermometer') }}</option>
          </select>
        </div>
        <TextField
          v-if="form.external_sensor_type === MITHERMOMETER"
          id="parts-mithermometer"
          v-model="form.mithermometer"
          :label="t('hardware.parts.mithermometerName')"
          placeholder="ATC_800BF3"
          :hint="t('hardware.parts.mithermometerHint')"
          autocomplete="off"
        />
        <div v-else class="row">
          <label class="label" for="parts-external-address">{{
            t('hardware.parts.address')
          }}</label>
          <select id="parts-external-address" v-model="form.external_sensor_address" class="input">
            <option
              v-for="option in addresses(form.external_sensor_type)"
              :key="String(option.value)"
              :value="option.value"
            >
              {{ option.label }}
            </option>
          </select>
        </div>
      </div>

      <div class="pair">
        <div class="row">
          <label class="label" for="parts-probes">{{ t('hardware.parts.meatProbes') }}</label>
          <select id="parts-probes" v-model="form.meat_probes" class="input">
            <option v-for="n in probeCounts" :key="n" :value="n">{{ n }}</option>
          </select>
        </div>
        <div class="row">
          <label class="label" for="parts-scales">{{ t('hardware.parts.scales') }}</label>
          <select id="parts-scales" v-model="form.scales" class="input">
            <option v-for="n in [0, 1, 2]" :key="n" :value="n">{{ n }}</option>
          </select>
        </div>
      </div>
      <div class="switch-row">
        <label class="label" for="parts-current">{{ t('hardware.parts.current') }}</label>
        <ToggleSwitch id="parts-current" v-model="form.current_sensor" />
        <p class="hint wide">{{ t('hardware.parts.currentHint') }}</p>
      </div>
      <div class="switch-row">
        <label class="label" for="parts-display">{{ t('hardware.parts.display') }}</label>
        <ToggleSwitch id="parts-display" v-model="form.display" />
      </div>
      <div class="switch-row">
        <label class="label" for="parts-camera">{{ t('hardware.parts.camera') }}</label>
        <ToggleSwitch id="parts-camera" v-model="form.camera" />
      </div>
    </template>
  </FormDialog>
</template>

<style scoped>
.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 12px;
}

.row {
  display: grid;
  gap: 4px;
  align-content: start;
}

.switch-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 12px;
}

.switch-row .wide {
  flex-basis: 100%;
  margin: 0;
}
</style>
