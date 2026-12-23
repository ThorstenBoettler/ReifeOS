<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The cabinet of the overview mockup: the display with the live values at the top, each
  relay where its hardware sits, scales and the first meat probe at the meat. Drawn on a
  400 x 790 grid; the labels on top scale with the width (container query units).
-->
<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'

import { inside } from './control'
import { relay, type RelayKey } from './relays'

const props = defineProps<{ status: Status | null; stale: boolean }>()
const { t } = useI18n()
const format = useFormat()

/**
 * Where each relay's label sits, on the 400 x 790 grid of the drawing. Light and UV show
 * as lamps; they and the dehumidifier, which has no place of its own, are listed below.
 */
const PLACES: Partial<Record<RelayKey, [number, number]>> = {
  exhaust_fan: [100, 207],
  circulation_fan: [278, 256],
  humidifier: [142, 614],
  heating: [262, 574],
  cooling: [222, 698],
}
/** The measured values below the meat stand in one row, right under the longest piece. */
const TAGS_Y = 500
const SCALES: [number, number][] = [
  [44, TAGS_Y],
  [252, TAGS_Y],
]
const PROBE: [number, number] = [146, TAGS_Y]

const climate = computed(() => inside(props.status))
const setpoints = computed(() => props.status?.setpoints ?? null)
const on = (key: RelayKey) => Boolean(props.status?.relays[key])
const sensorFailed = computed(() => Boolean(props.status?.failed_sensors.includes('climate')))

const chips = computed(() =>
  (Object.entries(PLACES) as [RelayKey, [number, number]][]).map(([key, [x, y]]) => ({
    key,
    icon: relay(key).icon,
    on: on(key),
    style: place(x, y),
  })),
)
const scales = computed(() =>
  (props.status?.weights ?? []).slice(0, SCALES.length).map((grams, index) => ({
    n: index + 1,
    value: grams === null ? t('overview.noValue') : `${format.grams(grams)} g`,
    style: place(...SCALES[index]!),
  })),
)
const probe = computed(() => {
  const meat = props.status?.meat ?? []
  if (meat.length === 0) return null
  const value = meat[0]
  return {
    value:
      value === null || value === undefined
        ? t('overview.noValue')
        : `${format.temperature(value)} °C`,
    style: place(...PROBE),
  }
})

function place(x: number, y: number): Record<string, string> {
  return { left: `${(x / 400) * 100}%`, top: `${(y / 790) * 100}%` }
}

function value(number: number | undefined, digits: 'temperature' | 'humidity'): string {
  return number === undefined ? t('overview.noValue') : format[digits](number)
}
</script>

<template>
  <figure class="cabinet" :class="{ stale }" :aria-label="t('overview.cabinet')">
    <svg class="drawing" viewBox="0 0 400 790" aria-hidden="true">
      <defs>
        <linearGradient id="cabinet-steel" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" class="steel-1" />
          <stop offset="0.55" class="steel-2" />
          <stop offset="1" class="steel-3" />
        </linearGradient>
        <linearGradient id="cabinet-inside" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" class="inside-1" />
          <stop offset="0.18" class="inside-2" />
          <stop offset="1" class="inside-3" />
        </linearGradient>
        <linearGradient id="cabinet-light" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stop-color="#fff3c4" stop-opacity="0.75" />
          <stop offset="1" stop-color="#fff3c4" stop-opacity="0" />
        </linearGradient>
        <pattern
          id="cabinet-net"
          width="14"
          height="14"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(45)"
        >
          <path d="M0 0H14M0 0V14" stroke="#D8C9A6" stroke-width="1.3" opacity="0.85" />
        </pattern>
        <pattern id="cabinet-bloom" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="4" cy="5" r="2.2" fill="#CFCABB" />
          <circle cx="13" cy="12" r="1.6" fill="#D4CFC1" />
          <circle cx="10" cy="3" r="1" fill="#C8C2B1" />
          <circle cx="3" cy="15" r="1.2" fill="#CBC5B5" />
        </pattern>
        <clipPath id="cabinet-coppa">
          <rect x="250" y="310" width="70" height="178" rx="31" />
        </clipPath>
      </defs>
      <ellipse cx="200" cy="778" rx="205" ry="9" class="shadow" />
      <rect x="34" y="756" width="40" height="18" rx="4" class="foot" />
      <rect x="326" y="756" width="40" height="18" rx="4" class="foot" />
      <rect
        x="0.5"
        y="0.5"
        width="399"
        height="762"
        rx="26"
        fill="url(#cabinet-steel)"
        class="edge"
      />
      <!-- display -->
      <rect x="20" y="20" width="360" height="150" rx="14" class="screen" />
      <!-- window -->
      <rect
        x="20"
        y="186"
        width="360"
        height="476"
        rx="14"
        fill="url(#cabinet-inside)"
        class="edge"
      />
      <rect x="385" y="300" width="7" height="230" rx="3.5" class="handle" />
      <!-- exhaust vent -->
      <rect x="38" y="200" width="54" height="24" rx="5" class="part" />
      <path d="M50 205v14M59 205v14M68 205v14M77 205v14" class="slots" />
      <!-- light and UV -->
      <path
        v-if="on('light')"
        d="M168 200h64l60 170h-184Z"
        fill="url(#cabinet-light)"
        data-test="light-on"
      />
      <rect
        x="168"
        y="193"
        width="64"
        height="7"
        rx="3.5"
        class="lamp"
        :class="{ on: on('light') }"
      />
      <rect x="240" y="194" width="34" height="5" rx="2.5" class="uv" :class="{ on: on('uv') }" />
      <!-- circulation fan -->
      <circle cx="336" cy="228" r="23" class="part" />
      <g class="fan" :class="{ on: on('circulation_fan') }">
        <path
          d="M336 228c-2-8 0-14 6-15 5 0 6 6 2 10m-8 5c8-2 14 0 15 6 0 5-6 6-10 2m-5-8c2 8 0 14-6 15-5 0-6-6-2-10m8-5c-8 2-14 0-15-6 0-5 6-6 10-2"
        />
      </g>
      <!-- load cells, rods -->
      <path d="M117 187V262M258 187V262" class="rod" />
      <rect x="102" y="260" width="30" height="18" rx="3" class="cell" />
      <rect x="243" y="260" width="30" height="18" rx="3" class="cell" />
      <path d="M117 278V290M258 278V290" class="rod" />
      <rect x="42" y="288" width="150" height="7" rx="3.5" class="bar" />
      <rect x="212" y="288" width="146" height="7" rx="3.5" class="bar" />
      <path
        d="M70 295V314M117 295V312M164 295V316M285 295V312"
        stroke="#A8916C"
        stroke-width="1.6"
      />
      <!-- the meat -->
      <rect x="54" y="312" width="32" height="150" rx="16" fill="#E7E4DA" />
      <rect x="54" y="312" width="32" height="150" rx="16" fill="url(#cabinet-bloom)" />
      <rect x="101" y="310" width="32" height="166" rx="16" fill="#9A4743" />
      <path
        d="M101 334h32M101 356h32M101 378h32M101 400h32M101 422h32M101 444h32"
        stroke="#C9B28A"
        stroke-width="1.4"
      />
      <path d="M117 310V476" stroke="#C9B28A" stroke-width="1.2" opacity="0.7" />
      <rect x="148" y="316" width="32" height="140" rx="16" fill="#A1534B" />
      <rect x="148" y="316" width="32" height="140" rx="16" fill="#E7E4DA" opacity="0.55" />
      <rect
        x="148"
        y="316"
        width="32"
        height="140"
        rx="16"
        fill="url(#cabinet-bloom)"
        opacity="0.8"
      />
      <rect x="250" y="310" width="70" height="178" rx="31" fill="#8B3B3C" />
      <rect
        x="250"
        y="310"
        width="70"
        height="178"
        fill="url(#cabinet-net)"
        clip-path="url(#cabinet-coppa)"
      />
      <!-- meat probe -->
      <template v-if="probe">
        <path d="M126 420C150 450 172 466 178 500" class="cable" />
        <circle cx="126" cy="420" r="3.2" class="cable-end" />
      </template>
      <!-- climate sensor -->
      <rect x="342" y="318" width="20" height="30" rx="4" class="sensor" />
      <path d="M347 326h10M347 332h10M347 338h10" class="slots" />
      <!-- humidifier -->
      <path
        v-if="on('humidifier')"
        d="M58 588c-6-10 6-14 0-24M78 586c-6-12 7-16 0-28M98 588c-6-10 6-14 0-24"
        class="mist"
      />
      <rect x="38" y="594" width="94" height="52" rx="9" class="box" />
      <rect x="50" y="616" width="40" height="18" rx="4" class="water" />
      <!-- heater -->
      <rect
        x="282"
        y="638"
        width="80"
        height="9"
        rx="4.5"
        class="heater"
        :class="{ on: on('heating') }"
      />
      <!-- compressor -->
      <path
        d="M40 684H210M40 692H210M40 700H210M40 708H210M40 716H210M40 724H210M40 732H210M40 740H210"
        class="grille"
      />
    </svg>

    <div class="display">
      <div class="half">
        <p class="label"><i class="temp" aria-hidden="true"></i>{{ t('overview.temperature') }}</p>
        <p class="reading" data-test="temperature">
          {{ value(climate?.temperature, 'temperature') }}<span>°C</span>
        </p>
        <p v-if="setpoints" class="set">
          {{ t('overview.setpoint', { value: `${format.temperature(setpoints.temperature)} °C` }) }}
        </p>
      </div>
      <div class="half">
        <p class="label"><i class="hum" aria-hidden="true"></i>{{ t('overview.humidity') }}</p>
        <p class="reading" data-test="humidity">
          {{ value(climate?.humidity, 'humidity') }}<span>%</span>
        </p>
        <p v-if="setpoints" class="set">
          {{ t('overview.setpoint', { value: `${format.humidity(setpoints.humidity)} %` }) }}
        </p>
      </div>
    </div>

    <span
      v-for="chip in chips"
      :key="chip.key"
      class="chip"
      :class="{ on: chip.on }"
      :style="chip.style"
      :data-test="`relay-${chip.key}`"
    >
      <component :is="chip.icon" aria-hidden="true" />
      {{ t(`relays.${chip.key}`) }} {{ chip.on ? t('relays.on') : t('relays.off') }}
    </span>
    <span
      class="chip small"
      :class="{ failed: sensorFailed }"
      :style="place(324, 354)"
      data-test="climate-sensor"
    >
      {{ t('overview.climateSensor') }}
    </span>
    <span v-if="status?.defrosting" class="chip on defrost" :style="place(222, 732)">
      {{ t('overview.defrosting') }}
    </span>

    <div
      v-for="scale in scales"
      :key="scale.n"
      class="tag"
      :style="scale.style"
      :data-test="`scale-${scale.n}`"
    >
      <span class="k">{{ t('overview.scale', { n: scale.n }) }}</span>
      <span class="v">{{ scale.value }}</span>
    </div>
    <div v-if="probe" class="tag" :style="probe.style" data-test="probe-1">
      <span class="k">{{ t('overview.probe', { n: 1 }) }}</span>
      <span class="v">{{ probe.value }}</span>
    </div>
  </figure>
</template>

<style scoped>
.cabinet {
  position: relative;
  width: 100%;
  max-width: 400px;
  margin: 0 auto;
  aspect-ratio: 400 / 790;
  container-type: inline-size;
  --u: calc(100cqw / 400);

  --steel-1: #dde3de;
  --steel-2: #d3dad4;
  --steel-3: #c4ccc6;
  --inside-1: #d9e0d8;
  --inside-2: #e4e9e3;
  --inside-3: #e6ebe4;
  --part: #cdd5cf;
  --part-edge: #b2bcb5;
  --edge: #a7b2ab;
  --metal: #8e9993;
  --cell: #7f8b85;
  --foot: #9faaa3;
  --screen: #1f2b2a;
}

:root[data-theme='dark'] .cabinet {
  --steel-1: #3a4648;
  --steel-2: #334042;
  --steel-3: #2b3638;
  --inside-1: #202b2c;
  --inside-2: #263234;
  --inside-3: #283436;
  --part: #3b4849;
  --part-edge: #4b5a5b;
  --edge: #4b5a5b;
  --metal: #6f7c77;
  --cell: #5f6c67;
  --foot: #4b5a5b;
  --screen: #0f1617;
}

.cabinet.stale .display,
.cabinet.stale .chip,
.cabinet.stale .tag {
  opacity: 0.55;
}

.drawing {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.steel-1 {
  stop-color: var(--steel-1);
}
.steel-2 {
  stop-color: var(--steel-2);
}
.steel-3 {
  stop-color: var(--steel-3);
}
.inside-1 {
  stop-color: var(--inside-1);
}
.inside-2 {
  stop-color: var(--inside-2);
}
.inside-3 {
  stop-color: var(--inside-3);
}

.shadow {
  fill: rgb(29 42 40 / 10%);
}

.foot {
  fill: var(--foot);
}

.edge {
  stroke: var(--edge);
}

.screen {
  fill: var(--screen);
}

.handle {
  fill: var(--edge);
}

.part,
.box,
.sensor {
  fill: var(--part);
  stroke: var(--part-edge);
}

.box,
.sensor {
  fill: var(--surface);
}

.slots {
  stroke: var(--part-edge);
  stroke-width: 2;
  stroke-linecap: round;
}

.lamp {
  fill: var(--surface);
  stroke: var(--part-edge);
}

.lamp.on {
  fill: #fff6d6;
  stroke: #e8c95a;
}

.uv {
  fill: var(--part);
}

.uv.on {
  fill: #a78bfa;
}

.fan path {
  fill: none;
  stroke: var(--ink);
  stroke-width: 2;
  stroke-linecap: round;
  transform-origin: 336px 228px;
}

.fan.on path {
  animation: spin 1.6s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.rod {
  stroke: var(--metal);
  stroke-width: 2.5;
}

.bar {
  fill: var(--metal);
}

.cell {
  fill: var(--cell);
}

.cable {
  fill: none;
  stroke: #55615d;
  stroke-width: 2;
  stroke-linecap: round;
}

.cable-end {
  fill: #55615d;
}

.mist {
  fill: none;
  stroke: #8fb0c6;
  stroke-width: 2;
  stroke-linecap: round;
}

.water {
  fill: #bfd4e2;
}

.heater {
  fill: var(--part-edge);
}

.heater.on {
  fill: #e0703a;
}

.grille {
  stroke: var(--part-edge);
  stroke-width: 2.4;
  stroke-linecap: round;
}

/* The display: dark in both themes, like the Nextion */
.display {
  position: absolute;
  left: calc(20 * var(--u));
  top: calc(20 * var(--u));
  display: grid;
  grid-template-columns: 1fr 1fr;
  width: calc(360 * var(--u));
  height: calc(150 * var(--u));
  color: #e9efea;
}

.half {
  padding: calc(16 * var(--u)) 0 0 calc(20 * var(--u));
}

.half + .half {
  border-left: 1px solid rgb(233 239 234 / 14%);
}

.label,
.set {
  display: flex;
  align-items: center;
  gap: calc(8 * var(--u));
  font-size: calc(13 * var(--u));
  color: #a9b8b2;
}

.label i {
  width: calc(14 * var(--u));
  height: 3px;
  border-radius: 2px;
}

.label .temp {
  background: #d4892a;
}

.label .hum {
  background: #3e9bdb;
}

.reading {
  margin-top: calc(8 * var(--u));
  font-size: calc(70 * var(--u));
  font-stretch: 70%;
  font-weight: 340;
  line-height: 1;
  letter-spacing: -0.01em;
}

.reading span {
  margin-left: calc(4 * var(--u));
  font-size: calc(24 * var(--u));
  font-stretch: 90%;
  font-weight: 400;
  color: #c9d4cf;
}

.set {
  margin-top: calc(8 * var(--u));
}

/* Labels on the drawing */
.chip {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: calc(6 * var(--u));
  height: calc(28 * var(--u));
  padding: 0 calc(11 * var(--u)) 0 calc(9 * var(--u));
  border: 1px solid var(--line-strong);
  border-radius: calc(14 * var(--u));
  background: var(--surface);
  color: var(--ink-2);
  font-size: calc(12.5 * var(--u));
  font-weight: 600;
  white-space: nowrap;
}

.chip .lucide {
  width: calc(15 * var(--u));
  height: calc(15 * var(--u));
}

.chip.on {
  border-color: var(--ink);
  background: var(--ink);
  color: var(--on-ink);
}

.chip.small {
  height: calc(24 * var(--u));
  padding: 0 calc(8 * var(--u));
  font-size: calc(11.5 * var(--u));
}

.chip.failed {
  border-color: var(--crit);
  color: var(--danger);
}

.chip.defrost {
  padding-left: calc(11 * var(--u));
}

.tag {
  position: absolute;
  display: grid;
  padding: calc(5 * var(--u)) calc(9 * var(--u)) calc(6 * var(--u));
  border: 1px solid var(--line-strong);
  border-radius: calc(8 * var(--u));
  background: var(--surface);
  line-height: 1.25;
  white-space: nowrap;
}

.tag .k {
  font-size: calc(11.5 * var(--u));
  color: var(--ink-2);
}

.tag .v {
  font-size: calc(15 * var(--u));
  font-weight: 650;
}
</style>
