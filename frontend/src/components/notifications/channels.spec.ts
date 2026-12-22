// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'

import {
  bodyFrom,
  describeChannel,
  formFrom,
  listOf,
  MASK,
  missing,
  storedSecrets,
} from './channels'

const EMAIL = {
  host: 'smtp.example.org',
  port: 465,
  security: 'ssl',
  username: 'schrank@example.org',
  password: MASK,
  sender: '',
  recipients: ['a@example.org', 'b@example.org'],
}

describe('the forms of the channels', () => {
  it('fills the boxes from what is stored, never with a secret', () => {
    const form = formFrom('email', EMAIL)
    expect(form).toMatchObject({
      host: 'smtp.example.org',
      port: 465,
      security: 'ssl',
      password: '',
      recipients: 'a@example.org\nb@example.org',
    })
    expect(storedSecrets('email', EMAIL)).toEqual(['password'])
  })

  it('starts a new channel with the usual port and "auto"', () => {
    expect(formFrom('email', null)).toMatchObject({ port: 587, security: 'auto', host: '' })
    expect(formFrom('mqtt', null)).toMatchObject({ port: 1883, tls: false, interval_s: 10 })
  })

  it('keeps a stored secret when its box stays empty', () => {
    const form = formFrom('email', EMAIL)
    expect(bodyFrom('email', form, ['password']).password).toBe(MASK)
    form.password = 'neu'
    expect(bodyFrom('email', form, ['password']).password).toBe('neu')
    // a new channel has nothing to keep
    expect(bodyFrom('email', formFrom('email', null), []).password).toBe('')
  })

  it('sends "auto" as no choice and a list as entries', () => {
    const form = formFrom('email', null)
    form.recipients = ' a@example.org, b@example.org\n\nc@example.org; '
    const body = bodyFrom('email', form, [])
    expect(body.security).toBeNull()
    expect(body.recipients).toEqual(['a@example.org', 'b@example.org', 'c@example.org'])
    expect(listOf(' , ;\n')).toEqual([])
  })

  it('names the empty required boxes; a stored secret counts as filled', () => {
    const fresh = formFrom('pushover', null)
    expect(missing('pushover', fresh, [])).toEqual(['user_key', 'api_token'])
    const stored = { user_key: 'uQiRzpo4DXghDmr9QzzfQu27cmVRsG', api_token: MASK }
    expect(missing('pushover', formFrom('pushover', stored), ['api_token'])).toEqual([])
  })

  it('describes a channel without its secrets or phone numbers', () => {
    expect(describeChannel('email', EMAIL)).toBe('smtp.example.org:465')
    expect(describeChannel('pushover', { user_key: 'uQiRzpo4DXghDmr9' })).toBe('uQiR…')
    const openwa = {
      url: 'http://10.0.0.5:2785',
      session: 'reifeos',
      api_key: MASK,
      chat_id: '491701234567',
      group: false,
    }
    expect(describeChannel('openwa', openwa)).toBe('http://10.0.0.5:2785 · reifeos')
    expect(describeChannel('telegram', { bot_token: MASK, chat_id: '12345' })).toBe('')
  })
})
