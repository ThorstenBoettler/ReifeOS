<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The target weights on the overview (mockups 1 and 3): beside each other on a wide screen,
  below each other on the phone. Only scales with a goal; a tap leads to the page "Waagen".
-->
<script setup lang="ts">
import { Scale } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { useFormat } from '@/composables/useFormat'
import type { Status } from '@/stores/live'
import type { WeightGoal } from '@/stores/weightGoals'

import GoalProgress from './GoalProgress.vue'
import { fits, useGoalText } from './useGoalText'

const props = defineProps<{ status: Status | null; goals: WeightGoal[] }>()
const { t } = useI18n()
const format = useFormat()
const text = useGoalText()

const cards = computed(() =>
  props.goals.map((goal) => {
    const weight = props.status?.weights[goal.number - 1] ?? null
    return {
      goal,
      weight,
      grams: weight === null ? t('overview.noValue') : format.grams(weight),
      loss: weight !== null && fits(goal) ? text.loss(goal, weight) : '',
    }
  }),
)
</script>

<template>
  <section v-if="cards.length" class="panel goals" :aria-label="t('goals.title')">
    <RouterLink
      v-for="card in cards"
      :key="card.goal.number"
      to="/scales"
      class="goal"
      :data-test="`goal-${card.goal.number}`"
    >
      <span class="k">
        <Scale aria-hidden="true" />{{ t('overview.scale', { n: card.goal.number }) }}
      </span>
      <span class="v">
        <span class="grams">{{ card.grams }}<span v-if="card.weight !== null">g</span></span>
        <b v-if="card.loss" data-test="goal-loss">{{ card.loss }}</b>
      </span>
      <GoalProgress :goal="card.goal" :weight="card.weight" />
    </RouterLink>
  </section>
</template>

<style scoped>
.goals {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  overflow: hidden;
}

.goal {
  display: grid;
  align-content: start;
  gap: 4px;
  padding: 16px 22px 18px;
  /* a line between two of them, whichever way they stand; the outer ones are cut off */
  box-shadow:
    -1px 0 var(--line),
    0 -1px var(--line);
  color: inherit;
  text-decoration: none;
}

.goal:hover {
  background: var(--surface-2);
  color: inherit;
}

.k {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--ink-2);
  font-size: 13px;
}

.k .lucide {
  width: 16px;
  height: 16px;
}

.v {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 8px;
}

.grams {
  font-size: 30px;
  font-stretch: 75%;
  font-weight: 450;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.grams span {
  margin-left: 3px;
  color: var(--ink-2);
  font-size: 15px;
}

.v b {
  font-size: 14px;
  font-weight: 600;
}

@media (width < 900px) {
  .goals {
    border-radius: 18px;
  }

  .goal {
    padding: 14px 16px 16px;
  }
}
</style>
