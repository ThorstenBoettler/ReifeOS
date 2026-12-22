<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  "Wirklich …?" before something that can't be taken back (remove, restart, switch off).
  The confirming button doesn't close the dialog: the caller does once it worked, so a
  refusal shows here.
-->
<script setup lang="ts">
import {
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
} from 'reka-ui'
import type { Component } from 'vue'
import { useI18n } from 'vue-i18n'

withDefaults(
  defineProps<{
    title: string
    text: string
    confirm: string
    icon?: Component | null
    busy?: boolean
    problem?: string | null
    testId?: string
  }>(),
  { icon: null, problem: null, testId: 'confirm' },
)
const emit = defineEmits<{ confirm: [] }>()
const open = defineModel<boolean>('open', { required: true })
const { t } = useI18n()
</script>

<template>
  <AlertDialogRoot v-model:open="open">
    <AlertDialogPortal>
      <AlertDialogOverlay class="dialog-overlay" />
      <AlertDialogContent class="dialog panel" :data-test="testId">
        <AlertDialogTitle class="title">{{ title }}</AlertDialogTitle>
        <AlertDialogDescription class="text">{{ text }}</AlertDialogDescription>
        <slot />
        <p v-if="problem" class="problem" role="alert">{{ problem }}</p>
        <div class="buttons">
          <AlertDialogCancel class="btn">{{ t('form.cancel') }}</AlertDialogCancel>
          <button
            type="button"
            class="btn primary"
            :disabled="busy"
            :data-test="`${testId}-confirm`"
            @click="emit('confirm')"
          >
            <component :is="icon" v-if="icon" aria-hidden="true" />
            {{ confirm }}
          </button>
        </div>
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>
