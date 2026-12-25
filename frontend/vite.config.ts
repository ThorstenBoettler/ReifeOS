// SPDX-License-Identifier: GPL-3.0-only
import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, searchForWorkspaceRoot, type Plugin } from 'vite'

/** The Pi whose API the development server passes requests on to (`npm run dev`). */
const api = process.env.REIFEOS_API ?? 'http://reifeos-test.local:8080'

/** The icon iPhone and iPad put on the Home Screen, as a file in `public/`. */
export const TOUCH_ICON = '/icons/apple-touch-icon.png'

/**
 * The touch icon inside `index.html` as a `data:` URI. Since iOS 27 the sheet "Zum
 * Home-Bildschirm" loads the icon on its own and gets none from an address, whatever the
 * server answers; an icon written into the page arrives. The file stays for everything else.
 */
export function inlineTouchIcon(): Plugin {
  return {
    name: 'reifeos-inline-touch-icon',
    transformIndexHtml(html) {
      const link = `rel="apple-touch-icon" sizes="180x180" href="${TOUCH_ICON}"`
      if (!html.includes(link)) throw new Error(`index.html: kein <link ${link}>`)
      const png = readFileSync(new URL(`./public${TOUCH_ICON}`, import.meta.url))
      const data = `data:image/png;base64,${png.toString('base64')}`
      return html.replace(link, link.replace(TOUCH_ICON, data))
    },
  }
}

export default defineConfig({
  plugins: [vue(), inlineTouchIcon()],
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
    fs: {
      // "Was ist neu" imports both changelogs from the main folder, outside this one
      allow: [
        searchForWorkspaceRoot(process.cwd()),
        // also as imported (?raw): Vitest's module cache skips the import analysis that would
        // otherwise let it through, and then fails with "Denied ID" once the file changes
        ...['../CHANGELOG.md', '../CHANGELOG.en.md'].flatMap((file) => {
          const path = fileURLToPath(new URL(file, import.meta.url))
          return [path, `${path}?raw`]
        }),
      ],
    },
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
