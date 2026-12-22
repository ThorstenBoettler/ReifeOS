<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- A labelled text box with an optional hint below it; the hint is tied to the box. -->
<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    id: string
    label: string
    type?: 'text' | 'password' | 'email' | 'url' | 'number'
    hint?: string
    placeholder?: string
    autocomplete?: string
    inputmode?: 'text' | 'numeric' | 'decimal' | 'email' | 'url'
    required?: boolean
    disabled?: boolean
    /** A text area with this many rows instead of one line. */
    rows?: number
  }>(),
  {
    type: 'text',
    hint: '',
    placeholder: '',
    autocomplete: 'off',
    inputmode: undefined,
    rows: 0,
  },
)
const model = defineModel<string>({ required: true })
const hintId = computed(() => (props.hint ? `${props.id}-hint` : undefined))
</script>

<template>
  <div class="text-field">
    <label class="label" :for="id">{{ label }}</label>
    <textarea
      v-if="rows"
      :id="id"
      v-model="model"
      class="input"
      :rows="rows"
      :placeholder="placeholder"
      :required="required"
      :disabled="disabled"
      :aria-describedby="hintId"
      spellcheck="false"
    />
    <input
      v-else
      :id="id"
      v-model="model"
      class="input"
      :type="type"
      :placeholder="placeholder"
      :autocomplete="autocomplete"
      :inputmode="inputmode"
      :required="required"
      :disabled="disabled"
      :aria-describedby="hintId"
      spellcheck="false"
      autocapitalize="off"
    />
    <p v-if="hint" :id="hintId" class="hint">{{ hint }}</p>
  </div>
</template>

<style scoped>
.text-field {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.input {
  width: 100%;
}

textarea.input {
  height: auto;
  padding: 8px 12px;
  line-height: 1.45;
  resize: vertical;
  font: inherit;
  font-size: 16px;
}

.hint {
  margin: 0;
}
</style>
