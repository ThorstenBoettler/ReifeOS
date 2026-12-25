// SPDX-License-Identifier: GPL-3.0-only
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { components } from '@/api/schema'
import LanguageSwitch from '@/components/LanguageSwitch.vue'
import { makeI18n } from '@/i18n'
import en from '@/locales/en'
import { useLanguagesStore } from '@/stores/languages'
import { fakeApi, offline, type Answer, type Call } from '@/testing/fakeApi'
import { makeSettings } from '@/testing/settings'

import LanguagePanel from './LanguagePanel.vue'
import { newLanguages } from './languages'
import LanguagesPanel from './LanguagesPanel.vue'

type LanguageOut = components['schemas']['LanguageOut']
type UploadOut = components['schemas']['UploadOut']

const FRENCH: LanguageOut = {
  code: 'fr',
  name: 'Français',
  translated: 1500,
  total: 1898,
  changed_at: 1_766_000_000,
}
const DONE: UploadOut = {
  language: FRENCH,
  added: 1500,
  changed: 0,
  removed: 0,
  unknown: 0,
  broken: 0,
  broken_texts: [],
}

let calls: Call[]
let there: LanguageOut[]
let texts: Record<string, string>
let mounted: VueWrapper[]
const reload = vi.fn()
const saved = vi.fn<(file: Blob) => string>()

function serve(routes: Record<string, Answer> = {}): void {
  ;({ calls } = fakeApi({
    'GET /api/languages': () => [200, there],
    'GET /api/languages/fr/interface': () => [200, texts],
    'GET /api/languages/fr/file': [200, new Blob(['{}'], { type: 'application/json' })],
    'GET /api/languages/nl/file': [200, new Blob(['{}'], { type: 'application/json' })],
    'PUT /api/languages': () => {
      there = [FRENCH]
      return [200, DONE]
    },
    'DELETE /api/languages/fr': () => {
      there = []
      return [204]
    },
    'GET /api/settings': [200, makeSettings()],
    ...routes,
  }))
}

beforeEach(() => {
  localStorage.clear()
  document.cookie = 'reifeos_language=; path=/; max-age=0'
  there = [FRENCH]
  texts = { 'system.languages.upload': 'Envoyer le fichier' }
  mounted = []
  reload.mockReset()
  vi.spyOn(window.location, 'reload').mockImplementation(reload)
  vi.spyOn(navigator, 'languages', 'get').mockReturnValue(['de-DE'])
  saved.mockReset()
  URL.createObjectURL = saved.mockReturnValue('blob:language')
  URL.revokeObjectURL = vi.fn()
  // happy-dom would open the file instead of saving it
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
})

afterEach(() => {
  mounted.forEach((wrapper) => wrapper.unmount())
  document.body.innerHTML = ''
})

/** A page with these parts, opened as `main.ts` does it. */
async function open() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const i18n = makeI18n('de')
  const store = useLanguagesStore()
  const loaded = await store.load(i18n.global).then(
    () => true,
    () => false,
  )
  const show = (component: Parameters<typeof mount>[0]) => {
    const wrapper = mount(component, {
      attachTo: document.body,
      global: { plugins: [pinia, i18n] },
    })
    mounted.push(wrapper)
    return wrapper
  }
  return { store, loaded, show, locale: i18n.global.locale, t: i18n.global.t }
}

async function pick(panel: VueWrapper, content = '{"texts": []}'): Promise<void> {
  const picker = panel.get('[data-test=language-picker]')
  const file = new File([content], 'reifeos-fr.json', { type: 'application/json' })
  Object.defineProperty(picker.element, 'files', { value: [file], configurable: true })
  await picker.trigger('change')
  await flushPromises()
}

describe('opening the page', () => {
  it('uses the uploaded language this browser chose', async () => {
    localStorage.setItem('reifeos.locale', 'fr')
    serve()
    const { locale, t } = await open()
    expect(locale.value).toBe('fr')
    expect(t('system.languages.upload')).toBe('Envoyer le fichier')
    expect(t('system.languages.new')).toBe(en.system.languages.new)
    expect(document.documentElement.lang).toBe('fr')
    expect(document.cookie).toContain('reifeos_language=fr')
  })

  it('uses it for a browser in this language, without a choice', async () => {
    vi.spyOn(navigator, 'languages', 'get').mockReturnValue(['fr-CH', 'de'])
    serve()
    expect((await open()).locale.value).toBe('fr')
  })

  it('goes on in German when the languages cannot be loaded', async () => {
    localStorage.setItem('reifeos.locale', 'fr')
    offline()
    const { loaded, locale } = await open()
    expect(loaded).toBe(false)
    expect(locale.value).toBe('de')
    expect(document.cookie).toContain('reifeos_language=de')
  })

  it('goes on in German when the chosen language was deleted', async () => {
    localStorage.setItem('reifeos.locale', 'fr')
    there = []
    serve()
    const { loaded, locale } = await open()
    expect(loaded).toBe(true)
    expect(locale.value).toBe('de')
  })
})

describe('the switch for the language of the interface', () => {
  it('offers it and loads the page again', async () => {
    serve()
    const { show, locale } = await open()
    const choice = show(LanguageSwitch)
    expect(choice.findAll('[role=radio]').map((radio) => radio.text())).toEqual(['DE', 'EN', 'FR'])
    await choice.get('[data-test=language-en]').trigger('click')
    expect(locale.value).toBe('en')
    expect(reload).not.toHaveBeenCalled()
    await choice.get('[data-test=language-fr]').trigger('click')
    expect(localStorage.getItem('reifeos.locale')).toBe('fr')
    expect(document.cookie).toContain('reifeos_language=fr')
    expect(reload).toHaveBeenCalledOnce()
  })
})

describe('the system language', () => {
  it('can be an uploaded one, the log is in English then', async () => {
    const french = makeSettings()
    french.values.system.language = 'fr'
    serve({ 'PATCH /api/settings': [200, french] })
    const panel = (await open()).show(LanguagePanel)
    await flushPromises()
    await panel.get('[data-test=choice-fr]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.body).toEqual({ system: { language: 'fr' }, program_phase: false })
    expect(panel.get('[role=status]').text()).toBe(
      'Benachrichtigungen kommen ab jetzt in der Sprache „Français“, das Protokoll ist englisch.',
    )
  })
})

describe('the uploaded languages', () => {
  it('has the template of a new language', async () => {
    there = []
    serve()
    const panel = (await open()).show(LanguagesPanel)
    expect(panel.find('[data-test=languages]').exists()).toBe(false)
    const button = panel.get('[data-test=language-template]')
    expect(button.attributes('disabled')).toBeDefined()
    const select = panel.get('[data-test=language-new]')
    expect(select.text()).toContain('Niederländisch – Nederlands')
    await select.setValue('nl')
    await button.trigger('click')
    await flushPromises()
    expect(calls.at(-1)).toMatchObject({
      path: '/api/languages/nl/file',
      query: { name: 'Nederlands', missing: 'false' },
    })
    expect(saved).toHaveBeenCalledOnce()
  })

  it('takes a file and offers the language at once', async () => {
    there = []
    serve()
    const { show, locale } = await open()
    const panel = show(LanguagesPanel)
    await pick(panel, '{"language": "fr"}')
    expect(calls.find((call) => call.method === 'PUT')?.body).toEqual({ language: 'fr' })
    expect(panel.get('[role=status]').text()).toBe(
      '„Français“ ist gespeichert. Texte neu: 1.500, geändert: 0, entfernt: 0.',
    )
    expect(panel.get('[data-test=languages]').text()).toContain(
      '1.500 von 1.898 Texten sind übersetzt, die anderen erscheinen auf Englisch.',
    )
    expect(show(LanguageSwitch).find('[data-test=language-fr]').exists()).toBe(true)
    // the page itself stays as it is
    expect(locale.value).toBe('de')
    // and it is no new language any more
    expect(panel.get('[data-test=language-new]').text()).not.toContain('Français')
  })

  it('names the texts that would not work', async () => {
    const broken = {
      id: 'interface.x#1',
      german: 'Noch {n} Tage',
      english: '{n} days left',
      translation: 'Encore des jours',
      reason: 'Der Platzhalter „{n}“ fehlt.',
      reason_en: 'The placeholder “{n}” is missing.',
    }
    serve({
      'PUT /api/languages': [200, { ...DONE, unknown: 1, broken: 52, broken_texts: [broken] }],
    })
    const panel = (await open()).show(LanguagesPanel)
    await pick(panel)
    const text = panel.get('[data-test=language-broken]').text()
    expect(text).toContain('52 Übersetzungen gehen so nicht')
    expect(text).toContain(broken.german)
    expect(text).toContain(broken.translation)
    expect(text).toContain(broken.reason)
    expect(text).toContain('und 51 weitere')
    expect(panel.text()).toContain('Einen Text aus der Datei kennt diese Version')
  })

  it('says why a file is of no use', async () => {
    serve({ 'PUT /api/languages': [422, { detail: 'Das ist keine Sprachdatei von ReifeOS.' }] })
    const panel = (await open()).show(LanguagesPanel)
    await pick(panel)
    expect(panel.get('[role=alert]').text()).toBe('Das ist keine Sprachdatei von ReifeOS.')
  })

  it('downloads all texts or those that are missing', async () => {
    serve()
    const panel = (await open()).show(LanguagesPanel)
    await panel.get('[data-test=language-missing-fr]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ missing: 'true' })
    await panel.get('[data-test=language-file-fr]').trigger('click')
    await flushPromises()
    expect(calls.at(-1)?.query).toMatchObject({ missing: 'false' })
  })

  it('has nothing missing in a complete language', async () => {
    there = [{ ...FRENCH, translated: 1898 }]
    serve()
    const panel = (await open()).show(LanguagesPanel)
    expect(panel.get('[data-test=languages]').text()).toContain('Alle 1.898 Texte sind übersetzt.')
    expect(panel.find('[data-test=language-missing-fr]').exists()).toBe(false)
  })

  it('shows new texts of the language of the page at once', async () => {
    localStorage.setItem('reifeos.locale', 'fr')
    serve()
    const panel = (await open()).show(LanguagesPanel)
    expect(panel.get('[data-test=language-upload]').text()).toBe('Envoyer le fichier')
    texts = { 'system.languages.upload': 'Téléverser' }
    await pick(panel)
    expect(panel.get('[data-test=language-upload]').text()).toBe('Téléverser')
  })

  it('deletes one, also the language of the page', async () => {
    localStorage.setItem('reifeos.locale', 'fr')
    serve()
    const { show, locale } = await open()
    const panel = show(LanguagesPanel)
    await panel.get('[data-test=language-delete-fr]').trigger('click')
    await flushPromises()
    document.querySelector<HTMLElement>('[data-test=language-remove-confirm]')!.click()
    await flushPromises()
    expect(calls.some((call) => call.method === 'DELETE')).toBe(true)
    expect(locale.value).toBe('de')
    expect(panel.find('[data-test=languages]').exists()).toBe(false)
    expect(panel.get('[role=status]').text()).toBe('„Français“ ist gelöscht.')
    expect(document.cookie).toContain('reifeos_language=de')
  })

  it('keeps the system language', async () => {
    const detail = '„Français“ ist die Systemsprache. Bitte dort erst eine andere wählen.'
    serve({ 'DELETE /api/languages/fr': [409, { detail }] })
    const panel = (await open()).show(LanguagesPanel)
    await panel.get('[data-test=language-delete-fr]').trigger('click')
    await flushPromises()
    document.querySelector<HTMLElement>('[data-test=language-remove-confirm]')!.click()
    await flushPromises()
    expect(document.querySelector('[data-test=language-remove]')?.textContent).toContain(detail)
    expect(panel.find('[data-test=languages]').exists()).toBe(true)
  })
})

describe('the languages for a new file', () => {
  it('are named in the language of the page and in their own', () => {
    const german = newLanguages('de', ['fr'])
    expect(german.map(({ code }) => code)).not.toContain('fr')
    expect(german.find(({ code }) => code === 'pt-BR')).toMatchObject({
      name: 'Português (Brasil)',
    })
    // the service takes these codes and names
    for (const { code, name } of german) {
      expect(code).toMatch(/^[a-z]{2,3}(-[A-Z]{2})?$/)
      expect(name.length).toBeLessThanOrEqual(40)
    }
    const labels = newLanguages('en', []).map(({ label }) => label)
    expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b, 'en')))
    expect(labels).toContain('French – Français')
  })
})
