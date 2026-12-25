// SPDX-License-Identifier: GPL-3.0-only
/**
 * The "Fertig, wenn" of step 4.6: everything of Pi-Ager's pages "Admin" and
 * "Benachrichtigungen" can be reached. The simulator has no system helper; its answers
 * are stand-ins here (page.route).
 */
import { expect, test, type Page } from '@playwright/test'

import { complaints, PASSWORD } from './helpers'

test.beforeEach(async ({ page }) => {
  const answer = await page.request.post('/api/auth/login', { data: { password: PASSWORD } })
  expect(answer.status()).toBe(204)
})

async function values(page: Page) {
  const answer = await page.request.get('/api/settings')
  return ((await answer.json()) as { values: Record<string, Record<string, unknown>> }).values
}

test('set up, test and remove a channel; route an event', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/notifications')
  const row = page.locator('[data-test=channel-email]')
  await expect(row).toContainText('nicht eingerichtet')
  await row.getByRole('button', { name: 'Einrichten E-Mail' }).click()

  const dialog = page.getByRole('dialog', { name: 'E-Mail einrichten' })
  await dialog.getByRole('textbox', { name: 'Server *' }).fill('127.0.0.1')
  await dialog.getByRole('spinbutton', { name: 'Port' }).fill('9')
  await dialog.getByRole('combobox', { name: 'Verschlüsselung' }).selectOption('none')
  await dialog.getByRole('textbox', { name: 'Benutzername' }).fill('schrank@example.org')
  await dialog.getByLabel('Passwort').fill('geheim')
  await dialog.getByRole('textbox', { name: 'Empfänger *' }).fill('koch@example.org')
  await dialog.getByRole('button', { name: 'Speichern' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(row).toContainText('127.0.0.1:9')
  // nothing listens on port 9: the test says so
  await row.getByRole('button', { name: 'Test senden E-Mail' }).click()
  await expect(row.getByRole('alert')).toContainText('nicht erreichbar')

  // the password stays on the Pi
  const stored = await (await page.request.get('/api/notifications')).json()
  expect(stored.channels.email.password).toBe('***')

  // which events go where
  await page.locator('[data-test=route-power_restored-email]').check()
  await page.locator('[data-test=beep-power_restored]').selectOption('long')
  const bar = page.locator('[data-test=unsaved]')
  await expect(bar).toContainText('Strom wieder da: E-Mail, Summer lang')
  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('status')).toContainText('Gespeichert')
  const now = await values(page)
  expect((now.notifications.events as Record<string, string[]>).power_restored).toEqual(['email'])
  expect((now.buzzer.events as Record<string, string>).power_restored).toBe('long')

  await row.getByRole('button', { name: 'Entfernen E-Mail' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Entfernen' }).click()
  await expect(row).toContainText('E-Mail entfernt.')
  await expect(row).toContainText('nicht eingerichtet')
  expect(problems).toEqual([])
})

test('the system language, for the messages and the log', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/notifications')
  await page.getByRole('link', { name: 'Unter „System“ ändern' }).click()
  await expect(page).toHaveURL(/\/settings\/system$/)
  // the page itself stays German
  const language = page.getByRole('radiogroup', { name: 'Systemsprache' })
  await expect(language.getByRole('radio', { name: 'Deutsch' })).toBeChecked()
  await language.getByRole('radio', { name: 'English' }).click()
  await expect(
    page.getByText('Benachrichtigungen und Protokoll sind ab jetzt englisch.'),
  ).toBeVisible()
  expect((await values(page)).system.language).toBe('en')
  await page.reload()
  await expect(language.getByRole('radio', { name: 'English' })).toBeChecked()
  await language.getByRole('radio', { name: 'Deutsch' }).click()
  await expect(
    page.getByText('Benachrichtigungen und Protokoll sind ab jetzt deutsch.'),
  ).toBeVisible()
  expect(problems).toEqual([])
})

test('hardware: correction, probe type and the parts in the cabinet', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/hardware')
  await expect(page.locator('[data-test=parts]')).toContainText('Simulator')
  // e2e/serve.mjs sets up one meat probe
  await expect(page.locator('[data-test=probe-2]')).toHaveCount(0)

  const offset = page.getByRole('spinbutton', { name: 'Klimasensor' })
  await offset.fill('-2,5')
  await offset.press('Tab')
  await page.getByRole('combobox', { name: 'Eingang 1' }).selectOption({ label: 'MAVERICK' })
  const bar = page.locator('[data-test=unsaved]')
  await expect(bar).toContainText('Klimasensor von 0 % auf -2,5 % und Eingang 1: MAVERICK')
  await bar.getByRole('button', { name: 'Speichern' }).click()
  await expect(bar.getByRole('status')).toContainText('Gespeichert')
  const calibrations = await (await page.request.get('/api/calibrations')).json()
  expect(calibrations.humidity_offsets.climate).toBe(-2.5)
  expect(calibrations.meat_probes[0].name).toBe('MAVERICK')

  // back as it was
  await page.request.put('/api/calibrations/humidity/climate', { data: { humidity_offset: 0 } })
  await page.request.put('/api/calibrations/probes/1', { data: { type: 1 } })
  expect(problems).toEqual([])
})

test('hardware: change the parts, ReifeOS restarts (helper as a stand-in)', async ({ page }) => {
  const problems = complaints(page)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  let sent: unknown = null
  let restarted = false
  await page.route('**/api/system/hardware', async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback()
    sent = route.request().postDataJSON()
    await route.fulfill(json({ restarting: true, in_s: 1 }, 202))
    // the "new" service answers with a later start a moment later
    setTimeout(() => (restarted = true), 1500)
  })
  await page.route('**/api/system', async (route) => {
    const answer = await route.fetch()
    const info = (await answer.json()) as { started_at: number }
    await route.fulfill(json({ ...info, started_at: info.started_at + (restarted ? 60 : 0) }))
  })
  await page.route('**/api/system/hardware/change', (route) =>
    route.fulfill(
      json({
        ok: true,
        message: 'ReifeOS läuft mit den neuen Komponenten.',
        keys: ['scales'],
        at: 1,
      }),
    ),
  )

  await page.goto('/settings/hardware')
  await page.getByRole('button', { name: 'Ändern' }).click()
  const dialog = page.getByRole('dialog', { name: 'Verbaute Komponenten ändern' })
  await dialog.getByRole('combobox', { name: 'Fleischfühler' }).selectOption('2')
  await dialog.getByRole('switch', { name: 'Stromsensor am Kompressor' }).click()
  await dialog.getByRole('combobox', { name: 'Art des Außensensors' }).selectOption('mithermometer')
  await dialog
    .getByRole('textbox', { name: 'Name oder Adresse des MiThermometers' })
    .fill('ATC_800BF3')
  await dialog.getByRole('button', { name: 'Speichern und neu starten' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('[data-test=parts-restarting]')).toBeVisible()
  await expect(page.getByText('ReifeOS läuft mit den neuen Komponenten.')).toBeVisible({
    timeout: 10_000,
  })
  expect(sent).toMatchObject({
    meat_probes: 2,
    current_sensor: true,
    external_sensor: true,
    external_sensor_type: 'mithermometer',
    mithermometer: 'ATC_800BF3',
  })
  expect(problems).toEqual([])
})

test('hardware: demo mode on and off (helper as a stand-in)', async ({ page }) => {
  const problems = complaints(page)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const sent: { enabled: boolean }[] = []
  let demo = false
  let starts = 0
  await page.route('**/api/system/demo', async (route) => {
    const body = route.request().postDataJSON() as { enabled: boolean }
    sent.push(body)
    await route.fulfill(json({ restarting: true, in_s: 1 }, 202))
    // the "new" service answers a moment later, as another cabinet
    setTimeout(() => {
      demo = body.enabled
      starts += 1
    }, 1500)
  })
  await page.route('**/api/system', async (route) => {
    const info = (await (await route.fetch()).json()) as { started_at: number }
    const hardware = demo ? 'simulator' : 'raspberry_pi'
    await route.fulfill(json({ ...info, hardware, demo, started_at: info.started_at + starts }))
  })
  await page.route('**/api/system/hardware', async (route) => {
    const parts = (await (await route.fetch()).json()) as { settings: object }
    const settings = { ...parts.settings, backend: 'raspberry_pi', demo }
    await route.fulfill(json({ ...parts, settings }))
  })
  await page.route('**/api/system/hardware/change', (route) => route.fulfill(json(null)))

  await page.goto('/settings/hardware')
  const banner = page.locator('[data-test=demo-banner]')
  await expect(page.locator('[data-test=demo-state]')).toHaveText('aus')
  await expect(banner).toHaveCount(0)
  await page.getByRole('button', { name: 'Demo-Modus einschalten' }).click()
  const question = page.getByRole('alertdialog', { name: 'Demo-Modus einschalten?' })
  await expect(question).toContainText('bleiben aus')
  await question.getByRole('button', { name: 'Demo-Modus einschalten' }).click()

  // on every page then, with the way back
  await expect(banner).toContainText('Dein Schrank wird nicht geregelt.', { timeout: 10_000 })
  await expect(page.getByRole('button', { name: 'Ändern' })).toBeDisabled()
  await page.goto('/')
  await banner.getByRole('link', { name: 'Zum Ausschalten' }).click()
  await page.getByRole('button', { name: 'Demo-Modus ausschalten' }).click()
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: 'Demo-Modus ausschalten' })
    .click()
  await expect(banner).toHaveCount(0, { timeout: 10_000 })
  await expect(page.locator('[data-test=demo-state]')).toHaveText('aus')
  expect(sent).toEqual([{ enabled: true }, { enabled: false }])
  expect(problems).toEqual([])
})

test('hardware: without /etc/reifeos/reifeos.toml the parts stay in the file', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/hardware')
  await page.getByRole('button', { name: 'Ändern' }).click()
  const dialog = page.getByRole('dialog', { name: 'Verbaute Komponenten ändern' })
  await dialog.getByRole('combobox', { name: 'Waagen' }).selectOption('1')
  await dialog.getByRole('button', { name: 'Speichern und neu starten' }).click()
  await expect(dialog.getByRole('alert')).toContainText('/etc/reifeos/reifeos.toml')
  expect(problems).toEqual([])
})

test('scales: values by hand, tare after asking; the simulator cannot be calibrated', async ({
  page,
}) => {
  const problems = complaints(page)
  await page.goto('/scales')
  const card = page.locator('[data-test=scale-1]')
  await expect(card).toContainText('nicht kalibriert')
  // tare needs a calibrated scale
  await expect(card.getByRole('button', { name: 'Tara' })).toBeDisabled()

  // Pi-Ager's values, decimals included
  await card.getByRole('button', { name: 'Werte eintragen' }).click()
  const values = page.getByRole('dialog', { name: 'Werte von Waage 1 eintragen' })
  await values.getByRole('spinbutton', { name: 'Referenzwert' }).fill('0,1')
  await values.getByRole('spinbutton', { name: 'Nullpunkt' }).fill('535,1')
  await values.getByRole('button', { name: 'Speichern' }).click()
  await expect(card.getByRole('status')).toContainText('Werte gespeichert.')
  await expect(card).toContainText('kalibriert')
  const scale = (await (await page.request.get('/api/calibrations')).json()).scales[0]
  expect([scale.reference_unit, scale.offset]).toEqual([0.1, 535.1])

  await card.getByRole('button', { name: 'Tara' }).click()
  await page
    .getByRole('alertdialog', { name: 'Waage 1 tarieren?' })
    .getByRole('button', { name: 'Tara' })
    .click()
  await expect(card.getByRole('status')).toContainText('Tariert')

  await card.getByRole('button', { name: 'Kalibrieren' }).click()
  const wizard = page.getByRole('dialog', { name: 'Waage 1 kalibrieren' })
  await wizard.getByRole('button', { name: 'Leer messen' }).click()
  await wizard.getByRole('spinbutton', { name: 'Bekanntes Gewicht' }).fill('500')
  await wizard.getByRole('button', { name: 'Mit Gewicht messen' }).click()
  await expect(wizard.getByRole('alert')).toContainText('Simulator')
  await wizard.getByRole('button', { name: 'Abbrechen' }).click()
  expect(problems).toEqual([])
})

test('system: find a WLAN and connect, with the helper as a stand-in', async ({ page }) => {
  const problems = complaints(page)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  await page.route('**/api/system/network', (route) =>
    route.fulfill(
      json({
        wifi: {
          device: 'wlan0',
          state: 'connected',
          connection: 'reifeos-wlan',
          ssid: 'Keller-WLAN',
          signal: 64,
          addresses: ['192.168.178.57'],
          country: 'DE',
        },
        hotspot: { configured: false, active: false, ssid: null, address: null },
        ethernet: [],
        saved: [],
        last_change: null,
      }),
    ),
  )
  await page.route('**/api/system/network/scan', (route) =>
    route.fulfill(
      json([{ ssid: 'Werkstatt', signal: 82, channel: 1, security: 'WPA2', in_use: false }]),
    ),
  )
  let sent: unknown = null
  await page.route('**/api/system/network/wifi', (route) => {
    sent = route.request().postDataJSON()
    return route.fulfill(json({ switching: true, address: null }, 202))
  })

  await page.goto('/settings/system')
  await expect(page.locator('[data-test=wifi-ssid]')).toContainText('Keller-WLAN')
  await page.getByRole('button', { name: 'Nach WLANs suchen' }).click()
  await page.locator('[data-test="pick-Werkstatt"]').click()
  const dialog = page.getByRole('dialog', { name: /Werkstatt/ })
  await dialog.getByLabel('Passwort').fill('geheim123')
  await dialog.getByRole('button', { name: 'Verbinden' }).click()
  await expect(page.getByText('Der Pi wechselt in „Werkstatt“')).toBeVisible()
  expect(sent).toEqual({ ssid: 'Werkstatt', password: 'geheim123', country: 'DE', hidden: false })
  // without the helper the rest of the page says so
  await expect(page.locator('main')).toContainText('Systemhelfer')
  expect(problems).toEqual([])
})

test('system: the backup goes onto an SMB share with a user and a password', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/system')
  const panel = page.getByRole('region', { name: 'Backup', exact: true })
  await expect(panel.getByLabel('Benutzer')).toHaveCount(0)
  await panel.getByRole('radio', { name: /SMB/ }).click()
  await panel.getByLabel('Freigabe', { exact: true }).fill('\\\\nas.local\\backup')
  await panel.getByLabel('Passwort').fill('geheim, mit Komma')
  await panel.getByRole('button', { name: 'Speichern' }).click()
  await expect(panel).toContainText('Für eine SMB-Freigabe fehlt der Benutzer.')
  await panel.getByLabel('Benutzer').fill('reifeos')
  await panel.getByRole('switch', { name: 'Automatisch sichern' }).click()
  await panel.getByRole('spinbutton', { name: 'Abstand in Tagen' }).fill('3')
  await panel.getByLabel('Uhrzeit', { exact: true }).fill('04:15')
  await panel.getByRole('button', { name: 'Speichern' }).click()
  await expect(panel).toContainText('Backup-Einstellungen gespeichert.')
  // the simulator has no system helper: neither the check nor the backup can work
  await expect(panel).toContainText(
    'Die Verbindung klappt noch nicht: Der Systemhelfer läuft nicht',
  )

  await page.reload()
  await expect(panel.getByLabel('Freigabe', { exact: true })).toHaveValue('//nas.local/backup')
  await expect(panel.getByLabel('Benutzer')).toHaveValue('reifeos')
  await expect(panel.getByLabel('Passwort')).toHaveValue('')
  await expect(panel).toContainText('Gespeichert. Leer lassen, um es zu behalten.')
  await expect(panel.getByRole('switch', { name: 'Automatisch sichern' })).toBeChecked()
  await expect(panel.getByRole('spinbutton', { name: 'Abstand in Tagen' })).toHaveValue('3')
  await expect(panel.getByLabel('Uhrzeit', { exact: true })).toHaveValue('04:15')
  await expect(panel).toContainText(/Nächstes automatisches Backup: .*04:15/)
  await panel.getByRole('button', { name: 'Backup jetzt' }).click()
  await expect(panel).toContainText('Der Systemhelfer läuft nicht')
  expect(problems).toEqual([])
})

test('system: install a new version, with GitHub and the update as stand-ins', async ({ page }) => {
  const problems = complaints(page)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const versionNow = ((await (await page.request.get('/api/system')).json()) as { version: string })
    .version
  const info = {
    current: versionNow,
    problem: '',
    auto_check: true,
    latest: {
      version: '99.0.0',
      name: 'ReifeOS 99.0.0',
      published_at: '2026-12-24T10:00:00Z',
      url: 'https://github.com/ThorstenBoettler/ReifeOS/releases/tag/v99.0.0',
      notes:
        '## 99.0.0 (24.12.2026)\n\n### Neu\n\n- Updates direkt aus dem Browser\n\n' +
        '## 98.0.0 (23.12.2026)\n\n### Behoben\n\n- Eine Version ohne eigenen Release',
      notes_since: versionNow,
      notes_en:
        '## 99.0.0 (24.12.2026)\n\n### New\n\n- Updates right from the browser\n\n' +
        '## 98.0.0 (23.12.2026)\n\n### Fixed\n\n- A version without a release of its own',
      size: 9_000_000,
    },
    newer: true,
    checked_at: Math.floor(Date.now() / 1000),
    check_error: '',
    running: false,
    last: null as null | Record<string, unknown>,
  }
  let sent: unknown = null
  await page.route('**/api/system/update', (route) => {
    if (route.request().method() === 'POST') {
      sent = route.request().postDataJSON()
      info.running = true
      info.last = {
        from_version: versionNow,
        to_version: '99.0.0',
        stage: 'install',
        message: 'ReifeOS 99.0.0 wird installiert …',
        started_at: Math.floor(Date.now() / 1000),
        updated_at: Math.floor(Date.now() / 1000),
      }
      return route.fulfill(json({ version: '99.0.0' }, 202))
    }
    return route.fulfill(json(info))
  })

  await page.goto('/settings/system')
  const panel = page.locator('section', { has: page.getByRole('heading', { name: 'Update' }) })
  await expect(panel.locator('[data-test=update-current]')).toHaveText(versionNow)
  await expect(panel.locator('[data-test=update-latest]')).toContainText('99.0.0 vom 24.12.2026')
  await panel.getByText(`Alles Neue seit ${versionNow}`).click()
  await expect(panel.getByText('Eine Version ohne eigenen Release')).toBeVisible()
  await page.locator('[data-test=language-en]').click()
  await expect(panel.getByText('A version without a release of its own')).toBeVisible()
  await expect(panel.getByText('Eine Version ohne eigenen Release')).toHaveCount(0)
  await page.locator('[data-test=language-de]').click()
  await panel.getByRole('button', { name: 'Auf 99.0.0 aktualisieren' }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Auf ReifeOS 99.0.0 aktualisieren?' })
  await expect(dialog).toContainText('ein bis zwei Minuten')
  await dialog.getByRole('button', { name: 'Aktualisieren' }).click()
  await expect(panel.getByRole('status')).toHaveText('ReifeOS 99.0.0 wird installiert …')
  expect(sent).toEqual({ version: '99.0.0' })
  expect(problems).toEqual([])
})

test('system: put back a backup of the NAS, with the NAS and the restart as stand-ins', async ({
  page,
}) => {
  const problems = complaints(page)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const at = Math.floor(new Date(2026, 11, 24, 3, 0).getTime() / 1000)
  const name = 'ReifeOS-reifeschrank_2026-12-24-030000_auto.tar.gz'
  const state = {
    impossible: '',
    phase: 'idle',
    source: null as null | string,
    file: null as null | string,
    received: 0,
    total: null as null | number,
    problem: '',
    contents: null as null | Record<string, unknown>,
    running: false,
    last: null as null | Record<string, unknown>,
  }
  const sent: unknown[] = []
  let restarted = false
  await page.route('**/api/system/restore/files', (route) =>
    route.fulfill(json({ files: [{ name, bytes: 9_400_000, at, auto: true }] })),
  )
  await page.route('**/api/system/restore/fetch', (route) => {
    sent.push(route.request().postDataJSON())
    const loading = { ...state, phase: 'loading', source: 'nas', file: name, total: 9_400_000 }
    Object.assign(state, {
      phase: 'ready',
      source: 'nas',
      file: name,
      contents: {
        created_at: at,
        host: 'reifeschrank',
        version: '0.11.1',
        users: ['Anna'],
        measured_from: at - 86_400,
        measured_to: at,
        control: true,
        program: null,
        program_phase: null,
        program_phases: 0,
        credentials: true,
        config: 'same',
        config_changes: [],
      },
    })
    return route.fulfill(json(loading, 202))
  })
  await page.route('**/api/system/restore', (route) => {
    if (route.request().method() === 'POST') {
      sent.push(route.request().postDataJSON())
      state.running = true
      return route.fulfill(json(state, 202))
    }
    // the backup does not know this login
    if (restarted) return route.fulfill(json({ detail: 'Nicht angemeldet' }, 401))
    return route.fulfill(json(state))
  })

  await page.goto('/settings/system')
  const panel = page.getByRole('region', { name: 'Backup einspielen' })
  await panel.getByRole('button', { name: 'Vom NAS auswählen' }).click()
  await panel.getByRole('button', { name: /24\.12\.2026.*03:00/ }).click()
  await expect(panel).toContainText('Geprüftes Backup')
  await expect(panel).toContainText('auf „reifeschrank“ mit ReifeOS 0.11.1')
  await panel.getByRole('button', { name: 'Dieses Backup einspielen' }).click()
  const dialog = page.getByRole('alertdialog', { name: /Backup vom 24\.12\.2026/ })
  await expect(dialog).toContainText('Alle müssen sich neu anmelden')
  await dialog.getByRole('button', { name: 'Einspielen' }).click()
  await expect(panel.getByRole('status')).toHaveText('Einspielen startet …')
  expect(sent).toEqual([{ name, bytes: 9_400_000 }, { config: false }])
  await page.route('**/api/auth', (route) =>
    route.fulfill(json({ password_set: true, name_needed: false, logged_in: false, user: null })),
  )
  restarted = true
  await expect(page).toHaveURL(/\/login\?/)
  await expect(page.locator('[data-test=login-restored]')).toContainText(
    'ReifeOS läuft jetzt mit dem Backup.',
  )
  expect(problems).toEqual([])
})

test('system: a file that is no backup is refused by the service', async ({ page }) => {
  const problems = complaints(page)
  await page.goto('/settings/system')
  const panel = page.getByRole('region', { name: 'Backup einspielen' })
  // the simulator is not a Pi with ReifeOS installed: looking at a backup works, no more
  await expect(panel.locator('[data-test=restore-impossible]')).toBeVisible()
  await panel.locator('input[type=file]').setInputFiles({
    name: 'urlaub.tar.gz',
    mimeType: 'application/gzip',
    buffer: Buffer.from('nur ein Text'),
  })
  await expect(panel.getByRole('alert')).toContainText('Dieses Backup geht nicht')
  await expect(panel.getByRole('button', { name: 'Datei auswählen' })).toBeEnabled()
  expect(problems).toEqual([])
})
