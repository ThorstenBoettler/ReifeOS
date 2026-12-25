<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The way to a target weight: a bar from the start to the target, and the date below. -->
<script setup lang="ts">
import { computed } from 'vue'

import type { WeightGoal } from '@/stores/weightGoals'

import { fits, useGoalText } from './useGoalText'

const props = defineProps<{
  goal: WeightGoal
  /** The weight right now, in grams. */
  weight: number | null
}>()
const text = useGoalText()

const grams = computed(() => props.weight ?? props.goal.weight_g)
const share = computed(() =>
  grams.value !== null && fits(props.goal) ? text.share(props.goal, grams.value) : 0,
)
const color = computed(() => (props.goal.number === 2 ? 'var(--weight-2)' : 'var(--weight)'))
const span = computed(() => text.span(props.goal))
</script>

<template>
  <div class="progress" :style="{ '--goal-color': color }">
    <span class="bar" aria-hidden="true"><i :style="{ width: `${share * 100}%` }"></i></span>
    <span class="ends">
      <span>{{ text.start(goal) }}</span>
      <span data-test="goal-target">{{ text.target(goal) }}</span>
    </span>
    <span class="outlook" :class="goal.state" data-test="goal-outlook">
      {{ text.outlook(goal) }}
    </span>
    <span v-if="span" class="span" data-test="goal-span">{{ span }}</span>
  </div>
</template>

<style scoped>
.progress {
  display: grid;
}

.bar {
  position: relative;
  height: 8px;
  border-radius: 4px;
  background: var(--line);
}

/* the target at the end */
.bar::after {
  position: absolute;
  top: -4px;
  right: 0;
  bottom: -4px;
  width: 2px;
  background: var(--ink);
  content: '';
}

.bar i {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: var(--goal-color);
}

.ends {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0 12px;
  margin-top: 7px;
  color: var(--ink-2);
  font-size: 13px;
}

.outlook {
  margin-top: 8px;
  color: var(--ink-2);
}

.outlook.forecast,
.outlook.reached {
  color: var(--ink);
  font-size: 15px;
  font-weight: 650;
}

.outlook.reached {
  color: var(--good);
}

.span {
  color: var(--ink-2);
  font-size: 13px;
}
</style>
