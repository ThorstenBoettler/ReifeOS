<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Which parts the service uses (Pi-Ager's "change sensors", "scales", "TFT Display"): the
  [hardware] part of the configuration file, as the service runs with it.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { HardwareOut } from './draft'

const props = defineProps<{ state: HardwareOut }>()
const { t } = useI18n()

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
    { key: 'backend', value: t(`hardware.parts.backends.${String(s.backend)}`) },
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
    </div>
    <div class="body">
      <dl class="facts" data-test="parts">
        <template v-for="row in rows" :key="row.key">
          <dt>{{ t(`hardware.parts.${row.key}`) }}</dt>
          <dd>{{ row.value }}</dd>
        </template>
      </dl>
      <p v-if="state.config_file" class="hint">
        {{ t('hardware.parts.howToChange', { file: state.config_file }) }}
      </p>
    </div>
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
</style>
