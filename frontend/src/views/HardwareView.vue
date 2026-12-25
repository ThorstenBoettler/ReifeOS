<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Hardware": what of Pi-Ager's settings and admin pages is about the parts in
  the cabinet. Humidity correction, the warning of the MiThermometer, meat probes, the
  current sensor and the door switch wait in the bar for unsaved changes; new firmware goes
  onto the display at once (after a question).
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import type { Outcome } from '@/components/form/outcome'
import UnsavedBar from '@/components/form/UnsavedBar.vue'
import DemoPanel from '@/components/hardware/DemoPanel.vue'
import DisplayPanel from '@/components/hardware/DisplayPanel.vue'
import SensorsPanel from '@/components/hardware/SensorsPanel.vue'
import {
  CURRENT_CHANNEL,
  DEFAULT_CURRENT_TYPE,
  draftOf,
  probeInputs,
  store,
  SWITCH_ACTIONS,
  useHardwareText,
  usesMiThermometer,
  WARN_AFTER_MAX,
  WARN_AFTER_MIN,
  type HardwareDraft,
  type HardwareOut,
  type ProbeType,
} from '@/components/hardware/draft'
import { useDraft } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useLive } from '@/stores/live'

const { t } = useI18n()
const describeError = useErrorText()
const format = useFormat()
const live = useLive()
const text = useHardwareText()

const { saved, draft, dirty, take, discard } = useDraft<HardwareDraft>()
const types = ref<ProbeType[]>([])
const hardware = ref<HardwareOut | null>(null)
const loadError = ref<string | null>(null)
const busy = ref(false)
const outcome = ref<Outcome | null>(null)
let fade: ReturnType<typeof setTimeout> | undefined

async function load(): Promise<void> {
  loadError.value = null
  try {
    const [calibrations, probeTypes, settings, parts] = await Promise.all([
      api.GET('/api/calibrations'),
      api.GET('/api/calibrations/probe-types'),
      api.GET('/api/settings'),
      api.GET('/api/system/hardware'),
    ])
    types.value = unwrap(probeTypes)
    hardware.value = unwrap(parts)
    take(draftOf(unwrap(calibrations), unwrap(settings).values))
  } catch (error) {
    loadError.value = describeError(error)
  }
}
onMounted(load)

const summary = computed(() => text.summary(saved.value, draft.value, types.value))

async function save(): Promise<void> {
  if (!saved.value || !draft.value) return
  const what = summary.value
  busy.value = true
  clearTimeout(fade)
  try {
    await store(saved.value, draft.value)
    outcome.value = { ok: true, text: t('form.saved', { what }) }
    fade = setTimeout(() => (outcome.value = null), 6000)
    await load()
  } catch (error) {
    outcome.value = { ok: false, text: describeError(error) }
    // what went through before the failure is saved: show it as saved
    const kept = draft.value
    await load()
    if (kept && draft.value) Object.assign(draft.value, kept)
  } finally {
    busy.value = false
  }
}

function drop(): void {
  discard()
  outcome.value = null
}

/** What a sensor measures now, for the correction beside it. */
function humidityNow(sensor: string): number | null {
  const status = live.status
  const climate = sensor === 'climate_external' ? status?.climate_external : status?.climate
  return climate?.humidity ?? null
}

function setOffset(sensor: string, value: number | null): void {
  if (draft.value && value !== null) draft.value.offsets[sensor] = value
}

function setWarnAfter(value: number | null): void {
  if (draft.value && value !== null) draft.value.warnAfterMin = Math.round(value)
}

const meat = computed(() => live.status?.meat ?? [])
const inputs = computed(() => (hardware.value ? probeInputs(hardware.value.settings) : []))
const probeTypes = computed(() => types.value.filter((type) => type.kind !== 'current'))

const amperes = computed(() => live.status?.compressor_current ?? null)
const currentTypes = computed(() => types.value.filter((type) => type.kind === 'current'))
/** The current sensor sits on an input of the meat probes, its type is stored like theirs. */
const currentType = computed({
  get: () => {
    const type = draft.value?.probes[CURRENT_CHANNEL]
    return currentTypes.value.some((known) => known.number === type) ? type : DEFAULT_CURRENT_TYPE
  },
  set: (type) => {
    if (draft.value && type) draft.value.probes[CURRENT_CHANNEL] = type
  },
})
const switchOptions = (light: 'light' | 'uv') =>
  SWITCH_ACTIONS.map((value) => ({ value, label: t(`hardware.switch.${light}Actions.${value}`) }))
</script>

<template>
  <div class="page">
    <p v-if="loadError" class="problem panel" role="alert">
      {{ loadError }}
      <button type="button" class="btn sm" @click="load">{{ t('form.retry') }}</button>
    </p>

    <SensorsPanel v-if="hardware" :state="hardware" @restarted="load" />
    <DemoPanel v-if="hardware" :settings="hardware.settings" @restarted="load" />

    <template v-if="draft">
      <section class="panel" aria-labelledby="offsets-title">
        <div class="panel-h">
          <h2 id="offsets-title">{{ t('hardware.offsets.title') }}</h2>
        </div>
        <p class="about">{{ t('hardware.offsets.about') }}</p>
        <div class="rows">
          <div
            v-for="(_, sensor) in draft.offsets"
            :key="sensor"
            class="row"
            :data-test="`offset-${sensor}`"
          >
            <label class="label" :for="`offset-${sensor}`">{{
              t(`hardware.offsets.${sensor}`)
            }}</label>
            <NumberInput
              :id="`offset-${sensor}`"
              :model-value="draft.offsets[sensor] ?? 0"
              :label="t(`hardware.offsets.${sensor}`)"
              :min="-30"
              :max="30"
              :step="0.5"
              :digits="1"
              unit="%"
              @update:model-value="(value) => setOffset(sensor, value)"
            />
            <p v-if="humidityNow(sensor) !== null" class="hint">
              {{ t('hardware.offsets.now', { value: format.humidity(humidityNow(sensor)!) }) }}
            </p>
          </div>
        </div>
      </section>

      <section
        v-if="hardware && usesMiThermometer(hardware.settings)"
        class="panel"
        aria-labelledby="mithermometer-title"
        data-test="mithermometer"
      >
        <div class="panel-h">
          <h2 id="mithermometer-title">{{ t('hardware.mithermometer.title') }}</h2>
        </div>
        <p class="about">{{ t('hardware.mithermometer.about') }}</p>
        <div class="rows">
          <div class="row">
            <label class="label" for="warn-after">{{
              t('hardware.mithermometer.warnAfter')
            }}</label>
            <NumberInput
              id="warn-after"
              :model-value="draft.warnAfterMin"
              :label="t('hardware.mithermometer.warnAfter')"
              :min="WARN_AFTER_MIN"
              :max="WARN_AFTER_MAX"
              unit="min"
              @update:model-value="setWarnAfter"
            />
            <p class="hint">{{ t('hardware.mithermometer.range') }}</p>
          </div>
        </div>
      </section>

      <section class="panel" aria-labelledby="probes-title">
        <div class="panel-h">
          <h2 id="probes-title">{{ t('hardware.probes.title') }}</h2>
        </div>
        <p class="about">{{ t('hardware.probes.about') }}</p>
        <div v-if="inputs.length" class="rows">
          <div v-for="input in inputs" :key="input" class="row" :data-test="`probe-${input}`">
            <label class="label" :for="`probe-${input}`">{{
              t('hardware.probes.channel', { n: input })
            }}</label>
            <select :id="`probe-${input}`" v-model="draft.probes[input]" class="input">
              <option :value="null">{{ t('hardware.probes.none') }}</option>
              <option v-for="probe in probeTypes" :key="probe.number" :value="probe.number">
                {{ probe.name }}
              </option>
            </select>
            <p v-if="meat[Number(input) - 1] != null" class="hint">
              {{
                t('hardware.probes.now', { value: format.temperature(meat[Number(input) - 1]!) })
              }}
            </p>
          </div>
        </div>
        <p v-else class="about none" data-test="no-probes">{{ t('hardware.probes.noInputs') }}</p>
      </section>

      <section
        v-if="hardware?.settings.current_sensor"
        class="panel"
        aria-labelledby="current-title"
        data-test="current-sensor"
      >
        <div class="panel-h">
          <h2 id="current-title">{{ t('hardware.current.title') }}</h2>
        </div>
        <p class="about">{{ t('hardware.current.about', { n: CURRENT_CHANNEL }) }}</p>
        <div class="rows">
          <div class="row">
            <label class="label" for="current-type">{{ t('hardware.current.type') }}</label>
            <select id="current-type" v-model="currentType" class="input">
              <option v-for="type in currentTypes" :key="type.number" :value="type.number">
                {{ type.name }}
              </option>
            </select>
            <p v-if="amperes !== null" class="hint">
              {{ t('hardware.current.now', { value: format.decimal(amperes) }) }}
            </p>
          </div>
        </div>
      </section>

      <section class="panel" aria-labelledby="switch-title">
        <div class="panel-h">
          <h2 id="switch-title">{{ t('hardware.switch.title') }}</h2>
          <span v-if="live.status?.inputs" class="state">
            {{
              live.status.inputs.switch_closed
                ? t('hardware.switch.closed')
                : t('hardware.switch.open')
            }}
          </span>
        </div>
        <p class="about">{{ t('hardware.switch.about') }}</p>
        <div class="choices">
          <div
            v-for="light in ['light', 'uv'] as const"
            :key="light"
            class="choice"
            :data-test="`switch-${light}`"
          >
            <p class="label">{{ t(`hardware.switch.${light}`) }}</p>
            <ChoiceGroup
              v-model="draft.switch[light]"
              :label="t(`hardware.switch.${light}`)"
              :options="switchOptions(light)"
            />
          </div>
        </div>
      </section>
    </template>

    <DisplayPanel :settings="hardware?.settings" />

    <UnsavedBar
      :dirty="dirty"
      :summary="summary"
      :busy="busy"
      :outcome="outcome"
      @save="save"
      @discard="drop"
    />
  </div>
</template>

<style scoped>
.page {
  display: grid;
  gap: 18px;
  max-width: 52rem;
}

.about {
  margin: 0;
  padding: 6px 20px 0;
  color: var(--ink-2);
}

.about.none {
  padding-bottom: 20px;
}

.rows {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr));
  gap: 14px 20px;
  padding: 14px 20px 20px;
}

.row {
  display: grid;
  align-content: start;
  gap: 4px;
}

.hint {
  margin: 0;
}

.state {
  margin-left: auto;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 600;
}

.choices {
  display: grid;
  gap: 16px;
  padding: 14px 20px 20px;
}

.choice {
  display: grid;
  gap: 6px;
}

.choice .label {
  margin: 0;
}

.problem.panel {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
}
</style>
