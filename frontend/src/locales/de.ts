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
    forgotten: 'Passwort vergessen? Auf dem Pi zurücksetzen mit',
  },
  shell: {
    navigation: 'Seiten',
    tabs: 'Seiten',
    settings: 'Einstellungen',
    skip: 'Zum Inhalt springen',
    logout: 'Abmelden',
    version: 'Version {version}',
  },
  theme: {
    label: 'Darstellung',
    light: 'Hell',
    dark: 'Dunkel',
    system: 'Automatisch',
  },
  pages: {
    overview: {
      title: 'Übersicht',
      short: 'Übersicht',
      about:
        'Der Schrank mit Live-Werten, Relais an ihrer Position, Waagen und Fleischfühlern, dazu Start und Stopp.',
      piAger: 'Monitor',
    },
    history: {
      title: 'Verlauf',
      short: 'Verlauf',
      about:
        'Verläufe für Temperatur, Feuchte, Gewicht und Fleischfühler, mit wählbarem Zeitraum und Zoom.',
      piAger: 'Diagramme',
    },
    programs: {
      title: 'Reifeprogramme',
      short: 'Programme',
      about: 'Reifeprogramme anlegen, bearbeiten und starten, Phase für Phase.',
      piAger: 'Reifetabelle',
    },
    scales: {
      title: 'Waagen',
      short: 'Waagen',
      about: 'Gewicht und Gewichtsverlust je Waage, Tara und Kalibrieren mit Assistent.',
      piAger: 'Waagen-Assistent',
    },
    webcam: {
      title: 'Webcam',
      short: 'Webcam',
      about: 'Ein aktuelles Bild aus dem Schrank.',
      piAger: 'Webcam',
    },
    events: {
      title: 'Ereignisse',
      short: 'Ereignisse',
      about: 'Alarme und Meldungen zum Quittieren, dazu das Protokoll des Dienstes.',
      piAger: 'Logs',
    },
    control: {
      title: 'Regelung',
      short: 'Regelung',
      about: 'Betriebsart, Sollwerte, Schaltgrenzen, Umluft, Abluft, Licht, UV und Abtauen.',
      piAger: 'Einstellungen',
    },
    hardware: {
      title: 'Hardware',
      short: 'Hardware',
      about: 'Sensoren, Fleischfühler, Kalibrierung und Display.',
      piAger: 'Einstellungen und Admin',
    },
    notifications: {
      title: 'Benachrichtigungen',
      short: 'Benachrichtigungen',
      about:
        'E-Mail, Pushover, Telegram, WhatsApp über OpenWA und MQTT, und welches Ereignis wohin geht.',
      piAger: 'Benachrichtigungen',
    },
    system: {
      title: 'System',
      short: 'System',
      about: 'WLAN, Hotspot, Uhrzeit, Backup, Passwort, Neustart und Herunterfahren.',
      piAger: 'Admin und Changelog',
    },
    more: { title: 'Mehr', short: 'Mehr' },
  },
  placeholder: {
    comes: 'Diese Seite füllt Schritt {step}.',
    piAger: 'In Pi-Ager: {page}',
  },
  system: {
    title: 'Über ReifeOS',
    version: 'Version',
    hardware: 'Hardware',
    started: 'Dienst läuft seit',
    simulator: 'Simulator',
    raspberryPi: 'Raspberry Pi',
    apiDocs: 'Beschreibung der API',
  },
  errors: {
    offline: 'Der Pi antwortet nicht. Ist er an und im selben Netz?',
    unknown: 'Etwas ist schiefgegangen: {message}',
  },
}
