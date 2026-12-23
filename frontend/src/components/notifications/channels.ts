// SPDX-License-Identifier: GPL-3.0-only
/**
 * The forms of the channels (step 3.4 in the service): which fields each one has, and how
 * a form becomes the body of `PUT /api/notifications/{channel}`.
 *
 * A stored secret comes back as "***" and is never shown. Its box stays empty with a
 * note; left empty, the form sends "***" again and the service keeps what it has.
 */
import type { components } from '@/api/schema'

export type Channel = components['schemas']['Channel']
export type MessageChannel = components['schemas']['MessageChannel']
export type NotificationsOut = components['schemas']['NotificationsOut']

/** Browser push has no form: each browser switches itself on (PushDialog.vue, push.ts). */
export type FormChannel = Exclude<Channel, 'webpush'>

export const CHANNELS: readonly Channel[] = [
  'webpush',
  'email',
  'pushover',
  'telegram',
  'openwa',
  'mqtt',
]
export const MESSAGE_CHANNELS: readonly MessageChannel[] = [
  'webpush',
  'email',
  'pushover',
  'telegram',
  'openwa',
]
export const MASK = '***'

interface Base {
  key: string
  required?: boolean
  /** Its hint is `notifications.hints.<channel>.<key>`. */
  hint?: boolean
  placeholder?: string
}
export type ChannelField = Base &
  (
    | { kind: 'text'; type?: 'text' | 'email' | 'url'; autocomplete?: string }
    | { kind: 'secret' }
    | { kind: 'number'; min: number; max: number; fallback: number; digits?: number; unit?: string }
    | { kind: 'switch' }
    | { kind: 'select'; options: string[] }
    | { kind: 'list'; max: number }
  )

export const CHANNEL_FIELDS: Record<FormChannel, ChannelField[]> = {
  email: [
    { key: 'host', kind: 'text', required: true, placeholder: 'smtp.example.org' },
    { key: 'port', kind: 'number', min: 1, max: 65535, fallback: 587 },
    { key: 'security', kind: 'select', options: ['auto', 'starttls', 'ssl', 'none'], hint: true },
    { key: 'username', kind: 'text', autocomplete: 'username' },
    { key: 'password', kind: 'secret' },
    { key: 'sender', kind: 'text', type: 'email', hint: true },
    { key: 'recipients', kind: 'list', max: 10, required: true, hint: true },
  ],
  pushover: [
    { key: 'user_key', kind: 'text', required: true, hint: true },
    { key: 'api_token', kind: 'secret', required: true },
  ],
  telegram: [
    { key: 'bot_token', kind: 'secret', required: true },
    { key: 'chat_id', kind: 'text', required: true, hint: true },
  ],
  openwa: [
    {
      key: 'url',
      kind: 'text',
      type: 'url',
      required: true,
      placeholder: 'http://192.168.1.10:2785',
    },
    { key: 'session', kind: 'text', required: true, hint: true },
    { key: 'api_key', kind: 'secret', required: true },
    { key: 'chat_id', kind: 'text', required: true, hint: true },
    { key: 'group', kind: 'switch', hint: true },
  ],
  mqtt: [
    { key: 'host', kind: 'text', required: true, placeholder: '192.168.1.10' },
    { key: 'port', kind: 'number', min: 1, max: 65535, fallback: 1883 },
    { key: 'tls', kind: 'switch' },
    { key: 'username', kind: 'text', autocomplete: 'username' },
    { key: 'password', kind: 'secret' },
    { key: 'topic', kind: 'text', hint: true },
    { key: 'interval_s', kind: 'number', min: 1, max: 3600, fallback: 10, unit: 's' },
  ],
}

/** What the boxes hold: text for text boxes, numbers, on/off. */
export type Form = Record<string, string | number | boolean | null>

/** The boxes for a channel, from what is stored (`null`: not set up yet). */
export function formFrom(channel: FormChannel, stored: Record<string, unknown> | null): Form {
  const form: Form = {}
  for (const field of CHANNEL_FIELDS[channel]) {
    const value = stored?.[field.key]
    switch (field.kind) {
      case 'secret':
        form[field.key] = ''
        break
      case 'number':
        form[field.key] = typeof value === 'number' ? value : field.fallback
        break
      case 'switch':
        form[field.key] = value === true
        break
      case 'select':
        form[field.key] = typeof value === 'string' ? value : (field.options[0] ?? '')
        break
      case 'list':
        form[field.key] = Array.isArray(value) ? value.join('\n') : ''
        break
      default:
        form[field.key] = typeof value === 'string' ? value : ''
    }
  }
  return form
}

/** The secrets that are stored: their boxes may stay empty. */
export function storedSecrets(
  channel: FormChannel,
  stored: Record<string, unknown> | null,
): string[] {
  return CHANNEL_FIELDS[channel]
    .filter((field) => field.kind === 'secret' && stored?.[field.key] === MASK)
    .map((field) => field.key)
}

/** The lines of a list box: one entry per line or separated by commas. */
export function listOf(text: string): string[] {
  return text
    .split(/[\n,;]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

/** The body for the service; an empty box of a stored secret keeps it. */
export function bodyFrom(
  channel: FormChannel,
  form: Form,
  kept: string[],
): Record<string, unknown> {
  const body: Record<string, unknown> = {}
  for (const field of CHANNEL_FIELDS[channel]) {
    const value = form[field.key]
    switch (field.kind) {
      case 'secret': {
        const text = String(value ?? '')
        body[field.key] = text === '' && kept.includes(field.key) ? MASK : text
        break
      }
      case 'number':
        body[field.key] = typeof value === 'number' ? value : field.fallback
        break
      case 'switch':
        body[field.key] = value === true
        break
      case 'select':
        // "auto" is the service's null: by the port, as in Pi-Ager
        body[field.key] = value === 'auto' ? null : value
        break
      case 'list':
        body[field.key] = listOf(String(value ?? ''))
        break
      default:
        body[field.key] = String(value ?? '').trim()
    }
  }
  return body
}

/** Required boxes that are still empty (a stored secret counts as filled). */
export function missing(channel: FormChannel, form: Form, kept: string[]): string[] {
  return CHANNEL_FIELDS[channel]
    .filter((field) => field.required)
    .filter((field) => {
      const value = form[field.key]
      if (field.kind === 'secret') return value === '' && !kept.includes(field.key)
      if (field.kind === 'list') return listOf(String(value ?? '')).length === 0
      return typeof value === 'string' && value.trim() === ''
    })
    .map((field) => field.key)
}

/** A short line about a channel that is set up, without secrets or phone numbers. */
export function describeChannel(channel: Channel, stored: Record<string, unknown>): string {
  const text = (key: string) => (typeof stored[key] === 'string' ? stored[key] : '')
  switch (channel) {
    case 'email':
    case 'mqtt': {
      const port = typeof stored.port === 'number' ? `:${stored.port}` : ''
      return `${text('host')}${port}`
    }
    case 'pushover':
      return text('user_key') ? `${text('user_key').slice(0, 4)}…` : ''
    case 'telegram':
    case 'webpush': // the list counts the devices
      return ''
    case 'openwa':
      return [text('url'), text('session')].filter(Boolean).join(' · ')
  }
}
