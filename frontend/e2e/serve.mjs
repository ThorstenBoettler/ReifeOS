// SPDX-License-Identifier: GPL-3.0-only
/**
 * Starts the real service with the simulator and a new data folder for the browser tests:
 * the built interface (npm run build), the API and the login, as on the Pi, with 30 days
 * of made-up history (e2e/seed-history.py).
 */
import { spawn, spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const port = process.env.E2E_PORT ?? '8099'
const data = mkdtempSync(join(tmpdir(), 'reifeos-e2e-'))
const config = join(data, 'reifeos.toml')
writeFileSync(
    config,
    [
        `data_dir = "${data}"`,
        'log_level = "WARNING"',
        '[hardware]',
        'backend = "simulator"',
        // what the overview draws: a meat probe, two scales, the outside sensor
        'meat_probes = 1',
        'scales = 2',
        'external_sensor = true',
        // the simulator's picture for the page "Webcam" (step 4.7)
        'camera = true',
        '[api]',
        'host = "127.0.0.1"',
        `port = ${port}`,
        // no look on GitHub by itself (step 5.2); admin.spec.ts answers in its place
        '[update]',
        'check = false',
        '',
    ].join('\n'),
)

// 30 days of history for the charts (step 4.4)
const seeded = spawnSync(
    'uv',
    [
        'run',
        '--project',
        '../backend',
        'python',
        'e2e/seed-history.py',
        join(data, 'reifeos.sqlite3'),
    ],
    { stdio: 'inherit' },
)
if (seeded.status !== 0) process.exit(seeded.status ?? 1)

const service = spawn(
    'uv',
    ['run', '--project', '../backend', 'reifeos', '--config', config, 'run'],
    {
        stdio: 'inherit',
    },
)
const stop = () => service.kill('SIGTERM')
process.on('SIGTERM', stop)
process.on('SIGINT', stop)
service.on('exit', (code) => {
    rmSync(data, { recursive: true, force: true })
    process.exit(code ?? 0)
})
