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
  looks: ['reifeos', 'original'],
  running: false,
  sent: 0,
  total: 0,
  last: null,
}

let panel: VueWrapper
let sent: { method: string; url: string; body?: unknown }[]

async function open(state: Partial<Record<keyof typeof STATE, unknown>> = {}): Promise<void> {
  sent = []
  vi.stubGlobal('fetch', (input: Request | string, init?: RequestInit) => {
    if (typeof input === 'string') {
      sent.push({ method: init?.method ?? 'GET', url: input, body: init?.body })
    } else if (input.method !== 'GET') {
      const { pathname, search } = new URL(input.url)
      sent.push({ method: input.method, url: pathname + search })
    }
    return Promise.resolve(Response.json({ ...STATE, ...state }))
  })
  panel = mount(DisplayPanel, { attachTo: document.body, global: { plugins: [makeI18n('de')] } })
  await flushPromises()
}

/** Press the button, say yes; returns what the question says. */
async function press(button: string): Promise<string> {
  await panel.get(`[data-test=${button}]`).trigger('click')
  await flushPromises()
  const question = document.querySelector('[role=alertdialog], [role=dialog]')?.textContent ?? ''
  document.querySelector<HTMLElement>('[data-test=display-confirm-confirm]')!.click()
  await flushPromises()
  return question
}

afterEach(() => {
  panel.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('the display box', () => {
  it('puts the firmware of ReifeOS on without a file', async () => {
    await open()
    const choices = ['reifeos', 'original'].map((c) => panel.get(`[data-test=choice-${c}]`).text())
    expect(choices).toEqual(['ReifeOS', 'Classic Pi-Ager'])
    expect(panel.get('[data-test=display-look]').text()).toBe('Classic Pi-Ager')
    expect(await press('display-install')).toContain('„ReifeOS“ geht aufs Display.')
    expect(sent).toEqual([{ method: 'POST', url: '/api/display/firmware?look=reifeos' }])
  })

  it("puts Pi-Ager's firmware back on", async () => {
    await open({ look: 'reifeos' })
    expect(panel.get('[data-test=display-look]').text()).toBe('ReifeOS')
    await panel.get('[data-test=choice-original]').trigger('click')
    expect(await press('display-install')).toContain('„Classic Pi-Ager“ geht aufs Display.')
    expect(sent).toEqual([{ method: 'POST', url: '/api/display/firmware?look=original' }])
  })

  it('sends a file of your own as it is', async () => {
    await open()
    const file = new File(['tft'], 'eigene.tft')
    const input = panel.get('[data-test=display-file]')
    Object.defineProperty(input.element, 'files', { value: [file] })
    await input.trigger('change')
    expect(await press('display-upload')).toContain('„eigene.tft“ geht aufs Display.')
    expect(sent).toEqual([{ method: 'PUT', url: '/api/display/firmware', body: file }])
  })

  it('offers what there is for the model', async () => {
    await open({ model: 'NX3224F028_011', looks: ['original'] })
    expect(panel.get('[data-test=display-hint]').text()).toContain(
      'Für NX3224F028 gibt es nur „Classic Pi-Ager“',
    )
    expect(panel.find('[data-test=choice-reifeos]').exists()).toBe(false)
    await press('display-install')
    expect(sent.map((request) => request.url)).toEqual(['/api/display/firmware?look=original'])
    panel.unmount()

    await open({ model: 'NX4832K035_011R', looks: [] })
    expect(panel.get('[data-test=display-hint]').text()).toContain('Für NX4832K035 bringt ReifeOS')
    expect(panel.find('[data-test=display-install]').exists()).toBe(false)
    expect(panel.find('[data-test=display-file]').exists()).toBe(true)
  })

  it('asks for a new upload after an update with other pictures', async () => {
    await open({ look: 'outdated' })
    expect(panel.get('[data-test=display-look]').text()).toContain('Spiele sie neu auf')
  })
})
