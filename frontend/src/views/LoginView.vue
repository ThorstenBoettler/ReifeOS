<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, OfflineError } from '@/api/client'
import { safeNext } from '@/router'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const password = ref('')
const repeat = ref('')
const visible = ref(false)
const busy = ref(false)
const problem = ref<string | null>(null)
const setupMode = computed(() => auth.passwordSet === false)

function describe(error: unknown): string {
  if (error instanceof OfflineError) return t('errors.offline')
  if (error instanceof ApiError) return error.message
  return t('errors.unknown', { message: String(error) })
}

async function goOn(): Promise<void> {
  await router.replace(safeNext(route.query.next))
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
    if (setupMode.value) await auth.setup(password.value)
    else await auth.login(password.value)
    await goOn()
  } catch (error) {
    problem.value = describe(error)
    // 409: set up in another browser meanwhile, or no password yet
    if (error instanceof ApiError && error.status === 409) await auth.refresh().catch(() => {})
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
    <form class="card" novalidate @submit.prevent="submit">
      <p class="wordmark">{{ t('app.name') }}</p>

      <template v-if="auth.known">
        <h1>{{ setupMode ? t('login.setupTitle') : t('login.title') }}</h1>
        <p v-if="setupMode" class="hint">{{ t('login.setupHint') }}</p>

        <label for="password">{{ t('login.password') }}</label>
        <div class="field">
          <input
            id="password"
            v-model="password"
            :type="visible ? 'text' : 'password'"
            :autocomplete="setupMode ? 'new-password' : 'current-password'"
            autofocus
            required
          />
          <button
            type="button"
            class="reveal"
            :aria-label="visible ? t('login.hide') : t('login.show')"
            :aria-pressed="visible"
            @click="visible = !visible"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
              <circle cx="12" cy="12" r="3" />
              <path v-if="visible" d="M4 4l16 16" />
            </svg>
          </button>
        </div>

        <template v-if="setupMode">
          <label for="repeat">{{ t('login.repeat') }}</label>
          <input
            id="repeat"
            v-model="repeat"
            :type="visible ? 'text' : 'password'"
            autocomplete="new-password"
            required
          />
        </template>
      </template>

      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>

      <button v-if="auth.known" type="submit" class="primary" :disabled="busy">
        {{ busy ? t('login.busy') : setupMode ? t('login.setupSubmit') : t('login.submit') }}
      </button>
      <button v-else-if="problem" type="button" class="primary" :disabled="busy" @click="retry">
        {{ t('login.retry') }}
      </button>

      <p v-if="auth.known && !setupMode" class="small">{{ t('login.forgotten') }}</p>
    </form>
  </main>
</template>

<style scoped>
.login {
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 1.5rem;
}

.card {
  width: min(100%, 24rem);
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 2rem;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 1rem;
  box-shadow: 0 1px 3px rgb(0 0 0 / 8%);
}

.wordmark {
  margin: 0;
  color: var(--accent);
  font-weight: 800;
  letter-spacing: 0.04em;
}

h1 {
  margin: 0.25rem 0 0.5rem;
  font-size: 1.5rem;
}

.hint,
.small {
  margin: 0 0 0.5rem;
  color: var(--muted);
}

.small {
  margin-top: 0.5rem;
  font-size: 0.85rem;
}

label {
  margin-top: 0.5rem;
  font-weight: 600;
}

.field {
  position: relative;
}

.field input {
  width: 100%;
  padding-right: 2.75rem;
}

.reveal {
  position: absolute;
  inset: 0 0 0 auto;
  width: 2.75rem;
  padding: 0;
  border: 0;
  background: none;
  color: var(--muted);
  cursor: pointer;
}

.reveal svg {
  width: 1.25rem;
  height: 1.25rem;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

.problem {
  margin: 0.5rem 0 0;
  color: var(--danger);
}

.primary {
  margin-top: 1rem;
}
</style>
