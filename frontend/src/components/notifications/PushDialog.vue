<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  Browser push: switch it on for this device, and the devices that have it. Nothing to type
  in but a name; a browser that cannot do it says why (push.ts).
-->
<script setup lang="ts">
import { BellRing, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import FormDialog from '@/components/form/FormDialog.vue'
import TextField from '@/components/form/TextField.vue'
import { useErrorText } from '@/composables/useErrorText'
import { useFormat } from '@/composables/useFormat'

import {
  deviceName,
  ownId,
  PushRefusedError,
  PushServiceError,
  pushSupport,
  switchOff,
  switchOn,
  type PushDevice,
  type PushSupport,
} from './push'

const props = defineProps<{ devices: PushDevice[] }>()
const emit = defineEmits<{ on: [name: string]; changed: [] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
const { day } = useFormat()
const describeError = useErrorText()

const support = ref<PushSupport>('unsupported')
/** This device's id in the list, `null` if it is not on it; `undefined` until that is known. */
const own = ref<string | null>()
const name = ref('')
const busy = ref(false)
const problem = ref<string | null>(null)

const canSwitchOn = computed(() => support.value === 'ready' && own.value === null)

async function look(): Promise<void> {
  support.value = pushSupport()
  own.value = await ownId(props.devices)
}

watch(
  open,
  (now) => {
    if (!now) return
    own.value = undefined
    name.value = deviceName()
    problem.value = null
    void look()
  },
  { immediate: true },
)
watch(() => props.devices, look)

function describe(error: unknown): string {
  if (error instanceof PushRefusedError) return t('notifications.push.refused')
  if (error instanceof PushServiceError)
    return t('notifications.push.serviceFailed', { message: error.message })
  return describeError(error)
}

async function run(action: () => Promise<void>): Promise<void> {
  busy.value = true
  problem.value = null
  try {
    await action()
  } catch (error) {
    problem.value = describe(error)
    support.value = pushSupport() // refused for good now?
  } finally {
    busy.value = false
  }
}

const enable = () =>
  run(async () => {
    const device = await switchOn(name.value.trim() || deviceName())
    open.value = false
    emit('on', device.name)
  })

const disable = (device: PushDevice) =>
  run(async () => {
    await switchOff(device)
    emit('changed')
  })
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('notifications.names.webpush')"
    :text="t('notifications.about.webpush')"
    :confirm="canSwitchOn ? t('notifications.push.switchOn') : ''"
    :cancel="canSwitchOn ? '' : t('notifications.push.close')"
    :icon="BellRing"
    :busy="busy"
    :problem="problem"
    test-id="push-dialog"
    @confirm="enable"
  >
    <TextField
      v-if="canSwitchOn"
      id="push-name"
      v-model="name"
      :label="t('notifications.push.name')"
      :hint="t('notifications.push.nameHint')"
    />
    <p v-else-if="own === null" class="reason" data-test="push-reason">
      {{ t(`notifications.push.${support}`) }}
    </p>

    <section v-if="devices.length" aria-labelledby="push-devices">
      <h3 id="push-devices" class="label">{{ t('notifications.push.devices') }}</h3>
      <ul class="devices">
        <li v-for="device in devices" :key="device.id" :data-test="`push-device-${device.id}`">
          <div>
            <p class="name">
              {{ device.name }}
              <span v-if="device.id === own" class="own">{{ t('notifications.push.own') }}</span>
            </p>
            <p class="hint">
              {{
                t('notifications.push.since', { service: device.service, day: day(device.added) })
              }}
            </p>
          </div>
          <button type="button" class="btn sm ghost" :disabled="busy" @click="disable(device)">
            <Trash2 aria-hidden="true" />
            <span class="visually-hidden">
              {{ t('notifications.push.switchOff', { name: device.name }) }}
            </span>
          </button>
        </li>
      </ul>
    </section>
  </FormDialog>
</template>

<style scoped>
.reason {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
}

.devices {
  margin: 4px 0 0;
  padding: 0;
  list-style: none;
}

.devices li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--line);
}

.devices p {
  margin: 0;
}

.name {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 10px;
  font-weight: 600;
}

.own {
  color: var(--good);
  font-size: 13px;
  font-weight: 500;
}
</style>
