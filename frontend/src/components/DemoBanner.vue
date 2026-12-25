<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  On every page while the demo mode is on: nobody may take the simulated values for those of
  the cabinet, or forget that nothing controls it.
-->
<script setup lang="ts">
import { FlaskConical } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const auth = useAuthStore()
const route = useRoute()
</script>

<template>
  <div class="demo" role="status" data-test="demo-banner">
    <FlaskConical aria-hidden="true" />
    <p>
      <strong>{{ t('demo.title') }}:</strong> {{ t('demo.banner') }}
      <RouterLink v-if="auth.isAdmin && route.name !== 'hardware'" to="/settings/hardware">{{
        t('demo.toSwitch')
      }}</RouterLink>
    </p>
  </div>
</template>

<style scoped>
.demo {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 16px 32px 0;
  padding: 10px 14px;
  border: 1px solid var(--warn);
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--warn) 14%, var(--surface));
  color: var(--ink);
  font-size: 14px;
  line-height: 1.4;
}

.demo p {
  margin: 0;
}

.demo .lucide {
  flex: none;
  width: 18px;
  height: 18px;
  margin-top: 1px;
}

@media (width < 900px) {
  .demo {
    margin: max(12px, env(safe-area-inset-top)) 16px 0;
  }
}
</style>
