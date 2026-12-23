<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The page "Benutzer", for admins: who can log in to the interface and with which role
  (0.6.0). Pi-Ager had one user of the web server for everything.
-->
<script setup lang="ts">
import { Pencil, Trash2, UserPlus } from '@lucide/vue'
import { computed, onMounted, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import { useAction } from '@/components/form/useAction'
import UserDialog from '@/components/users/UserDialog.vue'
import type { User } from '@/components/users/users'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const format = useFormat()
const describeError = useErrorText()
const auth = useAuthStore()

const users = ref<User[] | null>(null)
const problem = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    users.value = unwrap(await api.GET('/api/users'))
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(load)

/** With the year: it may be long ago. */
const when = (ts: number) => `${format.date(ts)}, ${format.time(ts)}`
const own = (user: User | null) => user !== null && user.id === auth.user?.id
const only = computed(() => (users.value?.length === 1 ? users.value[0]! : null))

const editing = shallowRef<User | null>(null)
const dialog = ref(false)
function edit(user: User | null): void {
  editing.value = user
  done.outcome.value = null
  dialog.value = true
}

/** The last thing that worked, under the list. */
const done = useAction()
function say(text: string): void {
  done.outcome.value = { ok: true, text }
}

async function saved(user: User): Promise<void> {
  say(t(editing.value ? 'users.changed' : 'users.added', { name: user.name }))
  await load()
  // the own name stands in the side bar too
  if (own(user)) await auth.refresh().catch(() => {})
}

const leaving = shallowRef<User | null>(null)
const asking = ref(false)
const removing = useAction()
function askRemove(user: User): void {
  leaving.value = user
  removing.outcome.value = null
  done.outcome.value = null
  asking.value = true
}
async function remove(): Promise<void> {
  const user = leaving.value
  if (!user) return
  const gone = await removing.run(async () => {
    unwrap(await api.DELETE('/api/users/{user_id}', { params: { path: { user_id: user.id } } }))
  })
  if (!gone) return
  asking.value = false
  say(t('users.removed', { name: user.name }))
  await load()
}
</script>

<template>
  <div class="page">
    <p v-if="problem" class="problem panel" role="alert">
      {{ problem }}
      <button type="button" class="btn sm" @click="load">{{ t('form.retry') }}</button>
    </p>
    <section v-if="users" class="panel" aria-labelledby="users-title">
      <div class="panel-h">
        <h2 id="users-title">{{ t('users.title') }}</h2>
      </div>
      <p class="about">{{ t('users.about') }}</p>
      <ul data-test="users">
        <li v-for="user in users" :key="user.id" class="user" :data-test="`user-${user.id}`">
          <div class="text">
            <p class="name">
              <span class="who">{{ user.name }}</span>
              <span v-if="own(user)" class="hint">({{ t('users.you') }})</span>
              <span class="badge" :class="user.role">{{ t(`roles.${user.role}.name`) }}</span>
            </p>
            <p class="hint">
              {{
                user.last_login_at === null
                  ? t('users.never')
                  : t('users.lastLogin', { when: when(user.last_login_at) })
              }}
            </p>
          </div>
          <div class="actions">
            <button
              type="button"
              class="btn sm"
              :aria-label="t('users.editOf', { name: user.name })"
              data-test="user-edit"
              @click="edit(user)"
            >
              <Pencil aria-hidden="true" />{{ t('users.edit') }}
            </button>
            <button
              v-if="!own(user)"
              type="button"
              class="btn sm ghost"
              :aria-label="t('users.removeOf', { name: user.name })"
              :title="t('users.remove')"
              data-test="user-remove"
              @click="askRemove(user)"
            >
              <Trash2 aria-hidden="true" />
            </button>
            <!-- keeps "Ändern" in line with the other rows -->
            <span v-else class="btn sm ghost placeholder" aria-hidden="true"><Trash2 /></span>
          </div>
        </li>
      </ul>
      <div class="foot">
        <p v-if="only" class="hint" data-test="users-only-one">
          {{ t('users.onlyOne', { name: only.name }) }}
        </p>
        <OutcomeLine :outcome="done.outcome.value" />
        <button type="button" class="btn primary add" data-test="user-add" @click="edit(null)">
          <UserPlus aria-hidden="true" />{{ t('users.add') }}
        </button>
      </div>
    </section>

    <UserDialog v-model:open="dialog" :user="editing" :own="own(editing)" @saved="saved" />
    <ConfirmDialog
      v-model:open="asking"
      :title="t('users.removeTitle', { name: leaving?.name ?? '' })"
      :text="t('users.removeText', { name: leaving?.name ?? '' })"
      :confirm="t('users.remove')"
      :icon="Trash2"
      :busy="removing.busy.value"
      :problem="removing.outcome.value?.text"
      test-id="remove-user"
      @confirm="remove"
    />
  </div>
</template>

<style scoped>
.page {
  display: grid;
  gap: 18px;
  max-width: 46rem;
}

.problem {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 20px;
}

.about {
  padding: 6px 20px 8px;
  color: var(--ink-2);
}

.user {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 20px;
  border-top: 1px solid var(--line);
}

.text {
  flex: 1;
  min-width: 0;
}

.name {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 8px;
}

.who {
  overflow: hidden;
  max-width: 100%;
  font-size: 15px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.badge {
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--surface-2);
  color: var(--ink-2);
  font-size: 12px;
  font-weight: 600;
}

.badge.admin {
  background: var(--accent-soft);
  color: var(--accent);
}

.actions {
  display: flex;
  gap: 6px;
}

.placeholder {
  visibility: hidden;
}

.foot {
  display: grid;
  justify-items: start;
  gap: 12px;
  padding: 14px 20px 20px;
  border-top: 1px solid var(--line);
}
</style>
