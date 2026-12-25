<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The events, newest first: alarms, warnings and messages of the service. New ones come
  in live; each can be marked as seen, or all at once. Pi-Ager's page "Logs" showed its
  log file for this.
-->
<script setup lang="ts">
import { Check, CheckCheck, Download, Info, OctagonAlert, TriangleAlert } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'
import { useAuthStore } from '@/stores/auth'
import { useLiveStore } from '@/stores/live'

type Event = components['schemas']['EventOut']

/** As many as the service gives at once by default. */
const PAGE = 100

const i18n = useI18n()
const { t, locale } = i18n
const serviceText = useServiceText()
const auth = useAuthStore()
const format = useFormat()
const describeError = useErrorText()
const live = useLiveStore()

const events = ref<Event[]>([])
const openOnly = ref(false)
const more = ref(false)
const loading = ref(false)
const problem = ref<string | null>(null)

/** The service sends every text in German and English. Start and stop of the service were
 * stored without a text by the first versions, some kinds never have one. */
function text(event: Event): string {
  const message = serviceText(event.message, event.message_en)
  if (message) return message
  if (event.kind === 'service_started') {
    const version = event.data.version
    return t('events.started', { version: typeof version === 'string' ? version : '' })
  }
  if (event.kind === 'service_stopped') return t('events.stopped')
  const key = `eventKinds.${event.kind}`
  return i18n.te(key) ? t(key) : event.kind
}

const ICONS = { info: Info, warning: TriangleAlert, alarm: OctagonAlert } as const
function icon(severity: string) {
  return ICONS[severity as keyof typeof ICONS] ?? Info
}

async function load(before?: number): Promise<void> {
  loading.value = true
  try {
    const page = unwrap(
      await api.GET('/api/events', {
        params: { query: { limit: PAGE, open: openOnly.value, ...(before && { before }) } },
      }),
    )
    events.value = before ? [...events.value, ...page] : page
    more.value = page.length === PAGE
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    loading.value = false
  }
}
onMounted(() => void load())
watch(openOnly, () => void load())

function loadOlder(): void {
  const last = events.value.at(-1)
  if (last) void load(last.id)
}

// every new event, also several in a row before the page draws again (hence sync)
watch(
  () => live.event,
  (event) => {
    if (!event || event.id === null) return
    const id = event.id
    if (events.value.some((known) => known.id === id)) return
    events.value = [{ ...event, id }, ...events.value]
  },
  { flush: 'sync' },
)

const unseen = computed(() => events.value.filter((event) => event.acknowledged_at === null))

async function acknowledge(event: Event): Promise<void> {
  try {
    unwrap(
      await api.POST('/api/events/{event_id}/acknowledge', {
        params: { path: { event_id: event.id } },
      }),
    )
    const now = Math.floor(Date.now() / 1000)
    events.value = openOnly.value
      ? events.value.filter((known) => known.id !== event.id)
      : events.value.map((known) =>
          known.id === event.id ? { ...known, acknowledged_at: now } : known,
        )
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}

async function acknowledgeAll(): Promise<void> {
  try {
    unwrap(await api.POST('/api/events/acknowledge'))
    await load()
  } catch (error) {
    problem.value = describeError(error)
  }
}
</script>

<template>
  <section class="panel events" aria-labelledby="events-title">
    <div class="panel-h">
      <h2 id="events-title">{{ t('events.title') }}</h2>
      <div class="tools">
        <label class="open">
          <ToggleSwitch v-model="openOnly" data-test="events-open" />
          {{ t('events.openOnly') }}
        </label>
        <button
          v-if="auth.mayOperate"
          type="button"
          class="btn sm"
          data-test="events-acknowledge-all"
          :disabled="!unseen.length"
          @click="acknowledgeAll"
        >
          <CheckCheck aria-hidden="true" />
          {{ t('events.acknowledgeAll') }}
        </button>
        <a
          class="btn sm"
          :href="`/api/events/export?lang=${locale}`"
          download
          data-test="events-export"
        >
          <Download aria-hidden="true" />
          {{ t('events.export') }}
        </a>
      </div>
    </div>
    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <p v-if="!loading && !events.length && !problem" class="empty">
      {{ openOnly ? t('events.noneOpen') : t('events.none') }}
    </p>
    <ul class="list" data-test="events">
      <li
        v-for="event in events"
        :key="event.id"
        class="event"
        :class="[event.severity, { seen: event.acknowledged_at !== null }]"
        data-test="event"
      >
        <component :is="icon(event.severity)" class="icon" aria-hidden="true" />
        <div class="text">
          <p class="message">{{ text(event) }}</p>
          <p class="meta">
            <time :datetime="new Date(event.ts * 1000).toISOString()">{{
              format.moment(event.ts)
            }}</time>
            · {{ t(`events.severity.${event.severity}`) }}
          </p>
        </div>
        <button
          v-if="event.acknowledged_at === null && auth.mayOperate"
          type="button"
          class="btn sm ghost"
          :title="t('events.acknowledge')"
          data-test="event-acknowledge"
          @click="acknowledge(event)"
        >
          <Check aria-hidden="true" />
          <span class="visually-hidden">{{ t('events.acknowledge') }}</span>
        </button>
      </li>
    </ul>
    <p v-if="more" class="older">
      <button type="button" class="btn sm" :disabled="loading" @click="loadOlder">
        {{ t('events.older') }}
      </button>
    </p>
  </section>
</template>

<style scoped>
.events {
  padding-bottom: 8px;
}

.panel-h {
  flex-wrap: wrap;
  align-items: center;
  row-gap: 10px;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.open {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--ink-2);
}

.problem,
.empty {
  margin: 12px 20px 4px;
}

.empty {
  color: var(--ink-2);
}

.list {
  margin-top: 10px;
}

.event {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 20px;
  border-top: 1px solid var(--line);
}

.icon {
  flex: none;
  width: 20px;
  height: 20px;
  margin-top: 1px;
  color: var(--ink-3);
}

.warning .icon {
  color: color-mix(in srgb, var(--warn) 80%, var(--ink));
}

.alarm .icon {
  color: var(--crit);
}

.text {
  flex: 1;
  min-width: 0;
}

.message {
  overflow-wrap: anywhere;
}

.alarm:not(.seen) .message {
  font-weight: 600;
}

.meta {
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--ink-2);
}

.seen .message,
.seen .icon {
  opacity: 0.65;
}

.older {
  padding: 12px 20px 8px;
  text-align: center;
}
</style>
