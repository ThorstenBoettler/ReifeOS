<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The channels of Pi-Ager's page "Benachrichtigungen" and the new WhatsApp: whether each
  is set up, set up or change it, send a test message, remove it. Browser push has a list of
  devices instead of access data (PushDialog.vue).
-->
<script setup lang="ts">
import {
  BellRing,
  Mail,
  MessageCircle,
  Pencil,
  Plus,
  Radio,
  Send,
  Smartphone,
  Trash2,
} from '@lucide/vue'
import { computed, ref, type Component } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import type { Outcome } from '@/components/form/outcome'
import { useErrorText } from '@/composables/useErrorText'

import ChannelDialog from './ChannelDialog.vue'
import {
  CHANNELS,
  describeChannel,
  type Channel,
  type FormChannel,
  type NotificationsOut,
} from './channels'
import { forgetOwn, type PushDevice } from './push'
import PushDialog from './PushDialog.vue'

const props = defineProps<{
  state: NotificationsOut
  /** Set up, but no event goes there yet. */
  unused: Channel[]
}>()
const emit = defineEmits<{ changed: [] }>()
const { t } = useI18n()
const describeError = useErrorText()

const ICONS: Record<Channel, Component> = {
  email: Mail,
  pushover: Smartphone,
  telegram: Send,
  openwa: MessageCircle,
  webpush: BellRing,
  mqtt: Radio,
}

const editing = ref<FormChannel | null>(null)
const pushOpen = ref(false)
const removing = ref<Channel | null>(null)
const testing = ref<Channel | null>(null)
const busy = ref(false)
const problem = ref<string | null>(null)
/** The last result per channel: test sent, saved, removed or why not. */
const outcomes = ref<Partial<Record<Channel, Outcome>>>({})

const name = (channel: Channel) => t(`notifications.names.${channel}`)
const stored = (channel: Channel) => props.state.channels[channel] ?? null

const devices = computed(() => (stored('webpush')?.devices ?? []) as PushDevice[])

const rows = computed(() =>
  CHANNELS.map((channel) => {
    const config = stored(channel)
    const recipients = Array.isArray(config?.recipients) ? config.recipients.length : 0
    const details = config
      ? [
          describeChannel(channel, config),
          recipients ? t('notifications.recipients', recipients) : '',
          channel === 'webpush' ? devices.value.map((device) => device.name).join(', ') : '',
        ].filter(Boolean)
      : []
    let state = t(config ? 'notifications.setUp' : 'notifications.notSetUp')
    let good = config !== null
    if (channel === 'mqtt' && config && props.state.mqtt_connected !== null) {
      good = props.state.mqtt_connected
      state = t(good ? 'notifications.connected' : 'notifications.disconnected')
    }
    return { channel, config, details: details.join(' · '), state, good, icon: ICONS[channel] }
  }),
)

function editLabel(channel: Channel, isSetUp: boolean): string {
  if (!isSetUp) return 'notifications.setUpButton'
  return channel === 'webpush' ? 'notifications.push.devices' : 'notifications.change'
}

const dialogOpen = computed({
  get: () => editing.value !== null,
  set: (open: boolean) => {
    if (!open) editing.value = null
  },
})
const removeOpen = computed({
  get: () => removing.value !== null,
  set: (open: boolean) => {
    if (!open) removing.value = null
  },
})

function edit(channel: Channel): void {
  if (channel === 'webpush') pushOpen.value = true
  else editing.value = channel
}

function switchedOn(device: string): void {
  outcomes.value.webpush = { ok: true, text: t('notifications.push.isOn', { name: device }) }
  emit('changed')
}

function saved(channel: Channel): void {
  outcomes.value[channel] = { ok: true, text: t('notifications.saved', { name: name(channel) }) }
  emit('changed')
}

async function test(channel: Channel): Promise<void> {
  testing.value = channel
  delete outcomes.value[channel]
  try {
    unwrap(await api.POST('/api/notifications/{channel}/test', { params: { path: { channel } } }))
    outcomes.value[channel] = {
      ok: true,
      text: t('notifications.testSent', { name: name(channel) }),
    }
  } catch (error) {
    outcomes.value[channel] = { ok: false, text: describeError(error) }
  } finally {
    testing.value = null
    // a browser that no longer wants messages has just left the list
    if (channel === 'webpush') emit('changed')
  }
}

function askRemove(channel: Channel): void {
  problem.value = null
  removing.value = channel
}

async function remove(): Promise<void> {
  const channel = removing.value
  if (!channel) return
  busy.value = true
  problem.value = null
  try {
    unwrap(await api.DELETE('/api/notifications/{channel}', { params: { path: { channel } } }))
    if (channel === 'webpush') await forgetOwn()
    removing.value = null
    outcomes.value[channel] = {
      ok: true,
      text: t('notifications.removed', { name: name(channel) }),
    }
    emit('changed')
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ul class="channels">
    <li
      v-for="row in rows"
      :key="row.channel"
      class="channel"
      :data-test="`channel-${row.channel}`"
    >
      <component :is="row.icon" class="icon" aria-hidden="true" />
      <div class="about">
        <p class="name">
          {{ name(row.channel) }}
          <span class="state" :class="{ on: row.good }">{{ row.state }}</span>
        </p>
        <p v-if="row.details" class="details">{{ row.details }}</p>
        <p
          v-if="outcomes[row.channel]"
          class="outcome"
          :class="{ problem: !outcomes[row.channel]!.ok }"
          :role="outcomes[row.channel]!.ok ? 'status' : 'alert'"
        >
          {{ outcomes[row.channel]!.text }}
        </p>
        <p v-if="unused.includes(row.channel)" class="unused">{{ t('notifications.unused') }}</p>
      </div>
      <div class="actions">
        <button
          type="button"
          class="btn sm"
          :data-test="`edit-${row.channel}`"
          @click="edit(row.channel)"
        >
          <Pencil v-if="row.config" aria-hidden="true" />
          <Plus v-else aria-hidden="true" />
          {{ t(editLabel(row.channel, row.config !== null)) }}
          <span class="visually-hidden">{{ name(row.channel) }}</span>
        </button>
        <template v-if="row.config">
          <button
            type="button"
            class="btn sm"
            :disabled="testing !== null"
            :data-test="`test-${row.channel}`"
            @click="test(row.channel)"
          >
            <Send aria-hidden="true" />
            {{ testing === row.channel ? t('notifications.testing') : t('notifications.test') }}
            <span class="visually-hidden">{{ name(row.channel) }}</span>
          </button>
          <button
            type="button"
            class="btn sm ghost"
            :data-test="`remove-${row.channel}`"
            @click="askRemove(row.channel)"
          >
            <Trash2 aria-hidden="true" />
            <span class="visually-hidden"
              >{{ t('notifications.remove') }} {{ name(row.channel) }}</span
            >
          </button>
        </template>
        <!-- keeps "Einrichten" in line with "Test senden" of the rows that are set up -->
        <span v-else class="btn sm ghost placeholder" aria-hidden="true"><Trash2 /></span>
      </div>
    </li>
  </ul>

  <ChannelDialog
    v-if="editing"
    v-model:open="dialogOpen"
    :channel="editing"
    :stored="stored(editing)"
    @saved="saved(editing)"
  />
  <PushDialog
    v-model:open="pushOpen"
    :devices="devices"
    @on="switchedOn"
    @changed="emit('changed')"
  />
  <ConfirmDialog
    v-model:open="removeOpen"
    :title="t('notifications.removeTitle', { name: removing ? name(removing) : '' })"
    :text="
      removing === 'webpush'
        ? t('notifications.push.removeText')
        : t('notifications.removeText', { name: removing ? name(removing) : '' })
    "
    :confirm="t('notifications.remove')"
    :icon="Trash2"
    :busy="busy"
    :problem="problem"
    test-id="remove-channel"
    @confirm="remove"
  />
</template>

<style scoped>
.channels {
  container-type: inline-size;
  margin: 0;
  padding: 0;
  list-style: none;
}

.channel {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 4px 14px;
  padding: 14px 20px;
  border-top: 1px solid var(--line);
}

.channel:first-child {
  border-top: 0;
}

.icon {
  width: 22px;
  height: 22px;
  color: var(--ink-2);
}

.about {
  min-width: 0;
}

.about p {
  margin: 0;
}

.name {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  font-weight: 600;
}

.state {
  color: var(--ink-3);
  font-size: 13px;
  font-weight: 500;
}

.state.on {
  color: var(--good);
}

.details {
  overflow: hidden;
  color: var(--ink-2);
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.outcome {
  margin-top: 4px;
  color: var(--good);
  font-size: 14px;
}

.unused {
  margin-top: 4px;
  color: var(--ink-2);
  font-size: 14px;
}

.outcome.problem {
  color: var(--danger);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.placeholder {
  visibility: hidden;
}

@container (width < 520px) {
  .channel {
    grid-template-columns: auto 1fr;
  }

  .actions {
    grid-column: 2;
    justify-content: flex-start;
  }
}
</style>
