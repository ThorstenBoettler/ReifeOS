<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  A new password for the one who is logged in. Their other browsers are logged out by it,
  this one stays.
-->
<script setup lang="ts">
import { KeyRound } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import { useAction } from '@/components/form/useAction'
import { useAuthStore } from '@/stores/auth'

const MIN_LENGTH = 8
const { t } = useI18n()
const auth = useAuthStore()
const current = ref('')
const next = ref('')
const repeat = ref('')
const action = useAction()

const problem = computed(() => {
  if (next.value && next.value.length < MIN_LENGTH)
    return t('account.password.short', { n: MIN_LENGTH })
  if (repeat.value && repeat.value !== next.value) return t('account.password.different')
  return ''
})
const ready = computed(
  () => current.value !== '' && next.value.length >= MIN_LENGTH && next.value === repeat.value,
)

async function change(): Promise<void> {
  if (!ready.value) return
  const done = await action.run(async () => {
    unwrap(
      await api.PUT('/api/auth/password', {
        body: { current_password: current.value, new_password: next.value },
      }),
    )
    return t('account.password.changed')
  })
  if (done) {
    current.value = ''
    next.value = ''
    repeat.value = ''
  }
}
</script>

<template>
  <section class="panel" aria-labelledby="password-title">
    <div class="panel-h">
      <h2 id="password-title">{{ t('account.password.title') }}</h2>
    </div>
    <form class="body" @submit.prevent="change">
      <p class="hint">{{ t('account.password.about') }}</p>
      <!-- for the browser's password manager -->
      <input
        type="text"
        name="username"
        autocomplete="username"
        :value="auth.user?.name ?? ''"
        hidden
      />
      <TextField
        id="password-current"
        v-model="current"
        type="password"
        autocomplete="current-password"
        :label="t('account.password.current')"
      />
      <div class="pair">
        <TextField
          id="password-new"
          v-model="next"
          type="password"
          autocomplete="new-password"
          :label="t('account.password.new')"
        />
        <TextField
          id="password-repeat"
          v-model="repeat"
          type="password"
          autocomplete="new-password"
          :label="t('account.password.repeat')"
        />
      </div>
      <p v-if="problem" class="hint warn">{{ problem }}</p>
      <div>
        <button
          type="submit"
          class="btn"
          :disabled="!ready || action.busy.value"
          data-test="password-change"
        >
          <KeyRound aria-hidden="true" />
          {{ t('account.password.change') }}
        </button>
      </div>
      <OutcomeLine :outcome="action.outcome.value" />
    </form>
  </section>
</template>

<style scoped>
.body {
  display: grid;
  gap: 12px;
  padding: 12px 20px 20px;
}

.hint {
  margin: 0;
}

.warn {
  color: var(--danger);
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

@media (width < 560px) {
  .pair {
    grid-template-columns: 1fr;
  }
}
</style>
