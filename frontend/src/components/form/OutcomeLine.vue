<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- What came of an errand: in green for a success, the reason in red for a failure. -->
<script setup lang="ts">
import { Check, CircleAlert } from '@lucide/vue'

import type { Outcome } from './outcome'

defineProps<{ outcome: Outcome | null }>()
</script>

<template>
  <p
    v-if="outcome"
    class="outcome-line"
    :class="{ bad: !outcome.ok }"
    :role="outcome.ok ? 'status' : 'alert'"
  >
    <Check v-if="outcome.ok" aria-hidden="true" />
    <CircleAlert v-else aria-hidden="true" />
    <span>{{ outcome.text }}</span>
  </p>
</template>

<style scoped>
.outcome-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  color: var(--good);
  font-size: 14px;
}

.outcome-line.bad {
  color: var(--danger);
}

.outcome-line .lucide {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
}
</style>
