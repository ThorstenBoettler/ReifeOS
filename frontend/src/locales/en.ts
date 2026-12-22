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
    forgotten: 'Forgot the password? Reset it on the Pi: sudo -u reifeos reifeos password',
  },
  home: {
    title: 'Overview',
    placeholder: 'You are logged in. The overview with the cabinet follows in step 4.3.',
    version: 'Version',
    hardware: 'Hardware',
    started: 'Service running since',
    simulator: 'Simulator',
    raspberryPi: 'Raspberry Pi',
    apiDocs: 'API documentation',
    logout: 'Log out',
  },
  errors: {
    offline: 'The Pi does not answer. Is it on and in the same network?',
    unknown: 'Something went wrong: {message}',
  },
} satisfies Messages
