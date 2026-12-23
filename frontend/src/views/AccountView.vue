<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- The page "Mein Konto", for every role: who is logged in, what they may do, the password. -->
<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import PasswordPanel from '@/components/account/PasswordPanel.vue'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const auth = useAuthStore()
</script>

<template>
  <div class="stack">
    <section v-if="auth.user" class="panel" aria-labelledby="account-title">
      <div class="panel-h">
        <h2 id="account-title">{{ t('account.title') }}</h2>
      </div>
      <dl>
        <dt>{{ t('account.name') }}</dt>
        <dd data-test="account-name">{{ auth.user.name }}</dd>
        <dt>{{ t('account.role') }}</dt>
        <dd data-test="account-role">
          {{ t(`roles.${auth.user.role}.name`) }}
          <span class="hint">{{ t(`roles.${auth.user.role}.about`) }}</span>
        </dd>
      </dl>
    </section>
    <PasswordPanel />
  </div>
</template>

<style scoped>
.stack {
  display: grid;
  gap: 18px;
  max-width: 46rem;
}

dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 20px;
  padding: 14px 20px 18px;
}

dt {
  color: var(--ink-2);
}

dd {
  min-width: 0;
  overflow-wrap: anywhere;
  font-weight: 550;
}

.hint {
  display: block;
  font-weight: 450;
}
</style>
