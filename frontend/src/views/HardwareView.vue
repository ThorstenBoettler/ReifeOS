<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Hardware": what of Pi-Ager's settings and admin pages is about the parts in
  the cabinet. Humidity correction, meat probes and the door switch wait in the bar for
  unsaved changes; new firmware goes onto the display at once (after a question).
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import type { Outcome } from '@/components/form/outcome'
import UnsavedBar from '@/components/form/UnsavedBar.vue'
import DisplayPanel from '@/components/hardware/DisplayPanel.vue'
import SensorsPanel from '@/components/hardware/SensorsPanel.vue'
import {
  draftOf,
  probeInputs,
  store,
  SWITCH_ACTIONS,
  useHardwareText,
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
    take(draftOf(unwrap(calibrations), unwrap(settings).values.switch))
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

const meat = computed(() => live.status?.meat ?? [])
const inputs = computed(() =>
  hardware.value ? probeInputs(hardware.value.settings, types.value) : [],
)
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

      <section class="panel" aria-labelledby="probes-title">
        <div class="panel-h">
          <h2 id="probes-title">{{ t('hardware.probes.title') }}</h2>
        </div>
        <p class="about">{{ t('hardware.probes.about') }}</p>
        <div v-if="inputs.length" class="rows">
          <div
            v-for="input in inputs"
            :key="input.channel"
            class="row"
            :data-test="`probe-${input.channel}`"
          >
            <label class="label" :for="`probe-${input.channel}`">{{
              t(input.current ? 'hardware.probes.currentChannel' : 'hardware.probes.channel', {
                n: input.channel,
              })
            }}</label>
            <select
              :id="`probe-${input.channel}`"
              v-model="draft.probes[input.channel]"
              class="input"
            >
              <option v-if="!input.current" :value="null">{{ t('hardware.probes.none') }}</option>
              <option v-for="probe in input.types" :key="probe.number" :value="probe.number">
                {{ probe.name }}
              </option>
            </select>
            <p v-if="!input.current && meat[Number(input.channel) - 1] != null" class="hint">
              {{
                t('hardware.probes.now', {
                  value: format.temperature(meat[Number(input.channel) - 1]!),
                })
              }}
            </p>
          </div>
        </div>
        <p v-else class="about none" data-test="no-probes">{{ t('hardware.probes.noInputs') }}</p>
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
