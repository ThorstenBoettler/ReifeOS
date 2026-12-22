<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Pi-Ager's scale wizard in three steps: measure the empty scale, then with a known
  weight, then take it off and tare. The service measures each step for a few seconds.
-->
<script setup lang="ts">
import { Check, Scale } from '@lucide/vue'
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import NumberInput from '@/components/form/NumberInput.vue'
import { useErrorText } from '@/composables/useErrorText'

const props = defineProps<{ number: number; weight: number | null }>()
const emit = defineEmits<{ done: [] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
const describeError = useErrorText()

const step = ref(1)
const grams = ref<number | null>(null)
const busy = ref(false)
const problem = ref<string | null>(null)

watch(open, (now) => {
  if (!now) return
  step.value = 1
  grams.value = null
  problem.value = null
})

const path = { params: { path: { number: props.number } } }

async function next(): Promise<void> {
  // the number counts once the box is left, which the click on this button does
  if (step.value === 2 && !grams.value) {
    problem.value = t('scales.knownMissing')
    return
  }
  busy.value = true
  problem.value = null
  try {
    if (step.value === 1 || step.value === 3) {
      unwrap(await api.POST('/api/calibrations/scales/{number}/tare', path))
    } else {
      unwrap(
        await api.POST('/api/calibrations/scales/{number}/calibrate', {
          ...path,
          body: { weight_g: grams.value ?? 0 },
        }),
      )
    }
    step.value += 1
    if (step.value === 4) emit('done')
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogOverlay class="dialog-overlay" />
      <DialogContent class="dialog panel wizard" :data-test="`wizard-${number}`">
        <DialogTitle class="title">{{ t('scales.wizardTitle', { n: number }) }}</DialogTitle>
        <DialogDescription class="text">{{ t('scales.wizardText') }}</DialogDescription>
        <ol class="steps">
          <li v-for="n in 3" :key="n" :class="{ now: step === n, done: step > n }">
            <span class="dot" aria-hidden="true">
              <Check v-if="step > n" />
              <template v-else>{{ n }}</template>
            </span>
            <span>
              {{ t(`scales.step${n}`) }}
              <span v-if="step === n" class="visually-hidden">({{ t('scales.current') }})</span>
            </span>
          </li>
        </ol>
        <div v-if="step === 2" class="weight">
          <label class="label" :for="`wizard-${number}-grams`">{{ t('scales.known') }}</label>
          <NumberInput
            :id="`wizard-${number}-grams`"
            v-model="grams"
            :label="t('scales.known')"
            :min="1"
            :max="100000"
            :step="0.1"
            unit="g"
            nullable
          />
        </div>
        <p v-if="step === 4" class="finished" role="status">
          {{
            weight === null
              ? t('scales.finished')
              : t('scales.finishedWeight', { g: Math.round(weight) })
          }}
        </p>
        <p v-if="busy" class="hint" role="status">{{ t('scales.measuring') }}</p>
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <div class="buttons">
          <DialogClose class="btn">
            {{ step === 4 ? t('scales.close') : t('form.cancel') }}
          </DialogClose>
          <button
            v-if="step < 4"
            type="button"
            class="btn primary"
            :disabled="busy"
            :data-test="`wizard-${number}-next`"
            @click="next"
          >
            <Scale aria-hidden="true" />
            {{ t(`scales.action${step}`) }}
          </button>
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.steps {
  display: grid;
  gap: 10px;
  margin: 18px 0 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  color: var(--ink-3);
}

.steps li.now {
  color: var(--ink);
  font-weight: 600;
}

.steps li.done {
  color: var(--ink-2);
}

.dot {
  display: grid;
  flex: none;
  place-items: center;
  width: 26px;
  height: 26px;
  border: 1.5px solid currentcolor;
  border-radius: 50%;
  font-size: 13px;
}

.now .dot {
  border-color: var(--accent);
  background: var(--accent);
  color: var(--accent-ink);
}

.done .dot {
  border-color: var(--good);
  color: var(--good);
}

.dot .lucide {
  width: 15px;
  height: 15px;
}

.weight {
  display: grid;
  gap: 4px;
  max-width: 14rem;
  margin: 16px 0 0 38px;
}

.finished {
  margin: 16px 0 0;
  color: var(--good);
}

.hint {
  margin: 12px 0 0;
}
</style>
