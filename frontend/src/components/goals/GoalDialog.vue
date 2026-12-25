<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The target weight of a scale: in grams or as a loss in percent, whichever one has in
  mind; the other follows. The start comes from the history of the weight and can be
  corrected, e.g. with the weight from the kitchen scale.
-->
<script setup lang="ts">
import { Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import FormDialog from '@/components/form/FormDialog.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'
import { useLiveStore } from '@/stores/live'
import { useWeightGoalsStore } from '@/stores/weightGoals'

import { lossPercent } from './useGoalText'

const props = defineProps<{ number: number }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
const format = useFormat()
const describeError = useErrorText()
const goals = useWeightGoalsStore()
const live = useLiveStore()
const auth = useAuthStore()

const goal = computed(() => goals.of(props.number))
/** Since when it hangs there; `null`: nothing does, the start is now. */
const since = ref<number | null>(null)
const start = ref<number | null>(null)
const target = ref<number | null>(null)
const percent = ref<number | null>(null)
/** What was typed last; the other one follows. */
let typed: 'target' | 'percent' = 'target'
const loading = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)

const id = (field: string) => `goal-${props.number}-${field}`

watch(open, (now) => {
  if (now) void begin()
})

async function begin(): Promise<void> {
  problem.value = null
  typed = 'target'
  const known = goal.value
  // something else hangs there now: a new goal from the beginning
  if (known && known.state !== 'changed') {
    since.value = known.start_at
    start.value = known.start_g
    setTarget(known.target_g)
    return
  }
  since.value = start.value = target.value = percent.value = null
  loading.value = true
  try {
    const found = unwrap(
      await api.GET('/api/weight-goals/{number}/start', {
        params: { path: { number: props.number } },
      }),
    )
    since.value = found.start_at
    start.value = found.start_g === null ? null : Math.round(found.start_g)
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    loading.value = false
  }
}

function setStart(grams: number | null): void {
  start.value = grams
  if (typed === 'target') setTarget(target.value)
  else setPercent(percent.value)
}

function setTarget(grams: number | null): void {
  typed = 'target'
  target.value = grams
  percent.value =
    grams === null || !start.value ? null : Math.round(lossPercent(start.value, grams) * 10) / 10
}

function setPercent(value: number | null): void {
  typed = 'percent'
  percent.value = value
  target.value = value === null || !start.value ? null : Math.round(start.value * (1 - value / 100))
}

async function save(): Promise<void> {
  if (!start.value) problem.value = t('goals.startMissing')
  else if (!target.value) problem.value = t('goals.targetMissing')
  else if (target.value >= start.value) problem.value = t('goals.notLighter')
  else {
    const now = Math.floor(Date.now() / 1000 + live.clockOffset)
    const wanted = {
      start_at: since.value ?? now,
      start_g: start.value,
      target_g: target.value,
    }
    await send(() => goals.save(props.number, wanted))
  }
}

async function send(task: () => Promise<void>): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    await task()
    open.value = false
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('goals.dialogTitle', { n: number })"
    :text="t('goals.dialogText')"
    :confirm="t('form.save')"
    :busy="busy"
    :blocked="loading"
    :problem="problem"
    :test-id="`goal-dialog-${number}`"
    @confirm="save"
  >
    <div class="field">
      <label class="label" :for="id('start')">{{ t('goals.start') }}</label>
      <NumberInput
        :id="id('start')"
        :model-value="start"
        :label="t('goals.start')"
        :min="1"
        :max="1000000"
        unit="g"
        nullable
        @update:model-value="setStart"
      />
      <p v-if="!loading" class="hint" data-test="goal-since">
        {{
          since === null ? t('goals.nothing') : t('goals.since', { time: format.dayTime(since) })
        }}
      </p>
    </div>
    <div class="either">
      <div class="field">
        <label class="label" :for="id('target')">{{ t('goals.target') }}</label>
        <NumberInput
          :id="id('target')"
          :model-value="target"
          :label="t('goals.target')"
          :min="1"
          :max="1000000"
          unit="g"
          nullable
          @update:model-value="setTarget"
        />
      </div>
      <span class="or">{{ t('goals.or') }}</span>
      <div class="field">
        <label class="label" :for="id('percent')">{{ t('goals.percent') }}</label>
        <NumberInput
          :id="id('percent')"
          :model-value="percent"
          :label="t('goals.percent')"
          :min="0"
          :max="99"
          :step="0.1"
          unit="%"
          nullable
          @update:model-value="setPercent"
        />
      </div>
    </div>
    <!-- only an admin may open that page -->
    <p v-if="auth.isAdmin" class="hint">{{ t('goals.message') }}</p>
    <button
      v-if="goal"
      type="button"
      class="btn ghost remove"
      :disabled="busy"
      :data-test="`goal-remove-${number}`"
      @click="send(() => goals.remove(number))"
    >
      <Trash2 aria-hidden="true" />
      {{ t('goals.remove') }}
    </button>
  </FormDialog>
</template>

<style scoped>
.field {
  display: grid;
  gap: 4px;
}

.either {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 10px 14px;
}

.or {
  padding-bottom: 10px;
  color: var(--ink-2);
}

.remove {
  justify-self: start;
  margin-left: -16px;
}
</style>
