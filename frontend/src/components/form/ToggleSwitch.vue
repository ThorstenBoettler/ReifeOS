<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- On or off, as a switch (Reka UI); the label is beside it or given for screen readers. -->
<script setup lang="ts">
import { SwitchRoot, SwitchThumb } from 'reka-ui'

defineProps<{ id?: string; label?: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
</script>

<template>
  <SwitchRoot :id="id" v-model="model" class="switch" :aria-label="label" :disabled="disabled">
    <SwitchThumb class="thumb" />
  </SwitchRoot>
</template>

<style scoped>
.switch {
  position: relative;
  flex: none;
  width: 44px;
  height: 26px;
  padding: 0;
  border: 0;
  border-radius: 13px;
  background: var(--line-strong);
  cursor: pointer;
  transition: background 0.15s;
}

.switch[data-state='checked'] {
  background: var(--accent);
}

.switch:disabled {
  opacity: 0.5;
  cursor: default;
}

.thumb {
  display: block;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 2px rgb(0 0 0 / 25%);
  transform: translateX(3px);
  transition: transform 0.15s;
}

.thumb[data-state='checked'] {
  transform: translateX(21px);
}
</style>
