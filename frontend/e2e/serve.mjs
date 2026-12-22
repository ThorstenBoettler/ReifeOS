// SPDX-License-Identifier: GPL-3.0-only
/**
 * Starts the real service with the simulator and an empty data folder for the browser
 * tests: the built interface (npm run build), the API and the login, as on the Pi.
 */
import { spawn } from 'node:child_process'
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
        '[api]',
        'host = "127.0.0.1"',
        `port = ${port}`,
        '',
    ].join('\n'),
)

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
