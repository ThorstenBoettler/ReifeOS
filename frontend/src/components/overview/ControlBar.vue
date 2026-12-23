<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- "Regelung läuft", the mode, the Pi's time and the button to stop or start the control. -->
<script setup lang="ts">
import { Pause, Play } from '@lucide/vue'
import {
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
} from 'reka-ui'
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'
import { useLive } from '@/stores/live'

import { controlState } from './control'
import SetpointDialog from './SetpointDialog.vue'

const props = defineProps<{
  /** On the phone: no clock, a small button. */
  compact?: boolean
}>()
const live = useLive()
const auth = useAuthStore()
const { t } = useI18n()
const format = useFormat()
const describe = useErrorText()

const state = computed(() => controlState(live.status, live.state))
const mode = computed(() => {
  const setpoints = live.status?.setpoints
  return setpoints ? t(`modesShort.${setpoints.mode}`) : ''
})

// the Pi's time, moving on between two messages
const tick = ref(Date.now())
const clock = setInterval(() => (tick.value = Date.now()), 15_000)
onBeforeUnmount(() => clearInterval(clock))
const time = computed(() =>
  live.status && !props.compact ? format.moment(tick.value / 1000 + live.clockOffset) : '',
)

const confirming = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)

async function setRunning(running: boolean): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    unwrap(await api.PUT('/api/control', { body: { running } }))
    confirming.value = false
  } catch (error) {
    problem.value = describe(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="control" :class="{ compact }">
    <span class="status" :class="state" role="status" data-test="control-state">
      <span class="dot" aria-hidden="true"></span>
      {{ t(`overview.status.${state}`) }}
    </span>
    <span v-if="mode" class="meta" data-test="mode">{{ mode }}</span>
    <span v-if="time" class="meta time">{{ time }}</span>
    <template v-if="live.status && live.state === 'open' && auth.mayOperate">
      <SetpointDialog v-if="!compact" />
      <button
        v-if="live.status.running"
        type="button"
        class="btn"
        :class="{ sm: compact }"
        :disabled="busy"
        data-test="stop-control"
        @click="confirming = true"
      >
        <Pause aria-hidden="true" />
        {{ t('overview.stop') }}
      </button>
      <button
        v-else
        type="button"
        class="btn primary"
        :class="{ sm: compact }"
        :disabled="busy"
        data-test="start-control"
        @click="setRunning(true)"
      >
        <Play aria-hidden="true" />
        {{ t('overview.start') }}
      </button>
    </template>
    <p v-if="problem && !confirming" class="problem" role="alert">{{ problem }}</p>

    <AlertDialogRoot v-model:open="confirming">
      <AlertDialogPortal>
        <AlertDialogOverlay class="dialog-overlay" />
        <AlertDialogContent class="dialog panel">
          <AlertDialogTitle class="title">{{ t('overview.stopTitle') }}</AlertDialogTitle>
          <AlertDialogDescription class="text">{{ t('overview.stopText') }}</AlertDialogDescription>
          <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
          <div class="buttons">
            <AlertDialogCancel class="btn">{{ t('overview.cancel') }}</AlertDialogCancel>
            <AlertDialogAction
              class="btn primary"
              :disabled="busy"
              @click.prevent="setRunning(false)"
            >
              <Pause aria-hidden="true" />
              {{ t('overview.stop') }}
            </AlertDialogAction>
          </div>
        </AlertDialogContent>
      </AlertDialogPortal>
    </AlertDialogRoot>
  </div>
</template>

<style scoped>
.control {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px 16px;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 13.5px;
  font-weight: 550;
  color: var(--ink-2);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--ink-3);
}

.status.running {
  color: var(--good);
}

.status.running .dot {
  background: var(--good-dot);
  box-shadow: 0 0 0 3px rgb(10 172 35 / 18%);
}

.status.safe,
.status.offline {
  color: var(--danger);
}

.status.safe .dot,
.status.offline .dot {
  background: var(--crit);
  box-shadow: 0 0 0 3px rgb(220 60 61 / 18%);
}

.status.stopped .dot,
.status.inactive .dot {
  background: var(--warn);
}

.meta {
  color: var(--ink-2);
  font-size: 13.5px;
}

.problem {
  flex-basis: 100%;
  text-align: right;
}

.compact {
  justify-content: flex-start;
  gap: 6px 10px;
}

.compact .btn {
  margin-left: auto;
}

.compact .problem {
  text-align: left;
}
</style>
