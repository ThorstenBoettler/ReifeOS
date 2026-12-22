// SPDX-License-Identifier: GPL-3.0-only
import type { Messages } from '@/i18n'

export default {
  app: { name: 'ReifeOS' },
  login: {
    title: 'Log in',
    setupTitle: 'Set a password',
    setupHint:
      'ReifeOS is starting for the first time. Set the password you will log in with (at least 8 characters).',
    password: 'Password',
    repeat: 'Repeat password',
    show: 'Show password',
    hide: 'Hide password',
    submit: 'Log in',
    setupSubmit: 'Set and log in',
    busy: 'One moment …',
    mismatch: 'The two passwords differ.',
    empty: 'Please enter the password.',
    retry: 'Try again',
    forgotten: 'Forgot the password? Reset it on the Pi with',
  },
  shell: {
    navigation: 'Pages',
    tabs: 'Pages',
    settings: 'Settings',
    skip: 'Skip to content',
    logout: 'Log out',
    version: 'Version {version}',
  },
  theme: {
    label: 'Appearance',
    light: 'Light',
    dark: 'Dark',
    system: 'Automatic',
  },
  pages: {
    overview: {
      title: 'Overview',
      short: 'Overview',
      about:
        'The cabinet with live values, relays where they sit, scales and meat probes, plus start and stop.',
      piAger: 'Monitor',
    },
    history: {
      title: 'History',
      short: 'History',
      about:
        'Temperature, humidity, weight and meat probes over time, with a chosen period and zoom.',
      piAger: 'Diagrams',
    },
    programs: {
      title: 'Curing programs',
      short: 'Programs',
      about: 'Create, edit and start curing programs, phase by phase.',
      piAger: 'Aging table',
    },
    scales: {
      title: 'Scales',
      short: 'Scales',
      about: 'Weight and weight loss per scale, tare and calibration with a wizard.',
      piAger: 'Scale wizard',
    },
    webcam: {
      title: 'Webcam',
      short: 'Webcam',
      about: 'A current picture from inside the cabinet.',
      piAger: 'Webcam',
    },
    events: {
      title: 'Events',
      short: 'Events',
      about: 'Alarms and messages to acknowledge, plus the log of the service.',
      piAger: 'Logs',
    },
    control: {
      title: 'Control',
      short: 'Control',
      about: 'Mode, set points, switching limits, circulation, exhaust, light, UV and defrost.',
      piAger: 'Settings',
    },
    hardware: {
      title: 'Hardware',
      short: 'Hardware',
      about: 'Sensors, meat probes, calibration and display.',
      piAger: 'Settings and Admin',
    },
    notifications: {
      title: 'Notifications',
      short: 'Notifications',
      about:
        'Email, Pushover, Telegram, WhatsApp through OpenWA and MQTT, and which event goes where.',
      piAger: 'Notification',
    },
    system: {
      title: 'System',
      short: 'System',
      about: 'Wi-Fi, hotspot, time, backup, password, restart and shutdown.',
      piAger: 'Admin and Changelog',
    },
    more: { title: 'More', short: 'More' },
  },
  placeholder: {
    comes: 'Step {step} fills this page.',
    piAger: 'In Pi-Ager: {page}',
  },
  system: {
    title: 'About ReifeOS',
    version: 'Version',
    hardware: 'Hardware',
    started: 'Service running since',
    simulator: 'Simulator',
    raspberryPi: 'Raspberry Pi',
    apiDocs: 'API documentation',
  },
  errors: {
    offline: 'The Pi does not answer. Is it on and in the same network?',
    unknown: 'Something went wrong: {message}',
  },
} satisfies Messages
