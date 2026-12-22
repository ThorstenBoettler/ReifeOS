<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- A page that is still empty; the step of the plan named on it brings its content. -->
<script setup lang="ts">
import { useRoute } from 'vue-router'

import PlaceholderPanel from '@/components/PlaceholderPanel.vue'

const route = useRoute()
</script>

<template>
  <PlaceholderPanel :page="String(route.name)" />
</template>
