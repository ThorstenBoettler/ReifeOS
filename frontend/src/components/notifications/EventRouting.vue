<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Which event goes to which channel and which beep sequence it sounds (Pi-Ager's
  "Ereignisse" and "Alarm"), one row per event. MQTT gets every event, so it has no column.
  On a narrow screen each row becomes a block with the channels below the event.
-->
<script setup lang="ts">
import { BellRing, Mail, MessageCircle, Send, Smartphone } from '@lucide/vue'
import type { Component } from 'vue'
import { useI18n } from 'vue-i18n'

import { MESSAGE_CHANNELS, type MessageChannel } from './channels'
import { beep, EVENT_GROUPS, route, useDeliveryText, type Delivery, type EventKind } from './events'

const props = defineProps<{
  values: Delivery
  /** The channels with access data; the others can be ticked but send nothing yet. */
  configured: MessageChannel[]
  /** The events that can go to a channel, as the service says. */
  routable: string[]
}>()
const { t } = useI18n()
const text = useDeliveryText()

/** On a narrow screen the channels are icons, with this legend above the list. */
const ICONS: Record<MessageChannel, Component> = {
  webpush: BellRing,
  email: Mail,
  pushover: Smartphone,
  telegram: Send,
  openwa: MessageCircle,
}

const has = (kind: EventKind, channel: MessageChannel) =>
  props.values.notifications.events[kind]?.includes(channel) ?? false

function toggle(kind: EventKind, channel: MessageChannel, event: Event): void {
  route(props.values.notifications, kind, channel, (event.target as HTMLInputElement).checked)
}

function sound(kind: EventKind, event: Event): void {
  beep(props.values.buzzer, kind, (event.target as HTMLSelectElement).value)
}
</script>

<template>
  <div class="routing">
    <p class="legend" aria-hidden="true">
      <span
        v-for="channel in MESSAGE_CHANNELS"
        :key="channel"
        :class="{ idle: !configured.includes(channel) }"
      >
        <component :is="ICONS[channel]" />
        {{ t(`notifications.shortNames.${channel}`) }}
      </span>
    </p>
    <table>
      <thead>
        <tr>
          <th scope="col" class="event">{{ t('notifications.event') }}</th>
          <th
            v-for="channel in MESSAGE_CHANNELS"
            :key="channel"
            scope="col"
            :class="{ idle: !configured.includes(channel) }"
          >
            {{ t(`notifications.shortNames.${channel}`) }}
          </th>
          <th scope="col">{{ t('notifications.buzzer') }}</th>
        </tr>
      </thead>
      <tbody v-for="group in EVENT_GROUPS" :key="group.key">
        <tr class="group">
          <th scope="rowgroup" :colspan="MESSAGE_CHANNELS.length + 2">
            {{ t(`notifications.groups.${group.key}`) }}
          </th>
        </tr>
        <tr v-for="kind in group.kinds" :key="kind" :data-test="`route-${kind}`">
          <th scope="row" class="event">{{ text.event(kind) }}</th>
          <td
            v-for="channel in MESSAGE_CHANNELS"
            :key="channel"
            class="tick"
            :class="{ idle: !configured.includes(channel) }"
          >
            <label>
              <input
                type="checkbox"
                :checked="has(kind, channel)"
                :disabled="!routable.includes(kind)"
                :data-test="`route-${kind}-${channel}`"
                @change="toggle(kind, channel, $event)"
              />
              <component :is="ICONS[channel]" class="short" aria-hidden="true" />
              <span class="visually-hidden">
                {{ text.event(kind) }}: {{ t(`notifications.shortNames.${channel}`) }}
              </span>
            </label>
          </td>
          <td class="beep">
            <select
              class="input"
              :value="values.buzzer.events[kind] ?? ''"
              :aria-label="t('notifications.beepFor', { event: text.event(kind) })"
              :data-test="`beep-${kind}`"
              @change="sound(kind, $event)"
            >
              <option value="">{{ t('notifications.noBeep') }}</option>
              <option v-for="name in Object.keys(values.buzzer.patterns)" :key="name" :value="name">
                {{ text.pattern(name) }}
              </option>
            </select>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.routing {
  container-type: inline-size;
  padding: 0 20px 8px;
}

table {
  width: 100%;
  border-collapse: collapse;
}

th,
td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--line);
  text-align: center;
  font-weight: 500;
}

thead th {
  color: var(--ink-2);
  font-size: 13px;
}

th.event {
  text-align: left;
  font-weight: 500;
}

.idle {
  opacity: 0.6;
}

.group th {
  padding-top: 18px;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 650;
  letter-spacing: 0.02em;
  text-align: left;
  text-transform: uppercase;
}

.tick label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 40px;
  min-height: 36px;
  cursor: pointer;
}

.tick input {
  width: 18px;
  height: 18px;
  accent-color: var(--accent);
}

.short,
.legend {
  display: none;
}

.beep .input {
  width: auto;
  min-width: 7rem;
  height: 34px;
}

@container (width < 620px) {
  .routing {
    padding: 0 16px 8px;
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 14px;
    margin: 4px 0 0;
    color: var(--ink-2);
    font-size: 13px;
  }

  .legend span {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }

  .legend .lucide {
    width: 15px;
    height: 15px;
  }

  thead {
    display: none;
  }

  table,
  tbody,
  tr,
  th,
  td {
    display: block;
  }

  tr:not(.group) {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 4px;
    padding: 8px 0;
    border-bottom: 1px solid var(--line);
  }

  .group th {
    padding-top: 16px;
  }

  th,
  td {
    padding: 0;
    border: 0;
  }

  th.event {
    flex-basis: 100%;
  }

  /* five chips and the beep fit into one line, down to a screen of 360 px */
  .tick {
    flex: 1 1 34px;
    max-width: 42px;
  }

  /* the box stays for keyboard and screen reader, the chip shows its state */
  .tick label {
    position: relative;
    width: 100%;
    min-width: 0;
    min-height: 36px;
    border: 1px solid var(--line-strong);
    border-radius: var(--radius);
    color: var(--ink-2);
  }

  .tick input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    opacity: 0;
    cursor: pointer;
  }

  .tick label:has(input:checked) {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }

  .tick label:has(input:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .short {
    display: block;
    width: 18px;
    height: 18px;
  }

  .beep {
    flex: 0 0 5.9rem;
    margin-left: auto;
  }

  .beep .input {
    min-width: 0;
    width: 100%;
    padding: 0 2px 0 8px;
    font-size: 14px;
  }
}
</style>
