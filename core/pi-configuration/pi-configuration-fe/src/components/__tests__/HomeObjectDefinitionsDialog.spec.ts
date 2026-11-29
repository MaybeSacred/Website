import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import HomeObjectDefinitionsDialog from '../HomeObjectDefinitionsDialog.vue'
import type { HomeObjectDefinition } from '@/types/homeObjectDefinition'
import { planterColors } from '@/utils/planterColors'

const definition: HomeObjectDefinition = {
  id: 'one', name: 'Planter', description: 'Description', descriptive_image: 'https://example.com/planter.png',
  urls: ['https://example.com/manual'], symbol: { type: 'circle', color: '#80016372' },
  metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
}
const response = (value: unknown) => new Response(JSON.stringify(value), {
  headers: { 'Content-Type': 'application/json' },
})
const button = (wrapper: ReturnType<typeof mount>, text: string) =>
  wrapper.findAll('button').find(item => item.text() === text)!
const createWrapper = () => mount(HomeObjectDefinitionsDialog, {
  props: { definitions: [structuredClone(definition), { ...structuredClone(definition), id: 'two', name: 'Device' }],
    loading: false, loadError: '' },
})

describe('HomeObjectDefinitionsDialog', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
    for (const method of ['showModal', 'close']) Object.defineProperty(HTMLDialogElement.prototype, method, {
      configurable: true, value: function (this: HTMLDialogElement) { this.open = method === 'showModal' },
    })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal')
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'close')
  })

  it('honors requested selection before definitions load, reports missing records and follows navigation', async () => {
    const wrapper = mount(HomeObjectDefinitionsDialog, { props: {
      definitions: [], definitionId: 'two', loading: true, loadError: '',
    } })
    expect(wrapper.text()).not.toContain('Definition not found.')
    await wrapper.setProps({ loading: false })
    expect(wrapper.text()).toContain('Definition not found.')
    await wrapper.setProps({ definitions: [definition, { ...definition, id: 'two', name: 'Device' }] })
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('Device')
    await wrapper.setProps({ definitionId: 'one' })
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('Planter')
    await button(wrapper, 'Device').trigger('click')
    expect(wrapper.emitted('selected')!.slice(-1)[0]).toEqual(['two'])
    wrapper.unmount()
  })

  it('selects definitions, shows metadata and previews shape colors in RGBA', async () => {
    const wrapper = createWrapper()
    expect(wrapper.get<HTMLDialogElement>('dialog').element.open).toBe(true)
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('Planter')
    expect(wrapper.get('img.descriptive-image').attributes('src')).toBe(definition.descriptive_image)
    expect(wrapper.get('svg.symbol-preview').attributes('fill')).toBe('#01637280')
    expect(wrapper.find('circle').exists()).toBe(true)
    await wrapper.get('#definition-symbol').setValue('star')
    expect(wrapper.find('polygon').exists()).toBe(true)
    await wrapper.get('#definition-symbol').setValue('square')
    expect(wrapper.find('rect').exists()).toBe(true)
    await button(wrapper, 'Device').trigger('click')
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('Device')
    expect(fetch).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('creates a named definition, emits it and selects it after parent update', async () => {
    const wrapper = createWrapper()
    await button(wrapper, 'Add definition').trigger('click')
    expect(wrapper.findAll<HTMLDialogElement>('dialog')[1]!.element.open).toBe(true)
    await wrapper.get('#new-definition-name').setValue('  New definition  ')
    const created: HomeObjectDefinition = { ...definition, id: 'new', name: 'New definition',
      symbol: { type: 'square', color: '#FF0D0DF2' } }
    vi.mocked(fetch).mockResolvedValueOnce(response(created))
    await wrapper.get('[aria-labelledby="new-definition-title"] form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenCalledWith('/api/home-object-definitions/', expect.objectContaining({
      method: 'POST', body: JSON.stringify({
        name: 'New definition', symbol: { type: 'square', color: '#FF0D0DF2' },
      }),
    }))
    expect(wrapper.emitted('saved')![0]).toEqual([created])
    await wrapper.setProps({ definitions: [definition, created] })
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('New definition')
    expect(wrapper.get<HTMLSelectElement>('#definition-symbol').element.value).toBe('square')
    expect(wrapper.get<HTMLSelectElement>('#definition-color').element.value).toBe('#FF0D0DF2')
    expect(wrapper.get('svg.symbol-preview').attributes('fill')).toBe('#0D0DF2FF')
    wrapper.unmount()
  })

  it('saves metadata and edited symbol with ARGB and preserves drafts on errors', async () => {
    const wrapper = createWrapper()
    await wrapper.get('#definition-description').setValue('Updated')
    await wrapper.get('#definition-symbol').setValue('star')
    await wrapper.get('#definition-color').setValue('#FFF2CC45')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 422 }))
    await wrapper.get('section form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 422')
    expect(wrapper.get<HTMLTextAreaElement>('#definition-description').element.value).toBe('Updated')
    expect(JSON.parse(vi.mocked(fetch).mock.lastCall![1]!.body as string)).toEqual({
      name: 'Planter', description: 'Updated',
      urls: definition.urls, symbol: { type: 'star', color: '#FFF2CC45' },
    })
    wrapper.unmount()
  })

  it('confirms deletion, retains drafts on conflict, blocks duplicate writes and selects the remaining record', async () => {
    const wrapper = createWrapper()
    await wrapper.get('#definition-description').setValue('Unsaved description')
    await button(wrapper, 'Delete definition').trigger('click')
    const modal = wrapper.get<HTMLDialogElement>('[aria-labelledby="delete-definition-title"]')
    expect(modal.element.open).toBe(true)
    await modal.trigger('cancel')
    expect(fetch).not.toHaveBeenCalled()
    expect(modal.element.open).toBe(false)
    await button(wrapper, 'Delete definition').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({
      detail: 'Clear home object definition references before deleting this definition',
    }), { status: 409, headers: { 'Content-Type': 'application/json' } }))
    await modal.get('form').trigger('submit')
    await flushPromises()
    expect(modal.get('[role="alert"]').text()).toContain('Clear home object definition references')
    expect(wrapper.get<HTMLTextAreaElement>('#definition-description').element.value).toBe('Unsaved description')
    expect(wrapper.emitted('deleted')).toBeUndefined()
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await modal.get('form').trigger('submit')
    await modal.get('form').trigger('submit')
    await modal.trigger('cancel')
    expect(modal.element.open).toBe(true)
    expect(fetch).toHaveBeenCalledTimes(2)
    finish(new Response(null, { status: 204 }))
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-object-definitions/one', { method: 'DELETE' })
    expect(wrapper.emitted('deleted')).toEqual([['one']])
    await wrapper.setProps({ definitions: [{ ...definition, id: 'two', name: 'Device' }] })
    expect(wrapper.get<HTMLInputElement>('#definition-name').element.value).toBe('Device')
    expect(modal.element.open).toBe(false)
    await button(wrapper, 'Delete definition').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 204 }))
    await modal.get('form').trigger('submit')
    await flushPromises()
    await wrapper.setProps({ definitions: [] })
    expect(wrapper.text()).toContain('Select a definition or add a new one.')
    expect(wrapper.text()).not.toContain('Definition not found.')
    expect(wrapper.emitted('selected')!.slice(-1)).toEqual([['']])
    wrapper.unmount()
  })

  it('offers the planter palette and 90% saturated primary colors', async () => {
    const wrapper = createWrapper()
    const options = wrapper.findAll('#definition-color option')
    expect(options.slice(0, 7).map(option => ({
      value: option.attributes('value'), text: option.text(),
    }))).toEqual(planterColors)
    expect(options.slice(7, 10).map(option => option.text())).toEqual(['Red', 'Blue', 'Green'])
    for (const option of options.slice(7, 10)) {
      const hex = option.attributes('value')!
      const channels = [3, 5, 7].map(index => Number.parseInt(hex.slice(index, index + 2), 16) / 255)
      const saturation = (Math.max(...channels) - Math.min(...channels)) / (1 - Math.abs(Math.max(...channels) + Math.min(...channels) - 1))
      expect(saturation).toBeCloseTo(0.9, 2)
      await wrapper.get('#definition-color').setValue(hex)
      expect(wrapper.get('svg.symbol-preview').attributes('fill')).toBe(`#${hex.slice(3)}FF`)
    }
    wrapper.unmount()
  })

  it('adds and removes hyperlink drafts, rejects invalid/duplicate links, and persists them', async () => {
    const wrapper = createWrapper()
    expect(wrapper.get('.definition-links a').attributes('href')).toBe(definition.urls[0])
    await wrapper.get('#definition-new-url').setValue('https://example.com/new')
    await button(wrapper, 'Add link').trigger('click')
    expect(wrapper.findAll('.definition-links a').map(a => a.attributes('href'))).toEqual([
      ...definition.urls, 'https://example.com/new',
    ])
    await wrapper.get('#definition-new-url').setValue('https://example.com/new')
    await button(wrapper, 'Add link').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('already added')
    await wrapper.get('#definition-new-url').setValue('javascript:alert(1)')
    await button(wrapper, 'Add link').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP(S)')
    await wrapper.get('[aria-label="Remove link 1"]').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce(response(definition))
    await wrapper.get('section form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(vi.mocked(fetch).mock.lastCall![1]!.body as string).urls).toEqual(['https://example.com/new'])
    wrapper.unmount()
  })

  it('uploads descriptive images while retaining links, symbol and other pending edits', async () => {
    const wrapper = createWrapper()
    await wrapper.get('#definition-description').setValue('Pending description')
    await wrapper.get('#definition-new-url').setValue('https://example.com/new')
    await button(wrapper, 'Add link').trigger('click')
    const file = new File(['image'], 'descriptive.png', { type: 'image/png' })
    const input = wrapper.get<HTMLInputElement>('#definition-image-upload')
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    const uploaded = { ...definition, descriptive_image: '/api/descriptive-image' }
    await wrapper.setProps({ onSaved: (saved: HomeObjectDefinition) => {
      void wrapper.setProps({ definitions: [saved] })
    } })
    vi.mocked(fetch).mockResolvedValueOnce(response(uploaded))
    await input.trigger('change')
    await flushPromises()
    expect(wrapper.emitted('saved')![0]).toEqual([uploaded])
    expect(fetch).toHaveBeenCalledWith('/api/home-object-definitions/one/descriptive-image',
      expect.objectContaining({ method: 'PUT', body: expect.any(FormData) }))
    expect(wrapper.get('img.descriptive-image').attributes('src')).toBe(uploaded.descriptive_image)
    expect(wrapper.get<HTMLTextAreaElement>('#definition-description').element.value).toBe('Pending description')
    expect(wrapper.findAll('.definition-links a').map(a => a.text())).toEqual([...definition.urls, 'https://example.com/new'])
    expect(wrapper.get<HTMLSelectElement>('#definition-symbol').element.value).toBe('circle')
    wrapper.unmount()
  })

  it('uploads an image, displays a 32px preview and retains pending description edits', async () => {
    const wrapper = createWrapper()
    await wrapper.get('#definition-description').setValue('Draft')
    await wrapper.get('#definition-symbol').setValue('image')
    const file = new File(['image'], 'symbol.png', { type: 'image/png' })
    const input = wrapper.get<HTMLInputElement>('#definition-symbol-upload')
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    const uploaded: HomeObjectDefinition = { ...definition, symbol: { type: 'image', image: '/api/symbol-image' } }
    vi.mocked(fetch).mockResolvedValueOnce(response(uploaded))
    await input.trigger('change')
    await flushPromises()
    expect(vi.mocked(fetch).mock.lastCall![1]!.method).toBe('PUT')
    expect((vi.mocked(fetch).mock.lastCall![1]!.body as FormData).get('image')).toBe(file)
    expect(wrapper.get('img.symbol-preview').attributes('src')).toContain('symbol-image')
    expect(wrapper.get<HTMLTextAreaElement>('#definition-description').element.value).toBe('Draft')
    expect(wrapper.get('img.symbol-preview').classes()).toContain('symbol-preview')
    wrapper.unmount()
  })

  it('shows load errors and prevents duplicate creates or closing while pending', async () => {
    const wrapper = createWrapper()
    await wrapper.setProps({ loadError: 'Offline' })
    await button(wrapper, 'Retry loading definitions').trigger('click')
    expect(wrapper.emitted('reload')).toHaveLength(1)
    await wrapper.setProps({ loadError: '' })
    await button(wrapper, 'Add definition').trigger('click')
    await wrapper.get('#new-definition-name').setValue('New')
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    await wrapper.get('dialog dialog form').trigger('submit')
    await wrapper.get('dialog dialog form').trigger('submit')
    await wrapper.get('dialog').trigger('cancel')
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(fetch).toHaveBeenCalledTimes(1)
    finish(new Response(null, { status: 500 }))
    await flushPromises()
    expect(wrapper.get('dialog dialog [role="alert"]').text()).toContain('HTTP 500')
    wrapper.unmount()
  })
})
