<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script setup lang="ts">
import { Eye, EyeOff } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import AppLogo from '@/components/AppLogo.vue'
import { useErrorText } from '@/composables/useErrorText'
import { safeNext } from '@/router'
import { setupPending } from '@/setup'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const describe = useErrorText()

const name = ref('')
const password = ref('')
const repeat = ref('')
const visible = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)
const setupMode = computed(() => auth.passwordSet === false)
const askName = computed(() => auth.nameNeeded && !setupMode.value)

/** On the open hotspot of the first start the assistant goes on with the network. */
async function goOn(firstStart = false): Promise<void> {
  const setup = await setupPending(firstStart)
  await router.replace(setup ? { name: 'setup' } : safeNext(route.query.next))
}

async function retry(): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    await auth.refresh()
    if (auth.loggedIn) await goOn()
  } catch (error) {
    problem.value = describe(error)
  } finally {
    busy.value = false
  }
}

async function submit(): Promise<void> {
  problem.value = null
  if (askName.value && !name.value.trim()) {
    problem.value = t('login.nameEmpty')
    return
  }
  if (!password.value) {
    problem.value = t('login.empty')
    return
  }
  if (setupMode.value && password.value !== repeat.value) {
    problem.value = t('login.mismatch')
    return
  }
  busy.value = true
  try {
    const firstStart = setupMode.value
    if (firstStart) await auth.setup(password.value)
    else await auth.login(password.value, askName.value ? name.value.trim() : undefined)
    await goOn(firstStart)
  } catch (error) {
    problem.value = describe(error)
    // 409: set up in another browser meanwhile, or no password yet; 422: there is a second
    // user meanwhile, so it takes the name too
    if (error instanceof ApiError && [409, 422].includes(error.status))
      await auth.refresh().catch(() => {})
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  if (!auth.known) void retry()
})
</script>

<template>
  <main class="login">
    <form class="card panel" novalidate @submit.prevent="submit">
      <p class="brand">
        <AppLogo />
        <span class="wordmark">{{ t('app.name') }}</span>
      </p>

      <template v-if="auth.known">
        <h1>{{ setupMode ? t('login.setupTitle') : t('login.title') }}</h1>
        <p v-if="setupMode" class="hint">{{ t('login.setupHint') }}</p>
        <p v-else-if="route.query.restored" class="hint" role="status" data-test="login-restored">
          {{ t('login.restored') }}
        </p>

        <template v-if="askName">
          <label for="name" class="label">{{ t('login.name') }}</label>
          <input
            id="name"
            v-model="name"
            class="input"
            type="text"
            autocomplete="username"
            autocapitalize="off"
            spellcheck="false"
            autofocus
            required
          />
        </template>

        <label for="password" class="label">{{ t('login.password') }}</label>
        <div class="field">
          <input
            id="password"
            v-model="password"
            class="input"
            :type="visible ? 'text' : 'password'"
            :autocomplete="setupMode ? 'new-password' : 'current-password'"
            :autofocus="!askName"
            required
          />
          <button
            type="button"
            class="reveal"
            :aria-label="visible ? t('login.hide') : t('login.show')"
            :aria-pressed="visible"
            @click="visible = !visible"
          >
            <EyeOff v-if="visible" aria-hidden="true" />
            <Eye v-else aria-hidden="true" />
          </button>
        </div>

        <template v-if="setupMode">
          <label for="repeat" class="label">{{ t('login.repeat') }}</label>
          <input
            id="repeat"
            v-model="repeat"
            class="input"
            :type="visible ? 'text' : 'password'"
            autocomplete="new-password"
            required
          />
        </template>
      </template>

      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>

      <button v-if="auth.known" type="submit" class="btn primary submit" :disabled="busy">
        {{ busy ? t('login.busy') : setupMode ? t('login.setupSubmit') : t('login.submit') }}
      </button>
      <button
        v-else-if="problem"
        type="button"
        class="btn primary submit"
        :disabled="busy"
        @click="retry"
      >
        {{ t('login.retry') }}
      </button>

      <p v-if="auth.known && !setupMode" class="hint small">
        {{ t(askName ? 'login.forgottenAsk' : 'login.forgotten') }}
        <code>sudo -u reifeos reifeos password</code>
      </p>
    </form>
  </main>
</template>

<style scoped>
.login {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 24px 16px;
}

.card {
  width: min(100%, 380px);
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 28px 28px 24px;
  box-shadow: var(--shadow);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 18px;
}

.brand .wordmark {
  font-size: 22px;
}

h1 {
  font-size: 22px;
  font-weight: 650;
  font-stretch: 108%;
  letter-spacing: -0.01em;
}

.hint {
  margin-bottom: 4px;
}

.label {
  margin-top: 10px;
}

.field {
  position: relative;
}

.field .input {
  padding-right: 46px;
}

.reveal {
  position: absolute;
  inset: 0 0 0 auto;
  display: grid;
  place-items: center;
  width: 44px;
  padding: 0;
  border: 0;
  border-radius: 0 var(--radius) var(--radius) 0;
  background: none;
  color: var(--ink-2);
  cursor: pointer;
}

.problem {
  margin-top: 8px;
}

.submit {
  height: 42px;
  margin-top: 16px;
}

.small {
  margin-top: 10px;
  font-size: 12.5px;
}

code {
  font-size: 12px;
  white-space: nowrap;
}
</style>
