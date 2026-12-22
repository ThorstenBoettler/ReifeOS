<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The hook of the browser and app icon (public/favicon.svg, scripts/icons.mjs), in the
  accent colour: the same path, cut to its own size including the stroke.
-->
<template>
  <svg class="logo" viewBox="0 0 13 19" fill="none" aria-hidden="true">
    <path
      d="M6.5 1.5v6a5 5 0 1 1-5 5"
      stroke="currentColor"
      stroke-width="3"
      stroke-linecap="round"
    />
  </svg>
</template>

<style scoped>
.logo {
  flex: none;
  width: 22px;
  height: 32px;
  color: var(--accent);
}
</style>
