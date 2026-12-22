// SPDX-License-Identifier: GPL-3.0-only
/**
 * Puts a gzipped copy next to every larger text file of the build, which the service
 * sends to browsers that take gzip (reifeos.api.web): the Pi does not compress anything.
 *
 *   node scripts/compress.mjs <folder>
 */
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'

const TEXT = /\.(html|js|mjs|css|json|svg|txt|webmanifest)$/
const MIN_BYTES = 1024

function* files(folder) {
    for (const name of readdirSync(folder)) {
        const path = join(folder, name)
        if (statSync(path).isDirectory()) yield* files(path)
        else yield path
    }
}

const folder = process.argv[2]
if (!folder) throw new Error('usage: node scripts/compress.mjs <folder>')
let count = 0
for (const path of files(folder)) {
    if (!TEXT.test(path)) continue
    const data = readFileSync(path)
    if (data.length < MIN_BYTES) continue
    const packed = gzipSync(data, { level: 9 })
    if (packed.length < data.length) {
        writeFileSync(`${path}.gz`, packed)
        count += 1
    }
}
console.log(`gzip: ${count} files in ${folder}`)
