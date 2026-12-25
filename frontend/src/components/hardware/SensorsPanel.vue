<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Which parts the service uses (Pi-Ager's "change sensors", "scales", "TFT Display"): the
  [hardware] part of the configuration file, as the service runs with it. "Ändern" has
  the system helper write them and restart the service; the panel waits for it.
-->
<script setup lang="ts">
import { LoaderCircle, Pencil } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import OutcomeLine from '@/components/form/OutcomeLine.vue'

import type { HardwareOut } from './draft'
import PartsDialog from './PartsDialog.vue'
import { useRestart } from './restart'

const props = defineProps<{ state: HardwareOut }>()
/** The service runs again (with the new parts or the old ones): load everything anew. */
const emit = defineEmits<{ restarted: [] }>()
const { t } = useI18n()
const editing = ref(false)
const restart = useRestart()

async function restarting(before: number): Promise<void> {
  if (await restart.wait(before)) emit('restarted')
}

/** The parts are those of the real cabinet, a demo must not change them. */
const demo = computed(() => props.state.settings.demo === true)

const hex = (value: unknown) =>
  typeof value === 'number' ? `0x${value.toString(16).padStart(2, '0')}` : ''

/** "SHT3x (0x44)", with the type's usual address when none is set. */
function sensor(type: unknown, address: unknown): string {
  const kind = props.state.sensor_types.find((k) => k.value === type)
  if (!kind) return String(type)
  return `${kind.label} (${hex(typeof address === 'number' ? address : kind.addresses[0])})`
}

const rows = computed(() => {
  const s = props.state.settings
  const yes = (on: unknown, detail = '') =>
    on
      ? detail
        ? `${t('hardware.parts.yes')}, ${detail}`
        : t('hardware.parts.yes')
      : t('hardware.parts.no')
  const external = !s.external_sensor
    ? t('hardware.parts.no')
    : s.external_sensor_type === 'mithermometer'
      ? `MiThermometer ${typeof s.mithermometer === 'string' ? s.mithermometer : ''}`
      : sensor(s.external_sensor_type, s.external_sensor_address)
  return [
    {
      key: 'backend',
      value: demo.value ? t('system.demo') : t(`hardware.parts.backends.${String(s.backend)}`),
    },
    { key: 'sensor', value: sensor(s.sensor_type, s.sensor_address) },
    { key: 'external', value: external },
    { key: 'meatProbes', value: String(s.meat_probes) },
    { key: 'current', value: yes(s.current_sensor) },
    { key: 'scales', value: String(s.scales) },
    { key: 'display', value: yes(s.display, `${String(s.display_port)}`) },
    {
      key: 'camera',
      value: yes(s.camera, `${String(s.camera_width)} × ${String(s.camera_height)}`),
    },
    {
      key: 'relays',
      value: s.relays_active_low ? t('hardware.parts.activeLow') : t('hardware.parts.activeHigh'),
    },
  ]
})
</script>

<template>
  <section class="panel" aria-labelledby="parts-title">
    <div class="panel-h">
      <h2 id="parts-title">{{ t('hardware.parts.title') }}</h2>
      <button
        type="button"
        class="btn sm edit"
        :disabled="restart.waiting.value || demo"
        data-test="parts-edit"
        @click="editing = true"
      >
        <Pencil aria-hidden="true" />
        {{ t('hardware.parts.change') }}
      </button>
    </div>
    <div class="body">
      <dl class="facts" data-test="parts">
        <template v-for="row in rows" :key="row.key">
          <dt>{{ t(`hardware.parts.${row.key}`) }}</dt>
          <dd>{{ row.value }}</dd>
        </template>
      </dl>
      <p v-if="restart.waiting.value" class="waiting" role="status" data-test="parts-restarting">
        <LoaderCircle class="spin" aria-hidden="true" />
        {{ t('hardware.parts.restarting') }}
      </p>
      <OutcomeLine :outcome="restart.outcome.value" />
      <p v-if="demo" class="hint" data-test="parts-demo">{{ t('hardware.parts.notInDemo') }}</p>
      <p v-if="state.config_file" class="hint">
        {{ t('hardware.parts.where', { file: state.config_file }) }}
      </p>
    </div>
    <PartsDialog v-model:open="editing" :state="state" @restarting="restarting" />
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
  margin: 0;
  overflow-wrap: anywhere;
}

.edit {
  margin-left: auto;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: var(--ink-2);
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
