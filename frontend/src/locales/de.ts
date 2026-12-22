// SPDX-License-Identifier: GPL-3.0-only
export default {
  app: { name: 'ReifeOS' },
  login: {
    title: 'Anmelden',
    setupTitle: 'Passwort festlegen',
    setupHint:
      'ReifeOS startet zum ersten Mal. Lege das Passwort fest, mit dem du dich künftig anmeldest (mindestens 8 Zeichen).',
    password: 'Passwort',
    repeat: 'Passwort wiederholen',
    show: 'Passwort zeigen',
    hide: 'Passwort verbergen',
    submit: 'Anmelden',
    setupSubmit: 'Festlegen und anmelden',
    busy: 'Einen Moment …',
    mismatch: 'Die beiden Passwörter sind nicht gleich.',
    empty: 'Bitte das Passwort eingeben.',
    retry: 'Erneut versuchen',
    forgotten: 'Passwort vergessen? Auf dem Pi zurücksetzen: sudo -u reifeos reifeos password',
  },
  home: {
    title: 'Übersicht',
    placeholder: 'Du bist angemeldet. Die Übersicht mit dem Schrank folgt in Schritt 4.3.',
    version: 'Version',
    hardware: 'Hardware',
    started: 'Dienst läuft seit',
    simulator: 'Simulator',
    raspberryPi: 'Raspberry Pi',
    apiDocs: 'Beschreibung der API',
    logout: 'Abmelden',
  },
  errors: {
    offline: 'Der Pi antwortet nicht. Ist er an und im selben Netz?',
    unknown: 'Etwas ist schiefgegangen: {message}',
  },
}
