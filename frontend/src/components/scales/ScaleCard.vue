<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  One scale: the weight now, the loss since the running program started, and tare,
  calibrate (wizard) or enter the two values by hand, e.g. Pi-Ager's.
-->
<script setup lang="ts">
import { PencilLine, Scale, Target } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import FormDialog from '@/components/form/FormDialog.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'

import ScaleWizard from './ScaleWizard.vue'

type ScaleOut = components['schemas']['ScaleOut']

const props = defineProps<{
  scale: ScaleOut
  weight: number | null
  /** Grams at the start of the running program, if there is one with weights. */
  start: { grams: number; at: number } | null
}>()
const emit = defineEmits<{ changed: [] }>()
const { t, locale } = useI18n()
const auth = useAuthStore()
const format = useFormat()
const describeError = useErrorText()

const calibrated = computed(() => Boolean(props.scale.reference_unit))
/** "12,4 % weniger seit Programmstart …", or more, or unchanged. */
const loss = computed(() => {
  if (!props.start || props.weight === null || props.start.grams <= 0) return null
  const percent = ((props.start.grams - props.weight) / props.start.grams) * 100
  const shown = new Intl.NumberFormat(locale.value, {
    maximumFractionDigits: 1,
    minimumFractionDigits: 1,
  }).format(Math.abs(percent))
  const words = { since: format.day(props.start.at), from: format.grams(props.start.grams) }
  if (Math.abs(percent) < 0.05) return t('scales.lossNone', words)
  return t(percent > 0 ? 'scales.loss' : 'scales.gain', { ...words, percent: shown })
})

// tare
const taring = ref(false)
const tare = useAction()
async function confirmTare(): Promise<void> {
  const done = await tare.run(async () => {
    unwrap(
      await api.POST('/api/calibrations/scales/{number}/tare', {
        params: { path: { number: props.scale.number } },
      }),
    )
  })
  if (done) {
    taring.value = false
    result.outcome.value = { ok: true, text: t('scales.tared') }
    emit('changed')
  }
}

// wizard
const wizard = ref(false)
const result = useAction()
function calibratedNow(): void {
  result.outcome.value = { ok: true, text: t('scales.calibrated') }
  emit('changed')
}

// by hand
const entering = ref(false)
const values = ref<{ reference_unit: number | null; offset: number | null }>({
  reference_unit: null,
  offset: null,
})
const enterBusy = ref(false)
const enterProblem = ref<string | null>(null)
function enter(): void {
  values.value = {
    reference_unit: props.scale.reference_unit ?? null,
    offset: props.scale.offset ?? 0,
  }
  enterProblem.value = null
  entering.value = true
}
async function saveValues(): Promise<void> {
  if (!values.value.reference_unit) {
    enterProblem.value = t('scales.referenceMissing')
    return
  }
  enterBusy.value = true
  enterProblem.value = null
  try {
    unwrap(
      await api.PUT('/api/calibrations/scales/{number}', {
        params: { path: { number: props.scale.number } },
        body: {
          reference_unit: values.value.reference_unit ?? 0,
          offset: values.value.offset ?? 0,
        },
      }),
    )
    entering.value = false
    result.outcome.value = { ok: true, text: t('scales.valuesSaved') }
    emit('changed')
  } catch (error) {
    enterProblem.value = describeError(error)
  } finally {
    enterBusy.value = false
  }
}
</script>

<template>
  <section
    class="panel card"
    :aria-labelledby="`scale-${scale.number}-title`"
    :data-test="`scale-${scale.number}`"
  >
    <div class="panel-h">
      <h2 :id="`scale-${scale.number}-title`">{{ t('scales.scale', { n: scale.number }) }}</h2>
      <span class="state" :class="{ ok: calibrated }">
        {{ calibrated ? t('scales.isCalibrated') : t('scales.notCalibrated') }}
      </span>
    </div>
    <div class="body">
      <p class="weight" data-test="weight">
        <template v-if="weight !== null">
          {{ format.grams(weight) }}<span class="unit">&nbsp;g</span>
        </template>
        <template v-else>–</template>
      </p>
      <p v-if="loss" class="loss" data-test="loss">{{ loss }}</p>
      <dl v-if="calibrated" class="values">
        <dt>{{ t('scales.referenceUnit') }}</dt>
        <dd>{{ format.decimalOrWhole(scale.reference_unit ?? 0) }}</dd>
        <dt>{{ t('scales.offset') }}</dt>
        <dd>{{ format.decimalOrWhole(scale.offset ?? 0) }}</dd>
      </dl>
      <OutcomeLine :outcome="result.outcome.value" />
      <div v-if="auth.mayOperate" class="buttons">
        <button
          type="button"
          class="btn"
          :disabled="!calibrated"
          :data-test="`tare-${scale.number}`"
          @click="taring = true"
        >
          <Target aria-hidden="true" />
          {{ t('scales.tare') }}
        </button>
        <button
          v-if="auth.isAdmin"
          type="button"
          class="btn"
          :data-test="`calibrate-${scale.number}`"
          @click="wizard = true"
        >
          <Scale aria-hidden="true" />
          {{ t('scales.calibrate') }}
        </button>
        <button
          v-if="auth.isAdmin"
          type="button"
          class="btn ghost"
          :data-test="`enter-${scale.number}`"
          @click="enter"
        >
          <PencilLine aria-hidden="true" />
          {{ t('scales.enter') }}
        </button>
      </div>
    </div>

    <ScaleWizard
      v-model:open="wizard"
      :number="scale.number"
      :weight="weight"
      @done="calibratedNow"
    />
    <ConfirmDialog
      v-model:open="taring"
      :title="t('scales.tareTitle', { n: scale.number })"
      :text="t('scales.tareText')"
      :confirm="t('scales.tare')"
      :icon="Target"
      :busy="tare.busy.value"
      :problem="tare.outcome.value?.ok === false ? tare.outcome.value.text : null"
      :test-id="`tare-dialog-${scale.number}`"
      @confirm="confirmTare"
    />
    <FormDialog
      v-model:open="entering"
      :title="t('scales.enterTitle', { n: scale.number })"
      :text="t('scales.enterText')"
      :confirm="t('form.save')"
      :busy="enterBusy"
      :problem="enterProblem"
      :test-id="`enter-dialog-${scale.number}`"
      @confirm="saveValues"
    >
      <div class="field">
        <label class="label" :for="`scale-${scale.number}-ref`">{{
          t('scales.referenceUnit')
        }}</label>
        <NumberInput
          :id="`scale-${scale.number}-ref`"
          v-model="values.reference_unit"
          :label="t('scales.referenceUnit')"
          :step="0.0001"
          :max-digits="4"
          nullable
        />
      </div>
      <div class="field">
        <label class="label" :for="`scale-${scale.number}-offset`">{{ t('scales.offset') }}</label>
        <NumberInput
          :id="`scale-${scale.number}-offset`"
          v-model="values.offset"
          :label="t('scales.offset')"
          :step="0.0001"
          :max-digits="4"
        />
      </div>
    </FormDialog>
  </section>
</template>

<style scoped>
.state {
  margin-left: auto;
  color: var(--ink-3);
  font-size: 13px;
  font-weight: 600;
}

.state.ok {
  color: var(--good);
}

.body {
  display: grid;
  gap: 12px;
  padding: 8px 20px 20px;
}

.weight {
  margin: 0;
  color: var(--weight);
  font-size: 44px;
  font-stretch: 80%;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.unit {
  font-size: 22px;
  font-weight: 500;
}

.loss {
  margin: -4px 0 0;
  color: var(--ink-2);
}

.values {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 4px 16px;
  margin: 0;
  font-size: 14px;
}

dt {
  color: var(--ink-2);
}

dd {
  margin: 0;
  font-variant-numeric: tabular-nums;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.field {
  display: grid;
  gap: 4px;
}
</style>
