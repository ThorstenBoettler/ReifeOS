// SPDX-License-Identifier: GPL-3.0-only
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

/** The Pi whose API the development server passes requests on to (`npm run dev`). */
const api = process.env.REIFEOS_API ?? 'http://reifeos-test.local:8080'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  define: {
    // only the Composition API of vue-i18n, no devtools hooks in the build
    __VUE_I18N_FULL_INSTALL__: false,
    __VUE_I18N_LEGACY_API__: false,
    __INTLIFY_PROD_DEVTOOLS__: false,
    __VUE_PROD_DEVTOOLS__: false,
    __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: false,
  },
  build: {
    // into the Python package, which carries it to the Pi (reifeos.api.web)
    outDir: '../backend/src/reifeos/web',
    emptyOutDir: true,
    target: 'es2022',
  },
  server: {
    proxy: {
      '/api': {
        target: api,
        changeOrigin: true,
        ws: true,
        configure(proxy) {
          // the service only takes the live WebSocket from its own address
          proxy.on('proxyReqWs', (request) => request.setHeader('origin', api))
        },
      },
    },
  },
})
