// SPDX-License-Identifier: GPL-3.0-only
/** The box "Display" on the page "Hardware": state, look and new firmware. */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DisplayPanel from '@/components/hardware/DisplayPanel.vue'
import { makeI18n } from '@/i18n'

const STATE = {
  connected: true,
  model: 'NX3224K028_011R',
  firmware: '163',
  look: 'pi_ager',
  running: false,
  sent: 0,
  total: 0,
  last: null,
}

let panel: VueWrapper
let puts: { url: string; body: unknown }[]

async function open(state: Partial<Record<keyof typeof STATE, unknown>> = {}): Promise<void> {
  puts = []
  vi.stubGlobal('fetch', (input: Request | string, init?: RequestInit) => {
    if (typeof input === 'string') puts.push({ url: input, body: init?.body })
    return Promise.resolve(Response.json({ ...STATE, ...state }))
  })
  panel = mount(DisplayPanel, { attachTo: document.body, global: { plugins: [makeI18n('de')] } })
  await flushPromises()
}

async function upload(file: File): Promise<void> {
  const input = panel.get('[data-test=display-file]')
  Object.defineProperty(input.element, 'files', { value: [file] })
  await input.trigger('change')
  await panel.get('[data-test=display-upload]').trigger('click')
  await flushPromises()
  document.querySelector<HTMLElement>('[data-test=display-confirm-confirm]')!.click()
  await flushPromises()
}

afterEach(() => {
  panel.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('the display box', () => {
  it("sends Pi-Ager's file with the look of ReifeOS", async () => {
    await open()
    const choices = ['reifeos', 'original'].map((c) => panel.get(`[data-test=choice-${c}]`).text())
    expect(choices).toEqual(['ReifeOS', 'Classic Pi-Ager'])
    expect(panel.get('[data-test=display-look]').text()).toBe('Classic Pi-Ager')
    expect(panel.get('[data-test=display-download]').attributes('href')).toMatch(
      /^https:\/\/github\.com\/.*\/var\/www\/nextion\/NX3224K028\/pi-ager\.tft$/,
    )
    const file = new File(['tft'], 'pi-ager.tft')
    await upload(file)
    expect(puts).toEqual([{ url: '/api/display/firmware?look=reifeos', body: file }])
  })

  it('sends a file as it is', async () => {
    await open({ look: 'reifeos' })
    expect(panel.get('[data-test=display-look]').text()).toBe('ReifeOS')
    await panel.get('[data-test=choice-original]').trigger('click')
    expect(panel.find('[data-test=display-download]').exists()).toBe(false)
    expect(panel.get('[data-test=display-hint]').text()).toContain('pi-ager.zip')
    await upload(new File(['tft'], 'pi-ager.tft'))
    expect(puts.map((put) => put.url)).toEqual(['/api/display/firmware?look=original'])
  })

  it('says for which models the look is not available', async () => {
    await open({ model: 'NX3224F028_011' })
    expect(panel.get('[data-test=display-hint]').text()).toContain(
      'Für NX3224F028 gibt es nur „Classic Pi-Ager“',
    )
    expect(panel.find('[data-test=display-download]').exists()).toBe(false)
  })

  it('asks for a new upload after an update with other pictures', async () => {
    await open({ look: 'outdated' })
    expect(panel.get('[data-test=display-look]').text()).toContain('Spiele sie neu auf')
  })
})
