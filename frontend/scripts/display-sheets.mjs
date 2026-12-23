// SPDX-License-Identifier: GPL-3.0-only
/**
 * Draws the letters, icons and buttons of the cabinet display (reifeos.display_pages) and
 * packs them into pictures of 320 x 240 points, the "sheets" that go into the display's
 * firmware (reifeos.display_firmware). The display copies pieces of them to where they
 * belong; it cannot draw smooth letters in any size by itself.
 *
 *   npm run display        (needs a Chromium: npx playwright install chromium, or PW_CHROMIUM)
 *
 * Writes two files into backend/src/reifeos/display_data, both belong into git:
 * sheets.z (RGB565, little-endian, row by row, one sheet after the other, zlib) and
 * sprites.json (where everything is). Changing them means new firmware for the display:
 * raise VERSION, so that ReifeOS does not use a display that has the old pictures. Only the
 * start picture (SPLASH) can change without that: the pages never use it.
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { deflateSync } from 'node:zlib'

import {
    DropletOff,
    Droplets,
    Fan,
    Flame,
    Gauge,
    LayoutGrid,
    Lightbulb,
    Minus,
    Pause,
    Play,
    Plus,
    SlidersHorizontal,
    Snowflake,
    Sun,
    Thermometer,
    TriangleAlert,
    Wifi,
    WifiOff,
    Wind,
} from '@lucide/vue'
import { chromium } from '@playwright/test'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

const VERSION = 1
const WIDTH = 320
const HEIGHT = 240
const MAX_SHEETS = 6

const here = dirname(fileURLToPath(import.meta.url))
const target = join(here, '../../backend/src/reifeos/display_data')
const font = readFileSync(
    join(
        here,
        '../node_modules/@fontsource-variable/archivo/files/archivo-latin-standard-normal.woff2',
    ),
).toString('base64')

/** The dark colors of the web interface (src/styles/base.css). */
const C = {
    bg: '#141c1d',
    surface: '#1d2829',
    button: '#2b383a',
    pressed: '#3e4d4e',
    ink: '#e5ece7',
    ink2: '#a3b2ad',
    ink3: '#74847f',
    faint: '#55646a',
    line: '#2f3c3d',
    lineStrong: '#3e4d4e',
    accent: '#d9707f',
    accentInk: '#2a0e13',
    temp: '#d4892a',
    hum: '#3e9bdb',
    lit: '#fff3c4',
    litInk: '#2b2408',
    chipInk: '#172021',
    alarm: '#a32630',
    white: '#ffffff',
}

const ASCII = Array.from({ length: 94 }, (_, i) => String.fromCharCode(33 + i)).join('')
const TEXT = `${ASCII}ÄÖÜäöüßÀÁÂÅÆÇÈÉÊËÍÎÑÓÔØÚàáâåæçèéêëíîïñòóôøùúû°²³µ·×±–„“…`

/** Letter sets: every letter is a piece of its own, on the color it is used on. */
const FONTS = {
    big: {
        css: '500 102px/88px A',
        stretch: 62,
        spacing: -1,
        height: 88,
        on: C.bg,
        ink: C.ink,
        chars: '0123456789,-',
    },
    step: {
        css: '600 36px/40px A',
        stretch: 70,
        height: 40,
        on: C.bg,
        ink: C.ink,
        chars: '0123456789-',
    },
    value: {
        css: '600 28px/32px A',
        stretch: 75,
        height: 32,
        on: C.bg,
        ink: C.ink,
        chars: '0123456789,.-',
    },
    text: { css: '500 15px/20px A', stretch: 100, height: 20, on: C.bg, ink: C.ink2, chars: TEXT },
    strong: { css: '600 15px/20px A', stretch: 96, height: 20, on: C.bg, ink: C.ink, chars: TEXT },
    title: {
        css: '700 22px/26px A',
        stretch: 86,
        height: 26,
        on: C.alarm,
        ink: C.white,
        chars: TEXT,
    },
    alarm: {
        css: '500 16px/22px A',
        stretch: 96,
        height: 22,
        on: C.alarm,
        ink: C.white,
        chars: TEXT,
    },
}

const icon = (component, size, stroke = 2) =>
    renderToString(h(component, { size, strokeWidth: stroke, style: 'display:block' }))
const center = 'display:flex;align-items:center;justify-content:center;'

/** Pieces that are drawn as a whole: name -> [width, height, html]. */
async function images() {
    const out = {}
    const nav = {
        start: ['Start', Gauge],
        values: ['Werte', Thermometer],
        control: ['Regelung', SlidersHorizontal],
        more: ['Mehr', LayoutGrid],
        light: ['Licht', Lightbulb],
    }
    for (const [key, [label, component]] of Object.entries(nav)) {
        const states = key === 'light' ? [C.ink2, C.litInk] : [C.ink2, C.accent]
        for (const [i, color] of states.entries()) {
            const background = key === 'light' && i ? C.lit : C.surface
            const left = key === 'light' ? `border-left:1px solid ${C.line};` : ''
            out[`nav_${key}_${i}`] = [
                64,
                44,
                `<div style="width:64px;height:44px;box-sizing:border-box;${center}flex-direction:column;gap:3px;border-top:1px solid ${C.line};${left}background:${background};color:${color};font:500 12px/1 A;font-stretch:88%">${await icon(component, 20)}${label}</div>`,
            ]
        }
    }
    const relays = {
        cooling: Snowflake,
        heating: Flame,
        humidifier: Droplets,
        dehumidifier: DropletOff,
        circulation_fan: Fan,
        exhaust_fan: Wind,
        light: Lightbulb,
        uv: Sun,
    }
    for (const [key, component] of Object.entries(relays)) {
        out[`relay_${key}_0`] = [
            34,
            30,
            `<div style="width:34px;height:30px;${center}color:${C.faint}">${await icon(component, 20)}</div>`,
        ]
        out[`relay_${key}_1`] = [
            34,
            30,
            `<div style="width:34px;height:30px;${center}border-radius:8px;background:${C.ink};color:${C.chipInk}">${await icon(component, 20)}</div>`,
        ]
    }
    for (const [key, component] of Object.entries({ minus: Minus, plus: Plus })) {
        for (const [i, background] of [C.button, C.pressed].entries()) {
            out[`${key}_${i}`] = [
                52,
                48,
                `<div style="width:52px;height:48px;${center}border-radius:10px;background:${background};color:${C.ink}">${await icon(component, 22, 2.5)}</div>`,
            ]
        }
    }
    const button = async (label, component, background, color) =>
        `<div style="width:148px;height:38px;${center}gap:7px;border-radius:10px;background:${background};color:${color};font:600 15px/1 A">${component ? await icon(component, 18) : ''}${label}</div>`
    out.stop = [148, 38, await button('Anhalten', Pause, C.button, C.ink)]
    out.stop_sure = [148, 38, await button('Wirklich anhalten?', null, C.accent, C.accentInk)]
    out.go = [148, 38, await button('Starten', Play, C.button, C.ink)]
    out.save_0 = [148, 38, await button('Speichern', null, C.surface, C.faint)]
    out.save_1 = [148, 38, await button('Speichern', null, C.accent, C.accentInk)]
    out.dismiss = [
        292,
        44,
        `<div style="width:292px;height:44px;${center}border-radius:10px;background:${C.white};color:#7c1720;font:600 17px/1 A">Verstanden</div>`,
    ]
    out.field = [
        304,
        32,
        `<div style="width:304px;height:32px;box-sizing:border-box;border:1px solid ${C.lineStrong};border-radius:10px"></div>`,
    ]
    out.half = [
        148,
        44,
        `<div style="width:148px;height:44px;box-sizing:border-box;border:1px solid ${C.lineStrong};border-radius:10px"></div>`,
    ]
    out.warning = [46, 46, `<div style="color:${C.white}">${await icon(TriangleAlert, 46)}</div>`]
    out.wifi_1 = [18, 18, `<div style="color:${C.ink3}">${await icon(Wifi, 18)}</div>`]
    out.wifi_0 = [18, 18, `<div style="color:${C.accent}">${await icon(WifiOff, 18)}</div>`]
    out.unit_c = [22, 20, `<div style="font:500 17px/20px A;color:${C.ink2}">°C</div>`]
    out.unit_percent = [18, 20, `<div style="font:500 17px/20px A;color:${C.ink2}">%</div>`]
    return out
}

/** Pieces with a page behind them that is not the usual background. */
const ON = { warning: C.alarm, dismiss: C.alarm }

/**
 * Shows while the display starts and until the service answers: the hook of the browser
 * icon (public/favicon.svg, like src/components/AppLogo.vue). Below y = 200 the display adds
 * dots, one after the other. It has to stay black there, and in the corner on the top right
 * (START_FIELDS in reifeos.display_firmware).
 */
const SPLASH = [
    `<div style="width:320px;height:240px;background:#000;text-align:center;line-height:1">`,
    `<svg width="65" height="95" viewBox="0 0 13 19" fill="none" style="display:block;margin:22px auto 0"><path d="M6.5 1.5v6a5 5 0 1 1-5 5" stroke="${C.accent}" stroke-width="3" stroke-linecap="round"/></svg>`,
    `<div style="margin-top:14px;font:700 32px/1 A;font-stretch:118%;letter-spacing:-0.01em;color:${C.ink}">ReifeOS</div>`,
    `<div style="margin-top:6px;font:500 18px/1 A;color:${C.ink2}">startet</div>`,
    '</div>',
].join('')

const browser = await chromium.launch({
    executablePath: process.env.PW_CHROMIUM || undefined,
    args: ['--disable-lcd-text', '--font-render-hinting=none'],
})
const page = await browser.newPage({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 })
await page.setContent(
    `<style>@font-face{font-family:A;src:url(data:font/woff2;base64,${font});font-weight:100 900;font-stretch:62% 125%}
    body{margin:0;-webkit-font-smoothing:antialiased} #s{position:relative;width:${WIDTH}px;height:${HEIGHT}px;overflow:hidden} #s>*{position:absolute;overflow:hidden;white-space:pre}</style><div id="s"></div>`,
)
await page.evaluate(() =>
    Promise.all(['500 15px A', '600 15px A', '700 15px A'].map((f) => document.fonts.load(f))),
)

// how wide every letter is
const letters = []
for (const [name, f] of Object.entries(FONTS)) {
    const advances = await page.evaluate(({ css, stretch, spacing, chars }) => {
        const span = document.createElement('span')
        span.style.cssText = `position:absolute;white-space:pre;font:${css};font-stretch:${stretch}%`
        document.body.append(span)
        const measure = (text) => {
            span.textContent = text
            return span.getBoundingClientRect().width
        }
        const out = {}
        for (const char of [...chars, ' '])
            out[char] = measure(char.repeat(20)) / 20 + (spacing ?? 0)
        span.remove()
        return out
    }, f)
    f.advances = advances
    for (const char of f.chars) {
        const width = Math.ceil(advances[char] - (f.spacing ?? 0))
        letters.push({
            font: name,
            char,
            w: width,
            h: f.height,
            html: `<div style="width:${width}px;height:${f.height}px;background:${f.on};color:${f.ink};font:${f.css};font-stretch:${f.stretch}%">${char.replace('&', '&amp;').replace('<', '&lt;')}</div>`,
        })
    }
}
const pieces = Object.entries(await images()).map(([name, [w, h, html]]) => ({
    name,
    w,
    h,
    html: `<div style="width:${w}px;height:${h}px;background:${ON[name] ?? C.bg}">${html}</div>`,
}))

// rows of about the same height, the highest first; a row goes where it still fits
const all = [...letters, ...pieces].sort((a, b) => b.h - a.h || b.w - a.w)
const rows = []
const sheets = []
for (const item of all) {
    let row = rows.find((r) => r.h >= item.h && r.h - item.h <= 4 && r.x + item.w <= WIDTH)
    if (!row) {
        let sheet = sheets.find((s) => s.y + item.h <= HEIGHT)
        if (!sheet) sheets.push((sheet = { y: 0, n: sheets.length, items: [] }))
        row = { sheet, x: 0, y: sheet.y, h: item.h }
        sheet.y += item.h
        rows.push(row)
    }
    Object.assign(item, { sheet: row.sheet.n, x: row.x, y: row.y })
    row.x += item.w
    row.sheet.items.push(item)
}
if (sheets.length > MAX_SHEETS)
    throw new Error(`${sheets.length} sheets, the firmware has room for ${MAX_SHEETS}`)

async function pixels(html) {
    await page.evaluate((content) => (document.getElementById('s').innerHTML = content), html)
    const png = await page.locator('#s').screenshot({ type: 'png' })
    const rgba = await page.evaluate(async (data) => {
        const image = new Image()
        image.src = `data:image/png;base64,${data}`
        await image.decode()
        const canvas = Object.assign(document.createElement('canvas'), {
            width: image.width,
            height: image.height,
        })
        const context = canvas.getContext('2d')
        context.drawImage(image, 0, 0)
        return [...context.getImageData(0, 0, image.width, image.height).data]
    }, png.toString('base64'))
    const out = Buffer.alloc(WIDTH * HEIGHT * 2)
    for (let i = 0; i < WIDTH * HEIGHT; i++)
        out.writeUInt16LE(rgb565(rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2]), i * 2)
    return out
}
const rgb565 = (r, g, b) => ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
const color = (hex) => rgb565(...[1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)))

const data = [await pixels(SPLASH)]
for (const sheet of sheets) {
    const placed = sheet.items.map((i) =>
        i.html.replace('style="', `style="left:${i.x}px;top:${i.y}px;`),
    )
    data.push(
        await pixels(
            `<div style="left:0;top:0;width:${WIDTH}px;height:${HEIGHT}px;background:${C.bg}"></div>${placed.join('')}`,
        ),
    )
}
await browser.close()

const fonts = {}
for (const [name, f] of Object.entries(FONTS)) {
    const glyphs = {}
    for (const l of letters.filter((i) => i.font === name))
        glyphs[l.char] = [l.sheet, l.x, l.y, l.w, round(l.char, f)]
    fonts[name] = { height: f.height, background: color(f.on), space: round(' ', f), glyphs }
}
function round(char, f) {
    return Math.round(f.advances[char] * 100) / 100
}
const sprites = Object.fromEntries(
    pieces
        .sort((a, b) => (a.name < b.name ? -1 : 1))
        .map((p) => [p.name, [p.sheet, p.x, p.y, p.w, p.h]]),
)
const colors = Object.fromEntries(Object.entries(C).map(([key, hex]) => [key, color(hex)]))

mkdirSync(target, { recursive: true })
writeFileSync(join(target, 'sheets.z'), deflateSync(Buffer.concat(data), { level: 9 }))
writeFileSync(
    join(target, 'sprites.json'),
    `${JSON.stringify({ version: VERSION, sheets: sheets.length, colors, fonts, sprites })}\n`,
)
console.log(
    `${sheets.length} sheets, ${letters.length} letters, ${pieces.length} pictures, rows end at ${sheets.map((s) => s.y)}`,
)
