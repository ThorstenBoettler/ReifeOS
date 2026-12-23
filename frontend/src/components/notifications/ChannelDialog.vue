<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Setting up or changing one channel: its access data in a dialog (see channels.ts). -->
<script setup lang="ts">
import { Save } from '@lucide/vue'
import { computed, ref, watch, type WritableComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import FormDialog from '@/components/form/FormDialog.vue'
import NumberInput from '@/components/form/NumberInput.vue'
import TextField from '@/components/form/TextField.vue'
import ToggleSwitch from '@/components/form/ToggleSwitch.vue'
import { useErrorText } from '@/composables/useErrorText'

import {
  bodyFrom,
  CHANNEL_FIELDS,
  formFrom,
  missing,
  storedSecrets,
  type ChannelField,
  type Form,
  type FormChannel,
} from './channels'

const props = defineProps<{ channel: FormChannel; stored: Record<string, unknown> | null }>()
const emit = defineEmits<{ saved: [] }>()
const open = defineModel<boolean>('open', { required: true })
const i18n = useI18n()
const { t } = i18n
const describeError = useErrorText()

const form = ref<Form>({})
const kept = ref<string[]>([])
const busy = ref(false)
const problem = ref<string | null>(null)

watch(
  open,
  (now) => {
    if (!now) return
    form.value = formFrom(props.channel, props.stored)
    kept.value = storedSecrets(props.channel, props.stored)
    problem.value = null
  },
  { immediate: true },
)

const name = computed(() => t(`notifications.names.${props.channel}`))
const fields = computed(() => CHANNEL_FIELDS[props.channel])
const empty = computed(() => missing(props.channel, form.value, kept.value))

const id = (field: ChannelField) => `channel-${props.channel}-${field.key}`
const label = (field: ChannelField) => t(`notifications.fields.${props.channel}.${field.key}`)
function hint(field: ChannelField): string {
  if (field.kind === 'secret' && kept.value.includes(field.key))
    return t('notifications.secretKept')
  return field.hint ? t(`notifications.hints.${props.channel}.${field.key}`) : ''
}
function option(field: ChannelField, value: string): string {
  return t(`notifications.options.${props.channel}.${field.key}.${value}`)
}

/** Two-way bindings for the boxes, by the kind of value they hold. */
function bind<T>(key: string, read: (value: Form[string]) => T): WritableComputedRef<T> {
  return computed({
    get: () => read(form.value[key] ?? null),
    set: (next: T) => (form.value[key] = next as Form[string]),
  })
}
const models = computed(() =>
  Object.fromEntries(
    fields.value.map((f) => [
      f.key,
      {
        text: bind(f.key, (value) => String(value ?? '')),
        number: bind(f.key, (value) => (typeof value === 'number' ? value : null)),
        flag: bind(f.key, (value) => value === true),
      },
    ]),
  ),
)

async function save(): Promise<void> {
  if (empty.value.length) {
    problem.value = t('notifications.missing', {
      fields: empty.value
        .map((key) => t(`notifications.fields.${props.channel}.${key}`))
        .join(', '),
    })
    return
  }
  busy.value = true
  problem.value = null
  try {
    const body = bodyFrom(props.channel, form.value, kept.value)
    // the body matches the channel's model; the client can't know which one by the path
    unwrap(
      await api.PUT(`/api/notifications/${props.channel}` as '/api/notifications/email', {
        body: body as never,
      }),
    )
    open.value = false
    emit('saved')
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
    :title="t(stored ? 'notifications.changeTitle' : 'notifications.setUpTitle', { name })"
    :text="t(`notifications.about.${channel}`)"
    :confirm="t('form.save')"
    :icon="Save"
    :busy="busy"
    :problem="problem"
    :test-id="`channel-dialog-${channel}`"
    @confirm="save"
  >
    <template v-for="field in fields" :key="field.key">
      <div v-if="field.kind === 'number'" class="row">
        <label class="label" :for="id(field)">{{ label(field) }}</label>
        <NumberInput
          :id="id(field)"
          v-model="models[field.key]!.number.value"
          :label="label(field)"
          :min="field.min"
          :max="field.max"
          :unit="field.unit"
          :steppers="false"
        />
      </div>
      <div v-else-if="field.kind === 'switch'" class="switch-row">
        <label class="label" :for="id(field)">{{ label(field) }}</label>
        <ToggleSwitch :id="id(field)" v-model="models[field.key]!.flag.value" />
        <p v-if="hint(field)" class="hint wide">{{ hint(field) }}</p>
      </div>
      <div v-else-if="field.kind === 'select'" class="row">
        <label class="label" :for="id(field)">{{ label(field) }}</label>
        <select :id="id(field)" v-model="models[field.key]!.text.value" class="input">
          <option v-for="value in field.options" :key="value" :value="value">
            {{ option(field, value) }}
          </option>
        </select>
        <p v-if="hint(field)" class="hint">{{ hint(field) }}</p>
      </div>
      <TextField
        v-else
        :id="id(field)"
        v-model="models[field.key]!.text.value"
        :label="label(field) + (field.required ? ' *' : '')"
        :type="field.kind === 'secret' ? 'password' : field.kind === 'text' ? field.type : 'text'"
        :autocomplete="
          field.kind === 'secret'
            ? 'new-password'
            : field.kind === 'text'
              ? (field.autocomplete ?? 'off')
              : 'off'
        "
        :rows="field.kind === 'list' ? 3 : 0"
        :placeholder="field.placeholder ?? ''"
        :hint="hint(field)"
        :required="field.required"
      />
    </template>
    <p class="hint">{{ t('notifications.required') }}</p>
  </FormDialog>
</template>

<style scoped>
.row {
  display: grid;
  gap: 4px;
}

.switch-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 12px;
}

.switch-row .wide {
  flex-basis: 100%;
}

.hint {
  margin: 0;
}
</style>
