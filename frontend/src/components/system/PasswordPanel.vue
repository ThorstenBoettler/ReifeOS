<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- A new password for the login. Every other browser is logged out by it, this one stays. -->
<script setup lang="ts">
import { KeyRound } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import { useAction } from '@/components/form/useAction'

const MIN_LENGTH = 8
const { t } = useI18n()
const current = ref('')
const next = ref('')
const repeat = ref('')
const action = useAction()

const problem = computed(() => {
  if (next.value && next.value.length < MIN_LENGTH)
    return t('system.password.short', { n: MIN_LENGTH })
  if (repeat.value && repeat.value !== next.value) return t('system.password.different')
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
    return t('system.password.changed')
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
      <h2 id="password-title">{{ t('system.password.title') }}</h2>
    </div>
    <form class="body" @submit.prevent="change">
      <p class="hint">{{ t('system.password.about') }}</p>
      <!-- for the browser's password manager -->
      <input type="text" name="username" autocomplete="username" value="reifeos" hidden />
      <TextField
        id="password-current"
        v-model="current"
        type="password"
        autocomplete="current-password"
        :label="t('system.password.current')"
      />
      <div class="pair">
        <TextField
          id="password-new"
          v-model="next"
          type="password"
          autocomplete="new-password"
          :label="t('system.password.new')"
        />
        <TextField
          id="password-repeat"
          v-model="repeat"
          type="password"
          autocomplete="new-password"
          :label="t('system.password.repeat')"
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
          {{ t('system.password.change') }}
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
