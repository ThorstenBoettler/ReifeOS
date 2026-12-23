<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Adding a user, or changing one: name, role and password. The admin passes the password
  on, so it is shown while they type it. For the own account the role and the password are
  not here (the service refuses them, see reifeos.api.users).
-->
<script setup lang="ts">
import { Save, UserPlus } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import FormDialog from '@/components/form/FormDialog.vue'
import TextField from '@/components/form/TextField.vue'
import { useErrorText } from '@/composables/useErrorText'
import { ROLES, type Role } from '@/stores/auth'

import type { User } from './users'

const props = defineProps<{
  /** Whom to change; `null` for a new user. */
  user: User | null
  /** It is the one who is logged in. */
  own: boolean
}>()
const emit = defineEmits<{ saved: [user: User] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
const describeError = useErrorText()

const name = ref('')
const role = ref<Role>('viewer')
const password = ref('')
const busy = ref(false)
const problem = ref<string | null>(null)

watch(
  open,
  (now) => {
    if (!now) return
    name.value = props.user?.name ?? ''
    role.value = props.user?.role ?? 'viewer'
    password.value = ''
    problem.value = null
  },
  { immediate: true },
)

const roles = computed(() =>
  [...ROLES].reverse().map((value) => ({
    value,
    label: t(`roles.${value}.name`),
    hint: t(`roles.${value}.about`),
  })),
)

async function save(): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    const user = props.user
      ? unwrap(
          await api.PATCH('/api/users/{user_id}', {
            params: { path: { user_id: props.user.id } },
            body: {
              name: name.value,
              ...(!props.own && { role: role.value }),
              ...(password.value && { password: password.value }),
            },
          }),
        )
      : unwrap(
          await api.POST('/api/users', {
            body: { name: name.value, role: role.value, password: password.value },
          }),
        )
    open.value = false
    emit('saved', user)
  } catch (error) {
    problem.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="user ? t('users.editTitle', { name: user.name }) : t('users.add')"
    :confirm="user ? t('form.save') : t('users.addConfirm')"
    :icon="user ? Save : UserPlus"
    :busy="busy"
    :problem="problem"
    test-id="user-dialog"
    @confirm="save"
  >
    <TextField id="user-name" v-model="name" :label="t('users.name')" required />
    <div v-if="!own" class="group">
      <p class="label">{{ t('users.role') }}</p>
      <ChoiceGroup v-model="role" :label="t('users.role')" :options="roles" />
    </div>
    <TextField
      v-if="!own"
      id="user-password"
      v-model="password"
      :label="user ? t('users.newPassword') : t('users.password')"
      :hint="user ? t('users.newPasswordHint', { name: user.name }) : t('users.passwordHint')"
      :required="!user"
    />
    <p v-if="own" class="hint">{{ t('users.ownRole') }} {{ t('users.ownPassword') }}</p>
  </FormDialog>
</template>

<style scoped>
.group {
  display: grid;
  gap: 6px;
}
</style>
