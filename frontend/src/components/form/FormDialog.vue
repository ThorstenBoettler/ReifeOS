<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  A dialog with a form: its fields in the slot, "Abbrechen" and the confirming button at
  the bottom, the service's reason above them when it went wrong. The dialog stays open
  until the caller closes it, so a refusal can be read and fixed.
-->
<script setup lang="ts">
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
  DialogTrigger,
} from 'reka-ui'
import type { Component } from 'vue'
import { useI18n } from 'vue-i18n'

withDefaults(
  defineProps<{
    title: string
    text?: string
    /** Without it there is nothing to confirm, only the button to close. */
    confirm?: string
    /** The other button, instead of "Abbrechen". */
    cancel?: string
    icon?: Component | null
    busy?: boolean
    problem?: string | null
    /** The confirming button is off, e.g. while a field is empty. */
    blocked?: boolean
    wide?: boolean
    testId?: string
  }>(),
  { text: '', confirm: '', cancel: '', icon: null, problem: null, testId: 'form-dialog' },
)
const emit = defineEmits<{ confirm: [] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogTrigger v-if="$slots.trigger" as-child><slot name="trigger" /></DialogTrigger>
    <DialogPortal>
      <DialogOverlay class="dialog-overlay" />
      <DialogContent
        class="dialog panel form-dialog"
        :class="{ wide }"
        :data-test="testId"
        :aria-describedby="text ? undefined : ''"
      >
        <DialogTitle class="title">{{ title }}</DialogTitle>
        <DialogDescription v-if="text" class="text">{{ text }}</DialogDescription>
        <form class="form" novalidate @submit.prevent="emit('confirm')">
          <div class="fields"><slot /></div>
          <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
          <div class="buttons">
            <DialogClose type="button" class="btn">{{ cancel || t('form.cancel') }}</DialogClose>
            <button
              v-if="confirm"
              type="submit"
              class="btn primary"
              :disabled="busy || blocked"
              :data-test="`${testId}-confirm`"
            >
              <component :is="icon" v-if="icon" aria-hidden="true" />
              {{ busy ? t('form.saving') : confirm }}
            </button>
          </div>
        </form>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
.form-dialog {
  max-height: calc(100dvh - 32px);
  overflow-y: auto;
}

.form-dialog.wide {
  width: min(94vw, 560px);
}

.fields {
  display: grid;
  gap: 14px;
  margin-top: 16px;
}

.fields:empty {
  display: none;
}
</style>
