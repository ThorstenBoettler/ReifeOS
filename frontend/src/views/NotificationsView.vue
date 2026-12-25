<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Benachrichtigungen": everything of Pi-Ager's page of the same name. The
  channels save one by one in their dialogs; which events go where, the language of the
  messages and the beep sequences wait in the bar for unsaved changes, like the settings
  of the control.
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import type { Outcome } from '@/components/form/outcome'
import UnsavedBar from '@/components/form/UnsavedBar.vue'
import BeepPatterns from '@/components/notifications/BeepPatterns.vue'
import ChannelList from '@/components/notifications/ChannelList.vue'
import {
  MESSAGE_CHANNELS,
  type MessageChannel,
  type NotificationsOut,
} from '@/components/notifications/channels'
import EventRouting from '@/components/notifications/EventRouting.vue'
import {
  useDeliveryText,
  type Delivery,
  type MessageLanguage,
} from '@/components/notifications/events'
import { mergePatch, useDraft } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'

/** Each language in its own words, as in the switch for the interface. */
const LANGUAGES: { value: MessageLanguage; label: string }[] = [
  { value: 'de', label: 'Deutsch' },
  { value: 'en', label: 'English' },
]

const { t } = useI18n()
const describeError = useErrorText()
const text = useDeliveryText()

const state = ref<NotificationsOut | null>(null)
const { saved, draft, dirty, take, discard } = useDraft<Delivery>()
const loadError = ref<string | null>(null)
const busy = ref(false)
const outcome = ref<Outcome | null>(null)
let fade: ReturnType<typeof setTimeout> | undefined

/** The part of the settings on this page; the service always sends every field. */
function deliveryOf(values: components['schemas']['SettingsValues']): Delivery {
  return { notifications: values.notifications, buzzer: values.buzzer } as Delivery
}

async function loadChannels(): Promise<void> {
  state.value = unwrap(await api.GET('/api/notifications'))
}

async function load(): Promise<void> {
  loadError.value = null
  try {
    const [, settings] = await Promise.all([loadChannels(), api.GET('/api/settings')])
    const values = unwrap(settings).values
    take(deliveryOf(values))
  } catch (error) {
    loadError.value = describeError(error)
  }
}
onMounted(load)

async function reloadChannels(): Promise<void> {
  try {
    await loadChannels()
  } catch (error) {
    loadError.value = describeError(error)
  }
}

const configured = computed<MessageChannel[]>(() =>
  MESSAGE_CHANNELS.filter((channel) => state.value?.channels[channel]),
)
/** Nobody hears from a channel without an event; new ones start like that. */
const unused = computed<MessageChannel[]>(() => {
  const events = saved.value?.notifications.events
  if (!events) return []
  const used = new Set(Object.values(events).flat())
  return configured.value.filter((channel) => !used.has(channel))
})
const routable = computed(() => Object.keys(state.value?.events ?? {}))
const summary = computed(() => text.summary(saved.value, draft.value))

async function save(): Promise<void> {
  const patch = mergePatch(saved.value, draft.value) as Partial<Delivery> | undefined
  busy.value = true
  clearTimeout(fade)
  try {
    const answer = unwrap(
      await api.PATCH('/api/settings', {
        body: { ...(patch as components['schemas']['SettingsChange']), program_phase: false },
      }),
    )
    const what = summary.value
    take(deliveryOf(answer.values))
    outcome.value = {
      ok: true,
      text: answer.changed ? t('form.saved', { what }) : t('form.savedSame'),
    }
    fade = setTimeout(() => (outcome.value = null), 6000)
  } catch (error) {
    outcome.value = { ok: false, text: describeError(error) }
  } finally {
    busy.value = false
  }
}

function drop(): void {
  discard()
  outcome.value = null
}
</script>

<template>
  <div class="page">
    <p v-if="loadError" class="problem panel" role="alert">
      {{ loadError }}
      <button type="button" class="btn sm" @click="load">{{ t('form.retry') }}</button>
    </p>

    <section class="panel" aria-labelledby="channels-title">
      <div class="panel-h">
        <h2 id="channels-title">{{ t('notifications.channels') }}</h2>
      </div>
      <p class="about">{{ t('notifications.channelsAbout') }}</p>
      <ChannelList v-if="state" :state="state" :unused="unused" @changed="reloadChannels" />
    </section>

    <template v-if="draft && state">
      <section class="panel" aria-labelledby="routing-title">
        <div class="panel-h">
          <h2 id="routing-title">{{ t('notifications.routing') }}</h2>
        </div>
        <p class="about">{{ t('notifications.routingAbout') }}</p>
        <EventRouting :values="draft" :configured="configured" :routable="routable" />
      </section>

      <section class="panel" aria-labelledby="language-title">
        <div class="panel-h">
          <h2 id="language-title">{{ t('notifications.language') }}</h2>
        </div>
        <p class="about">{{ t('notifications.languageAbout') }}</p>
        <ChoiceGroup
          v-model="draft.notifications.language"
          class="language"
          :label="t('notifications.language')"
          :options="LANGUAGES"
          row
          data-test="message-language"
        />
      </section>

      <section class="panel" aria-labelledby="patterns-title">
        <div class="panel-h">
          <h2 id="patterns-title">{{ t('notifications.patterns') }}</h2>
        </div>
        <p class="about">{{ t('notifications.patternsAbout') }}</p>
        <BeepPatterns :buzzer="draft.buzzer" />
      </section>
    </template>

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
  max-width: 60rem;
}

.about {
  margin: 0;
  padding: 0 20px 8px;
  color: var(--ink-2);
}

.language {
  padding: 4px 20px 18px;
}

.problem.panel {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
}
</style>
