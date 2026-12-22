<!-- SPDX-License-Identifier: GPL-3.0-only -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { api, ApiError, OfflineError, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import { useAuthStore } from '@/stores/auth'

type SystemInfo = components['schemas']['SystemInfo']

const auth = useAuthStore()
const router = useRouter()
const { t, locale } = useI18n()
const system = ref<SystemInfo | null>(null)
const problem = ref<string | null>(null)

const hardware = computed(() => {
  const kind = system.value?.hardware
  if (kind === 'simulator') return t('home.simulator')
  if (kind === 'raspberry_pi') return t('home.raspberryPi')
  return kind ?? ''
})
const started = computed(() =>
  system.value
    ? new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' }).format(
        system.value.started_at * 1000,
      )
    : '',
)

function describe(error: unknown): string {
  if (error instanceof OfflineError) return t('errors.offline')
  if (error instanceof ApiError) return error.message
  return t('errors.unknown', { message: String(error) })
}

async function logout(): Promise<void> {
  try {
    await auth.logout()
  } catch {
    // logged out here in any case
  }
  await router.replace({ name: 'login' })
}

onMounted(async () => {
  try {
    system.value = unwrap(await api.GET('/api/system'))
  } catch (error) {
    problem.value = describe(error)
  }
})
</script>

<template>
  <main class="home">
    <header>
      <span class="wordmark">{{ t('app.name') }}</span>
      <button type="button" @click="logout">{{ t('home.logout') }}</button>
    </header>
    <h1>{{ t('home.title') }}</h1>
    <p>{{ t('home.placeholder') }}</p>
    <dl v-if="system">
      <dt>{{ t('home.version') }}</dt>
      <dd data-test="version">{{ system.version }}</dd>
      <dt>{{ t('home.hardware') }}</dt>
      <dd data-test="hardware">{{ hardware }}</dd>
      <dt>{{ t('home.started') }}</dt>
      <dd>{{ started }}</dd>
    </dl>
    <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
    <p>
      <a href="/api/docs">{{ t('home.apiDocs') }}</a>
    </p>
  </main>
</template>

<style scoped>
.home {
  max-width: 48rem;
  margin: 0 auto;
  padding: 1.5rem;
}

header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.wordmark {
  color: var(--accent);
  font-weight: 800;
  letter-spacing: 0.04em;
}

dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.25rem 1rem;
}

dt {
  color: var(--muted);
}

dd {
  margin: 0;
}

.problem {
  color: var(--danger);
}
</style>
