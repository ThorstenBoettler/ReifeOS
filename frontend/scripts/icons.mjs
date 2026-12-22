// SPDX-License-Identifier: GPL-3.0-only
// The app icons for phones (public/icons/), drawn from the mark of public/favicon.svg.
// The PNGs are in the repository; run this again only when the logo changes:
//   node scripts/icons.mjs   (PW_CHROMIUM=/path/to/chromium if Playwright has none)
import { mkdir } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { chromium } from '@playwright/test'

const ACCENT = '#8A2E3B'
const LIGHT = '#F8FAF6'
const MARK = `<path d="M16 5v6a5 5 0 1 1-5 5" fill="none" stroke="${LIGHT}" stroke-width="3" stroke-linecap="round"/>`

/** `rounded`: the favicon's square; otherwise the whole area, which the phone cuts itself. */
function svg({ rounded, scale }) {
    const shape = rounded
        ? `<rect width="32" height="32" rx="7" fill="${ACCENT}"/>`
        : `<rect width="32" height="32" fill="${ACCENT}"/>`
    // the mark spans x 9.5..22.5 and y 3.5..22.5; centre it, smaller for the maskable icon
    const mark = `<g transform="translate(16 16) scale(${scale}) translate(-16 -13)">${MARK}</g>`
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">${shape}${mark}</svg>`
}

const ICONS = [
    { name: 'icon-192.png', size: 192, rounded: true, scale: 1 },
    { name: 'icon-512.png', size: 512, rounded: true, scale: 1 },
    // Android cuts it to a circle or a squircle: everything within the inner 80 %
    { name: 'icon-maskable-512.png', size: 512, rounded: false, scale: 0.72 },
    // iOS rounds the corners itself
    { name: 'apple-touch-icon.png', size: 180, rounded: false, scale: 0.85 },
]

const out = join(dirname(fileURLToPath(import.meta.url)), '..', 'public', 'icons')
await mkdir(out, { recursive: true })
const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || undefined })
try {
    for (const icon of ICONS) {
        const page = await browser.newPage({ viewport: { width: icon.size, height: icon.size } })
        await page.setContent(
            `<style>html,body{margin:0;background:transparent}svg{display:block;width:100vw;height:100vh}</style>${svg(icon)}`,
        )
        await page.screenshot({ path: join(out, icon.name), omitBackground: true })
        await page.close()
        console.log(`icons/${icon.name}`)
    }
} finally {
    await browser.close()
}
