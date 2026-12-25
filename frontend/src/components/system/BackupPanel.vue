<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The backup onto a share of the NAS (Pi-Ager's "backup"), decided in step 3.5: only the
  data (database, configuration, access data) while the cabinet keeps running, no image of
  the SD card. Where it goes, how many to keep, and a backup now. The share is NFS, which
  trusts the address of the Pi, or SMB with a user and a password (0.10.0). Saving tries the
  share out at once (0.10.1); the settings stay even if the NAS is off right now. The Pi can
  also back up by itself every few days (0.11.0). It deletes only old backups of its own, never
  one made by hand (0.11.1).
-->
<script setup lang="ts">
import { HardDriveUpload, Save } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import type { components } from '@/api/schema'
import ChoiceGroup from '@/components/form/ChoiceGroup.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import type { Outcome } from '@/components/form/outcome'
import OutcomeLine from '@/components/form/OutcomeLine.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useAction } from '@/components/form/useAction'
import { same } from '@/composables/useDraft'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'
import { useServiceText } from '@/composables/useServiceText'

type BackupOut = components['schemas']['BackupOut']
type Protocol = NonNullable<BackupOut['settings']['protocol']>
interface Form {
  protocol: Protocol
  share: string
  user: string
  password: string
  options: string
  name: string
  keep: number | null
  auto: boolean
  days: number | null
  at: string
}

/** Stands for the stored password; sent back, it stays. */
const KEPT = '***'
const NO_LOGIN = { user: '', password: '' }
/** What the switch offers first: once a week, at night. */
const DAYS = 7
const AT = '03:00'

const { t } = useI18n()
const serviceText = useServiceText()
const format = useFormat()
const describeError = useErrorText()

const state = ref<BackupOut | null>(null)
const problem = ref<string | null>(null)
const form = ref<Form>({
  protocol: 'nfs',
  share: '',
  ...NO_LOGIN,
  options: 'soft',
  name: '',
  keep: 3,
  auto: false,
  days: DAYS,
  at: AT,
})
const saving = useAction()
const running = useAction()
const checking = ref(false)
const checked = ref<Outcome | null>(null)
let poll: ReturnType<typeof setTimeout> | undefined

function formOf(backup: BackupOut): Form {
  const settings = backup.settings
  return {
    protocol: settings.protocol ?? 'nfs',
    share: settings.share ?? '',
    user: settings.user ?? '',
    password: '',
    options: settings.options ?? 'soft',
    name: settings.name ?? '',
    keep: settings.keep ?? 3,
    auto: settings.auto_days != null,
    days: settings.auto_days ?? DAYS,
    at: settings.auto_at ?? AT,
  }
}

function take(next: BackupOut, keepForm = false): void {
  state.value = next
  if (!keepForm) form.value = formOf(next)
  clearTimeout(poll)
  if (next.running) poll = setTimeout(() => void load(true), 2000)
}

async function load(keepForm = false): Promise<void> {
  try {
    take(unwrap(await api.GET('/api/system/backup')), keepForm)
    problem.value = null
  } catch (error) {
    problem.value = describeError(error)
  }
}
onMounted(() => void load())
onBeforeUnmount(() => clearTimeout(poll))

const changed = computed(() => state.value !== null && !same(form.value, formOf(state.value)))

const protocols = computed(() =>
  (['nfs', 'smb'] as const).map((value) => ({
    value,
    label: t(`system.backup.protocols.${value}`),
    hint: t(`system.backup.protocolHints.${value}`),
  })),
)
const smb = computed(() => form.value.protocol === 'smb')
const passwordKept = computed(() => state.value?.settings.password === KEPT)

/** Share, login and options of one kind mean nothing to the other: start empty, or with
 * what is stored for that kind. */
function choose(protocol: Protocol): void {
  if (protocol === form.value.protocol || state.value === null) return
  const stored = formOf(state.value)
  const { share, user, options } =
    stored.protocol === protocol ? stored : { share: '', user: '', options: 'soft' }
  form.value = { ...form.value, protocol, share, user, options, password: '' }
}

async function save(): Promise<void> {
  checked.value = null
  const saved = await saving.run(async () => {
    const login = {
      user: form.value.user.trim() || null,
      password: form.value.password || (passwordKept.value ? KEPT : ''),
    }
    const body = {
      protocol: form.value.protocol,
      share: form.value.share.trim() || null,
      ...(smb.value ? login : { user: null, password: '' }),
      options: form.value.options.trim() || 'soft',
      name: form.value.name.trim() || null,
      keep: form.value.keep ?? 3,
      auto_days: form.value.auto ? (form.value.days ?? DAYS) : null,
      auto_at: form.value.at || AT,
    }
    take(unwrap(await api.PUT('/api/system/backup', { body })))
    return t('system.backup.saved')
  })
  if (saved && state.value?.settings.share) await check()
}

/** Tries the stored share out and says whether a backup would arrive. */
async function check(): Promise<void> {
  checking.value = true
  try {
    const answer = unwrap(await api.POST('/api/system/backup/check'))
    const message = serviceText(answer.message, answer.message_en)
    checked.value = answer.ok
      ? { ok: true, text: t('system.backup.checkOk') }
      : { ok: false, text: t('system.backup.checkFailed', { message }) }
  } catch (error) {
    const message = describeError(error)
    checked.value = { ok: false, text: t('system.backup.checkFailed', { message }) }
  } finally {
    checking.value = false
  }
}

async function start(): Promise<void> {
  checked.value = null
  await running.run(async () => {
    take(unwrap(await api.POST('/api/system/backup')), true)
  })
}

const next = computed(() => {
  const at = state.value?.next_auto_at
  return at == null ? '' : t('system.backup.next', { when: format.moment(at) })
})

const last = computed(() => {
  const done = state.value?.last
  if (!done) return null
  const what = t(done.auto ? 'system.backup.lastAuto' : 'system.backup.last')
  const when = format.dayTime(done.at)
  if (!done.ok) {
    const message = serviceText(done.message, done.message_en)
    return { ok: false, text: t('system.backup.failed', { what, when, message }) }
  }
  return {
    ok: true,
    text: t('system.backup.done', {
      what,
      when,
      file: done.file ?? '',
      size: done.bytes !== null ? format.size(done.bytes) : '–',
      seconds: format.decimal(done.seconds),
    }),
  }
})
</script>

<template>
  <section class="panel" aria-labelledby="backup-title">
    <div class="panel-h">
      <h2 id="backup-title">{{ t('system.backup.title') }}</h2>
    </div>
    <div class="body">
      <p class="hint">{{ t('system.backup.about') }}</p>
      <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
      <form v-if="state" class="form" @submit.prevent="save">
        <ChoiceGroup
          :model-value="form.protocol"
          :label="t('system.backup.protocol')"
          :options="protocols"
          @update:model-value="choose"
        />
        <TextField
          id="backup-share"
          v-model="form.share"
          :label="t('system.backup.share')"
          :placeholder="smb ? '//nas.local/backup' : 'nas.local:/volume1/backup'"
          :hint="t(`system.backup.shareHints.${form.protocol}`)"
        />
        <div v-if="smb" class="login">
          <TextField
            id="backup-user"
            v-model="form.user"
            :label="t('system.backup.user')"
            :hint="t('system.backup.userHint')"
          />
          <TextField
            id="backup-password"
            v-model="form.password"
            type="password"
            autocomplete="new-password"
            :label="t('system.backup.password')"
            :hint="passwordKept ? t('system.backup.passwordKept') : ''"
          />
        </div>
        <TextField
          id="backup-name"
          v-model="form.name"
          :label="t('system.backup.name')"
          :placeholder="state.file_name"
          :hint="t('system.backup.nameHint')"
        />
        <TextField
          id="backup-options"
          v-model="form.options"
          :label="t('system.backup.options')"
          :hint="t('system.backup.optionsHint')"
        />
        <div class="auto">
          <div class="option">
            <ToggleSwitch id="backup-auto" v-model="form.auto" data-test="backup-auto" />
            <label for="backup-auto">
              {{ t('system.backup.auto') }}
              <span class="hint">{{ t('system.backup.autoHint') }}</span>
            </label>
          </div>
          <div v-if="form.auto" class="rhythm">
            <div class="field">
              <label class="label" for="backup-days">{{ t('system.backup.days') }}</label>
              <NumberInput
                id="backup-days"
                v-model="form.days"
                :label="t('system.backup.days')"
                :min="1"
                :max="365"
              />
            </div>
            <div class="field">
              <label class="label" for="backup-at">{{ t('system.backup.at') }}</label>
              <input id="backup-at" v-model="form.at" class="input time" type="time" required />
            </div>
            <div class="field">
              <label class="label" for="backup-keep">{{ t('system.backup.keep') }}</label>
              <NumberInput
                id="backup-keep"
                v-model="form.keep"
                :label="t('system.backup.keep')"
                :min="1"
                :max="100"
              />
            </div>
          </div>
          <p v-if="form.auto" class="hint">{{ t('system.backup.keepHint') }}</p>
          <p v-if="next && !changed" class="hint" data-test="backup-next">{{ next }}</p>
        </div>
        <div class="buttons">
          <button
            type="submit"
            class="btn"
            :disabled="!changed || saving.busy.value || checking"
            data-test="backup-save"
          >
            <Save aria-hidden="true" />
            {{ t('form.save') }}
          </button>
          <button
            type="button"
            class="btn primary"
            :disabled="
              !state.settings.share || state.running || changed || running.busy.value || checking
            "
            data-test="backup-start"
            @click="start"
          >
            <HardDriveUpload aria-hidden="true" />
            {{ state.running ? t('system.backup.running') : t('system.backup.now') }}
          </button>
        </div>
        <p v-if="changed" class="hint">{{ t('system.backup.saveFirst') }}</p>
        <OutcomeLine :outcome="saving.outcome.value" />
        <p v-if="checking" class="hint" role="status">{{ t('system.backup.checking') }}</p>
        <OutcomeLine :outcome="checked" />
        <OutcomeLine :outcome="running.outcome.value" />
        <OutcomeLine v-if="!state.running" :outcome="last" />
      </form>
    </div>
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

.form {
  display: grid;
  gap: 14px;
}

.login {
  display: grid;
  grid-template-columns: 1fr 1fr;
  align-items: start;
  gap: 14px;
}

.field {
  display: grid;
  align-content: start;
  gap: 4px;
}

.auto {
  display: grid;
  gap: 10px;
}

.option {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.option .hint {
  display: block;
}

.rhythm {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
}

.time {
  width: 8em;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (width < 560px) {
  .login {
    grid-template-columns: 1fr;
  }
}
</style>
