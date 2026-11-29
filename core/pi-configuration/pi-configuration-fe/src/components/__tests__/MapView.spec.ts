import { afterEach, assert, beforeEach, describe, expect, it, vi } from 'vitest'
import { config, flushPromises, mount, shallowMount } from '@vue/test-utils'
import { Circle, Group, Line, Rect, Stage, Text } from 'vue-konva'
import MapView from '../MapView.vue'
import { useTheme } from '@/composables/useTheme'
import ProvisionDeviceDialog from '../ProvisionDeviceDialog.vue'
import PlantTowerViewer from '../PlantTowerViewer.vue'
import DeviceData from '../DeviceData.vue'
import HomeObjectBranch from '../HomeObjectBranch.vue'
import HomeObjectDefinitionsDialog from '../HomeObjectDefinitionsDialog.vue'
import HomeObjectDefinitionPicker from '../HomeObjectDefinitionPicker.vue'
import HomeObjectMapSymbol from '../HomeObjectMapSymbol.vue'
import router from '@/router'

describe('MapView', () => {
  const previousStubs = config.global.stubs
  const objectClickEvent = (id: string) => ({
    target: { id: () => '', getStage: () => ({}), getParent: () => ({ id: () => id }) },
  })
  const objects = [
    {
      id: 'one', name: 'Living Room', location: { x: 100, y: 120, z: 0 },
      tags: ['indoor', 'sensor'], user_data: { model: 'Temperature sensor', notes: '<b>Plain text</b>' },
    },
    {
      id: 'two', name: 'Kitchen', location: { x: 250, y: 300, z: 0 },
      tags: [], user_data: {},
    },
  ]

  beforeEach(async () => {
    await router.replace('/pi-website/')
    config.global.stubs = { ...previousStubs, BButton: false, BFormInput: false, BFormRadio: false,
      HomeObjectBranch: false, HomeObjectMapSymbol: false }
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => ({
      ok: true,
      json: async () => url.endsWith('/groups/') ? []
        : url.endsWith('/home-objects/tags') ? ['indoor', 'sensor'] : structuredClone(objects),
    })))
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
      configurable: true,
      value: function (this: HTMLDialogElement) { this.open = true },
    })
    Object.defineProperty(HTMLDialogElement.prototype, 'close', {
      configurable: true,
      value: function (this: HTMLDialogElement) { this.open = false },
    })
  })

  afterEach(() => {
    config.global.stubs = previousStubs
    vi.restoreAllMocks()
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal')
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'close')
    vi.unstubAllGlobals()
  })

  const previewNode = (x: number, y: number) => ({
    id: () => 'group-preview', x: () => x, y: () => y,
    getStage: () => ({ getPointerPosition: () => null }),
  })
  const startPlacement = async (wrapper: ReturnType<typeof shallowMount>) => {
    await wrapper.findAll('button').find(b => b.text() === 'Create group')!.trigger('click')
    expect(wrapper.get<HTMLDialogElement>('dialog').element.open).toBe(true)
    await wrapper.get('#group-name').setValue('  New room  ')
    await wrapper.get('dialog form').trigger('submit')
    expect(wrapper.get<HTMLDialogElement>('dialog').element.open).toBe(false)
  }

  it('keeps the name in the header, tabs user data and gates device data by the saved exact tag', async () => {
    const tagged = [{ ...objects[0], tags: ['device'] }, { ...objects[1], tags: ['Device', 'devices'] }]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? tagged : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.findAll('[role="tab"]').map(tab => tab.text())).toEqual(['General', 'User Data', 'Device Data'])
    expect(wrapper.get('.object-details-header #object-name-label').text()).toBe('Living Room')
    expect(wrapper.get('.object-details-header [aria-label="Edit name"]').element.tagName).toBe('BUTTON')
    expect(wrapper.get<HTMLElement>('#object-panel-general').element.style.display).not.toBe('none')
    expect(wrapper.get<HTMLElement>('#object-panel-user-data').element.style.display).toBe('none')
    expect(wrapper.findComponent(DeviceData).exists()).toBe(false)
    await wrapper.get('#object-tab-user-data').trigger('click')
    expect(wrapper.get('#object-panel-general').attributes('style')).toContain('display: none')
    expect(wrapper.get<HTMLElement>('#object-panel-user-data').element.style.display).not.toBe('none')
    expect(wrapper.get('#object-value-0').element.tagName).toBe('TEXTAREA')
    await wrapper.get('#object-value-0').setValue('First line\nSecond line')
    await wrapper.get('#object-tab-general').trigger('click')
    await wrapper.get('#object-tab-general').trigger('keydown', { key: 'End' })
    expect(wrapper.get('#object-tab-device-data').attributes('aria-selected')).toBe('true')
    expect(wrapper.findComponent(DeviceData).exists()).toBe(false)
    await wrapper.setProps({ devices: [{
      id: 'sensor', name: 'Sensor', creation_date: '', device_status: {
        case: 'PROVISIONED', home_object_id: 'one', mac_address: 'mac',
      },
    }] })
    expect(wrapper.getComponent(DeviceData).props('homeObject').id).toBe('one')
    expect(wrapper.findAll('button').some(button => button.text() === 'Connect device')).toBe(false)
    await wrapper.get('#object-tab-user-data').trigger('click')
    expect(wrapper.get<HTMLTextAreaElement>('#object-value-0').element.value).toBe('First line\nSecond line')
    stage.vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(wrapper.find('#object-tab-device-data').exists()).toBe(false)
    expect(wrapper.get('#object-tab-general').attributes('aria-selected')).toBe('true')
    await wrapper.get('#object-special-device').setValue(true)
    expect(wrapper.find('#object-tab-device-data').exists()).toBe(false)
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#object-tab-device-data').exists()).toBe(true)
    wrapper.unmount()
  })

  it('requests a name before creating, preserves it on errors and waits for success before closing', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const initialCalls = vi.mocked(fetch).mock.calls.length
    await wrapper.findAll('button').find(button => button.text() === 'Add Home Object')!.trigger('click')
    const modal = wrapper.get<HTMLDialogElement>('[aria-labelledby="create-object-title"]')
    expect(modal.element.open).toBe(true)
    expect(fetch).toHaveBeenCalledTimes(initialCalls)
    await modal.get('form').trigger('submit')
    expect(modal.get('[role="alert"]').text()).toContain('Enter a home object name')
    expect(fetch).toHaveBeenCalledTimes(initialCalls)
    await modal.get('#new-object-name').setValue('  New planter  ')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({
      detail: 'Home object name already exists: New planter',
    }), { status: 422, headers: { 'Content-Type': 'application/json' } }))
    await modal.get('form').trigger('submit')
    await flushPromises()
    expect(modal.element.open).toBe(true)
    expect(modal.get('[role="alert"]').text()).toContain('name already exists')
    expect(modal.get<HTMLInputElement>('#new-object-name').element.value).toBe('  New planter  ')
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await modal.get('form').trigger('submit')
    await modal.get('form').trigger('submit')
    await modal.trigger('cancel')
    expect(modal.element.open).toBe(true)
    expect(modal.get('button[type="button"]').attributes('disabled')).toBeDefined()
    expect(fetch).toHaveBeenCalledTimes(initialCalls + 2)
    finish(new Response('null'))
    await flushPromises()
    expect(modal.element.open).toBe(false)
    const call = vi.mocked(fetch).mock.lastCall!
    expect(JSON.parse(call[1]!.body as string).name).toBe('New planter')
    expect(wrapper.findAllComponents(Group).some(group =>
      group.findComponent(Text).props('config')?.text === 'New planter')).toBe(true)
    wrapper.unmount()
  })

  it('confirms deletion, protects selection, retains drafts on failure and handles a 204 without reading JSON', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('#object-tag-0').setValue('Unsaved')
    expect(wrapper.get('.object-details-header').text()).toContain('Delete')
    const openDelete = () => wrapper.findAll('button').find(button => button.text() === 'Delete')!.trigger('click')
    await openDelete()
    const modal = () => wrapper.get<HTMLDialogElement>('dialog.delete-object-dialog')
    expect(modal().element.open).toBe(true)
    stage.vm.$emit('click', objectClickEvent('two'))
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    await modal().trigger('cancel')
    expect(wrapper.find('dialog.delete-object-dialog').exists()).toBe(false)
    expect(fetch).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: 'DELETE' }))
    await openDelete()
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await modal().get('form').trigger('submit')
    await flushPromises()
    expect(modal().get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLInputElement>('#object-tag-0').element.value).toBe('Unsaved')
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await modal().get('form').trigger('submit')
    await modal().get('form').trigger('submit')
    await modal().trigger('cancel')
    expect(modal().element.open).toBe(true)
    expect(modal().get('button[type="button"]').attributes('disabled')).toBeDefined()
    finish(new Response(null, { status: 204 }))
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/one', { method: 'DELETE' })
    expect(vi.mocked(fetch).mock.calls.filter(([, options]) => options?.method === 'DELETE')).toHaveLength(2)
    expect(wrapper.find('aside.object-details').exists()).toBe(false)
    expect(wrapper.find('dialog.delete-object-dialog').exists()).toBe(false)
    expect(wrapper.emitted('home-object-deleted')).toEqual([[['one']]])
    expect(wrapper.findAllComponents(Group).some(group => group.props('config')?.id === 'one')).toBe(false)
    wrapper.unmount()
  })

  it('does not offer connection or data when device status is loading or unavailable', async () => {
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? [{ ...objects[0], tags: ['device'] }] : [],
    )))
    const wrapper = shallowMount(MapView, {
      props: { devicesLoading: true }, global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('#object-tab-device-data').trigger('click')
    expect(wrapper.text()).toContain('Loading device status')
    expect(wrapper.findComponent(DeviceData).exists()).toBe(false)
    expect(wrapper.findAll('button').some(button => button.text() === 'Connect device')).toBe(false)
    await wrapper.setProps({ devicesLoading: false, devicesError: 'Device status unavailable' })
    expect(wrapper.get('#object-panel-device-data [role="alert"]').text()).toBe('Device status unavailable')
    expect(wrapper.findAll('button').some(button => button.text() === 'Connect device')).toBe(false)
    await wrapper.setProps({ devicesError: '' })
    expect(wrapper.findAll('button').some(button => button.text() === 'Connect device')).toBe(true)
    expect(wrapper.findComponent(DeviceData).exists()).toBe(false)
    wrapper.unmount()
  })

  it('removes nested and shared descendants from the map and notifies device lists of all deleted IDs', async () => {
    const composed = [
      { ...objects[0]!, child_home_objects: ['child'] },
      { ...objects[1]!, child_home_objects: ['child', 'kept'] },
      { ...objects[1], id: 'child', child_home_objects: ['grandchild'] },
      { ...objects[1], id: 'grandchild' },
      { ...objects[1], id: 'kept' },
    ]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? composed : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(wrapper.findAllComponents(Group).map(group => group.props('config')?.id)).toContain('one')
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('.object-details-header').findAll('button').find(button => button.text() === 'Delete')!.trigger('click')
    const modal = wrapper.get('dialog.delete-object-dialog')
    expect(modal.text()).toContain('all child home objects at every level')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 204 }))
    await modal.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('home-object-deleted')).toEqual([[['one', 'child', 'grandchild']]])
    expect(wrapper.findAllComponents(Group).map(group => group.props('config')?.id)).toEqual(['two'])
    wrapper.unmount()
  })

  it('uses mutually exclusive radios for special tags, including none, and saves ordinary tags', async () => {
    const tagged = [
      { ...objects[0], tags: ['device', 'plant tower', 'indoor'] },
      { ...objects[1], tags: ['plant'] },
    ]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? tagged
        : String(url).endsWith('/home-objects/tags') ? ['device', 'plant tower', 'plant', 'indoor'] : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.get<HTMLInputElement>('#object-special-device').element.checked).toBe(true)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant-tower').element.checked).toBe(false)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant').element.checked).toBe(false)
    expect(wrapper.findAll('.tag-row input').map(input => (input.element as HTMLInputElement).value)).toEqual(['indoor'])
    expect(wrapper.findAll('datalist option').map(option => option.attributes('value'))).toEqual(['indoor'])
    await wrapper.get('#object-special-plant-tower').setValue(true)
    expect(wrapper.get<HTMLInputElement>('#object-special-device').element.checked).toBe(false)
    await wrapper.get('#object-special-plant').setValue(true)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant-tower').element.checked).toBe(false)
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/one/update', expect.objectContaining({
      body: JSON.stringify({ tags: ['indoor', 'plant'],
        user_data: { model: 'Temperature sensor', notes: '<b>Plain text</b>' } }),
    }))
    stage.vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(wrapper.get<HTMLInputElement>('#object-special-device').element.checked).toBe(false)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant-tower').element.checked).toBe(false)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant').element.checked).toBe(true)
    await wrapper.findAll('button').find(button => button.text() === 'Add tag')!.trigger('click')
    await wrapper.get('#object-tag-0').setValue('device')
    await flushPromises()
    expect(wrapper.findAll('.tag-row')).toHaveLength(0)
    expect(wrapper.get<HTMLInputElement>('#object-special-device').element.checked).toBe(true)
    expect(wrapper.get<HTMLInputElement>('#object-special-plant').element.checked).toBe(false)
    await wrapper.get('#object-special-none').setValue(true)
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/two/update', expect.objectContaining({
      body: JSON.stringify({ tags: [], user_data: {} }),
    }))
    expect(wrapper.get<HTMLInputElement>('#object-special-none').element.checked).toBe(true)
    wrapper.unmount()
  })

  it('loads all definitions on page load and opens the manager without reloading', async () => {
    const definitions = [{ id: 'definition', name: 'Planter', description: null,
      descriptive_image: null, urls: [], symbol: null }]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-object-definitions/') ? definitions : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(fetch).toHaveBeenCalledWith('/api/home-object-definitions/')
    await wrapper.findAll('button').find(button => button.text() === 'View definitions')!.trigger('click')
    await flushPromises()
    const modal = wrapper.findComponent(HomeObjectDefinitionsDialog)
    expect(modal.props('definitions')).toEqual(definitions)
    expect(fetch).toHaveBeenCalledTimes(3)
    modal.vm.$emit('saved', { ...definitions[0], name: 'Renamed' })
    await flushPromises()
    expect(modal.props('definitions')[0]?.name).toBe('Renamed')
    modal.vm.$emit('close')
    await flushPromises()
    expect(wrapper.findComponent(HomeObjectDefinitionsDialog).exists()).toBe(false)
    wrapper.unmount()
  })

  it('associates definitions through the API, displays details and opens a query-backed editor', async () => {
    const definition = { id: 'def', name: 'Herb tower', description: 'Garden',
      descriptive_image: 'https://example.com/tower.png', urls: ['https://example.com/manual'], symbol: null }
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-object-definitions/') ? [definition]
        : String(url).endsWith('/home-objects/') ? objects : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Unsaved name')
    await wrapper.findAll('button').find(button => button.text() === 'Associate Definition')!.trigger('click')
    const picker = wrapper.findComponent(HomeObjectDefinitionPicker)
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 422 }))
    picker.vm.$emit('confirm', 'def')
    await flushPromises()
    expect(picker.props('error')).toContain('HTTP 422')
    expect(wrapper.find('.associated-definition').exists()).toBe(false)
    picker.vm.$emit('confirm', 'def')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/one/update', expect.objectContaining({
      body: JSON.stringify({ definition_id: 'def' }),
    }))
    expect(wrapper.findComponent(HomeObjectDefinitionPicker).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Associate Definition')
    await wrapper.findAll('button').find(button => button.text() === 'Change Definition')!.trigger('click')
    expect(wrapper.findComponent(HomeObjectDefinitionPicker).props('definitionId')).toBe('def')
    wrapper.findComponent(HomeObjectDefinitionPicker).vm.$emit('close')
    await flushPromises()
    expect(wrapper.get('.associated-definition').text()).toContain('Herb tower')
    expect(wrapper.get('.associated-definition img').attributes('src')).toBe(definition.descriptive_image)
    expect(wrapper.get('.associated-definition li a').attributes('href')).toBe(definition.urls[0])
    expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Unsaved name')
    await wrapper.get('.associated-definition p a').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ 'show-definitions': 'true', definition: 'def' })
    expect(wrapper.findComponent(HomeObjectDefinitionsDialog).props('definitionId')).toBe('def')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Unsaved name')
    wrapper.findComponent(HomeObjectDefinitionsDialog).vm.$emit('close')
    await flushPromises()
    expect(router.currentRoute.value.query.definition).toBeUndefined()
    wrapper.unmount()
  })

  it('opens a definition directly from query parameters and preserves unrelated parameters on close', async () => {
    await router.replace('/pi-website/?show-definitions=true&definition=def&other=value')
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const editor = wrapper.findComponent(HomeObjectDefinitionsDialog)
    expect(editor.props('definitionId')).toBe('def')
    editor.vm.$emit('close')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ other: 'value' })
    wrapper.unmount()
  })

  it('renders associated definition symbols and updates them after editing the definition', async () => {
    const definition = { id: 'def', name: 'Planter', description: null, urls: [], descriptive_image: null,
      symbol: { type: 'square', color: '#80016372' } }
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-object-definitions/') ? [definition]
        : String(url).endsWith('/home-objects/') ? [{ ...objects[0], definition_id: 'def' }, objects[1]] : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const groups = wrapper.findAllComponents(Group)
    expect(groups[0]!.getComponent(HomeObjectMapSymbol).props('symbol')).toEqual(definition.symbol)
    expect(groups[0]!.getComponent(Rect).props('config')).toMatchObject({ fill: '#01637280' })
    expect(groups[1]!.getComponent(Circle).props('config')).toMatchObject({ fill: 'blue' })
    await wrapper.findAll('button').find(button => button.text() === 'View definitions')!.trigger('click')
    await flushPromises()
    wrapper.findComponent(HomeObjectDefinitionsDialog).vm.$emit('saved', {
      ...definition, symbol: { type: 'star', color: '#FF7828A8' },
    })
    await flushPromises()
    expect(groups[0]!.getComponent(HomeObjectMapSymbol).props('symbol')).toEqual({ type: 'star', color: '#FF7828A8' })
    wrapper.unmount()
  })

  it('renders only roots, excluding shared and nested children regardless of response order', async () => {
    const records = [
      { ...objects[1], id: 'leaf' },
      { ...objects[1], id: 'child', child_home_objects: ['leaf'] },
      { ...objects[0], child_home_objects: ['child'] },
      { ...objects[1], child_home_objects: ['child'] },
    ]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? records : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(wrapper.findAllComponents(Group).map(group => group.props('config')?.id)).toEqual(['one', 'two'])
    expect(wrapper.findAllComponents(Group).every(group => group.findComponent(Circle).exists())).toBe(true)
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('child'))
    await flushPromises()
    expect(wrapper.find('aside.object-details').exists()).toBe(false)
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    wrapper.unmount()
  })

  it('hides newly linked children when refreshing after tower edits', async () => {
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? [{ ...objects[0], tags: ['plant tower'] }, objects[1]] : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.findAll('button').find(item => item.text() === 'View plant tower')!.trigger('click')
    const viewer = wrapper.findComponent(PlantTowerViewer)
    viewer.vm.$emit('updated')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify([
      { ...objects[0], tags: ['plant tower'], child_home_objects: ['two'] }, objects[1],
    ])))
    viewer.vm.$emit('close')
    await flushPromises()
    expect(wrapper.findAllComponents(Group).map(group => group.props('config')?.id)).toEqual(['one'])
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    wrapper.unmount()
  })

  it('shows the tower action only for an exact saved plant tower tag and preserves detail drafts', async () => {
    const tagged = [{ ...objects[0], tags: ['plant tower'] }, { ...objects[1], tags: ['Plant tower', 'plant towers'] }]
    vi.mocked(fetch).mockImplementation(async (url) => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? tagged : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(wrapper.text()).not.toContain('View plant tower')
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Unsaved tower name')
    await wrapper.findAll('button').find(item => item.text() === 'View plant tower')!.trigger('click')
    const viewer = wrapper.findComponent(PlantTowerViewer)
    expect(viewer.props('homeObject')).toEqual(tagged[0])
    stage.vm.$emit('click', objectClickEvent('two'))
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(viewer.props('homeObject')?.id).toBe('one')
    viewer.vm.$emit('close')
    await flushPromises()
    expect(wrapper.findComponent(PlantTowerViewer).exists()).toBe(false)
    expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Unsaved tower name')
    wrapper.unmount()
  })

  it('refreshes map home objects after tower edits and reports refresh failures', async () => {
    vi.mocked(fetch).mockImplementation(async (url) => new Response(JSON.stringify(
      String(url).endsWith('/home-objects/') ? [{ ...objects[0], tags: ['plant tower'] }] : [],
    )))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.findAll('button').find(item => item.text() === 'View plant tower')!.trigger('click')
    const viewer = wrapper.findComponent(PlantTowerViewer)
    viewer.vm.$emit('updated')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 503 }))
    viewer.vm.$emit('close')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 503')
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/', { method: 'GET' })
    wrapper.unmount()
  })

  it('follows the cursor and creates a 10-foot group in map coordinates only when clicked', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const stageNode = { x: () => 200, y: () => -100 }
    Object.assign(stageNode, { getStage: () => stageNode })
    stage.vm.$emit('dragend', { target: stageNode })
    await wrapper.get('[aria-label="Zoom in"]').trigger('click')
    await startPlacement(wrapper)
    const config = stage.props('config')!
    assert(config.x !== undefined && config.y !== undefined && config.scaleX !== undefined && config.scaleY !== undefined)
    expect(wrapper.findComponent(Rect).props('config')).toMatchObject({
      id: 'group-preview', width: 10, height: 10, listening: false,
    })
    expect(wrapper.findComponent(Rect).props('config')?.x).toBeCloseTo((500 - config.x) / config.scaleX - 5)
    expect(wrapper.findComponent(Rect).props('config')?.y).toBeCloseTo((400 - config.y) / config.scaleY - 5)
    window.dispatchEvent(new MouseEvent('pointermove', {
      clientX: (-12.5 + 5) * config.scaleX + config.x,
      clientY: (45 + 5) * config.scaleY + config.y,
    }))
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(3)
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.findComponent(Rect).props('config')?.x).toBeCloseTo(-12.5)
    expect(wrapper.findComponent(Rect).props('config')?.y).toBeCloseTo(45)
    expect(stage.props('config')?.draggable).toBe(false)
    stage.vm.$emit('click', { target: previewNode(0, 0) })
    await flushPromises()
    const [url, request] = vi.mocked(fetch).mock.calls[3]!
    expect(url).toMatch(/^\/api\/groups\/[0-9a-f-]{36}$/)
    expect(request?.method).toBe('POST')
    expect(JSON.parse(request!.body as string)).toEqual({
      name: 'New room',
      points: [
        { x: -12.5, y: expect.closeTo(45), z: 0 }, { x: -2.5, y: expect.closeTo(45), z: 0 },
        { x: -2.5, y: expect.closeTo(55), z: 0 }, { x: -12.5, y: expect.closeTo(55), z: 0 },
      ],
    })
    expect(wrapper.findComponent(Rect).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Group created.')
    const polygon = wrapper.findAllComponents(Line).find(line => line.props('config')?.closed)
    expect(polygon?.props('config')?.points).toEqual([
      -12.5, expect.closeTo(45), -2.5, expect.closeTo(45),
      -2.5, expect.closeTo(55), -12.5, expect.closeTo(55),
    ])
    wrapper.unmount()
  })

  it('keeps the preview on failure, retries by tap, and blocks duplicate saves and cancellation', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    await startPlacement(wrapper)
    const stage = wrapper.findComponent(Stage)
    const target = previewNode(495, 395)
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    stage.vm.$emit('tap', { target })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.findComponent(Rect).exists()).toBe(true)
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    stage.vm.$emit('tap', { target })
    stage.vm.$emit('click', { target })
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(5)
    expect(wrapper.findComponent(Rect).props('config')?.listening).toBe(false)
    expect(wrapper.findAll('button').find(b => b.text() === 'Cancel placement')!.attributes('disabled')).toBeDefined()
    expect(vi.mocked(fetch).mock.calls[3]![0]).toBe(vi.mocked(fetch).mock.calls[4]![0])
    finish(new Response(null, { status: 200 }))
    await flushPromises()
    expect(wrapper.findComponent(Rect).exists()).toBe(false)
    wrapper.unmount()
  })

  it('starts under the cursor and uses the map click position for placement', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    vi.spyOn(wrapper.get('.map-container').element, 'getBoundingClientRect').mockReturnValue({
      left: 100, top: 50, x: 100, y: 50, width: 1000, height: 800,
      right: 1100, bottom: 850, toJSON: () => ({}),
    })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 320, clientY: 270 }))
    await startPlacement(wrapper)
    await flushPromises()
    expect(wrapper.findComponent(Rect).props('config')).toMatchObject({ x: -19, y: -14 })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 420, clientY: 370 }))
    await flushPromises()
    expect(wrapper.findComponent(Rect).props('config')).toMatchObject({ x: -14, y: -9 })
    expect(fetch).toHaveBeenCalledTimes(3)
    const target = { getStage: () => ({ getPointerPosition: () => ({ x: 400, y: 300 }) }) }
    wrapper.findComponent(Stage).vm.$emit('tap', { target })
    await flushPromises()
    const payload = JSON.parse(vi.mocked(fetch).mock.calls[3]![1]!.body as string)
    expect(payload.points[0]).toEqual({ x: -10, y: -10, z: 0 })
    wrapper.unmount()
  })

  it('validates a group name and cancels naming or placement without a write', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === 'Create group')!.trigger('click')
    await wrapper.get('#group-name').setValue('   ')
    await wrapper.get('dialog form').trigger('submit')
    expect(wrapper.get('dialog [role="alert"]').text()).toContain('group name')
    expect(wrapper.findComponent(Rect).exists()).toBe(false)
    await wrapper.get('dialog button[type="button"]').trigger('click')
    expect(wrapper.get<HTMLDialogElement>('dialog').element.open).toBe(false)
    await startPlacement(wrapper)
    await wrapper.findAll('button').find(b => b.text() === 'Cancel placement')!.trigger('click')
    expect(wrapper.findComponent(Rect).exists()).toBe(false)
    await startPlacement(wrapper)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(wrapper.findComponent(Rect).exists()).toBe(false)
    expect(fetch).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('loads persisted groups and surfaces group-load failures', async () => {
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true, json: async () => structuredClone(objects),
    } as Response).mockResolvedValueOnce({
      ok: true, json: async () => [{
        id: 'room', name: 'Room', creation_date: '2026-11-07',
        points: [{ x: 0, y: 0, z: 0 }, { x: 10, y: 10, z: 0 }],
      }],
    } as Response)
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(wrapper.findAllComponents(Line).some(line =>
      line.props('config')?.closed && line.props('config')?.points.join(',') === '0,0,10,10'
    )).toBe(true)
    wrapper.unmount()
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true, json: async () => structuredClone(objects),
    } as Response).mockRejectedValueOnce(new Error('Groups unavailable'))
    const failed = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(failed.get('[role="alert"]').text()).toBe('Groups unavailable')
    failed.unmount()
  })

  it('opens provisioning for the selected home object, preserves edits on cancel, and relays success', async () => {
      vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
        String(url).endsWith('/home-objects/') ? [{ ...objects[0], tags: ['device'] }, objects[1]] : [],
      )))
      const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
      await flushPromises()
      wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
      await flushPromises()
      await wrapper.get('[aria-label="Edit name"]').trigger('click')
      await wrapper.get('#object-name').setValue('Unsaved edit')
      expect(wrapper.findAll('button').some(button => button.text() === 'Connect device')).toBe(false)
      await wrapper.get('#object-tab-device-data').trigger('click')
      await wrapper.findAll('button').find(button => button.text() === 'Connect device')!.trigger('click')
      const modal = wrapper.getComponent(ProvisionDeviceDialog)
      expect(modal.props('homeObject').id).toBe('one')
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('two'))
      await flushPromises()
      expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Unsaved edit')
      modal.vm.$emit('close')
      await flushPromises()
      expect(wrapper.findComponent(ProvisionDeviceDialog).exists()).toBe(false)
      expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Unsaved edit')
      await wrapper.findAll('button').find(button => button.text() === 'Connect device')!.trigger('click')
      const device = {
        id: 'sensor', name: 'Sensor', creation_date: '2026-01-01',
        device_status: { case: 'PROVISIONED', mac_address: 'mac', home_object_id: 'one' },
      }
      wrapper.getComponent(ProvisionDeviceDialog).vm.$emit('provisioned', device)
      wrapper.getComponent(ProvisionDeviceDialog).vm.$emit('close')
      await flushPromises()
      expect(wrapper.emitted('device-provisioned')).toEqual([[device]])
      expect(wrapper.get('[role="status"]').text()).toContain('Sensor connected')
      wrapper.unmount()
  })

    it('selects a group, drags corners and edges, and persists only its updated points', async () => {
      const points = [
        { x: 100, y: 100, z: 1 }, { x: 200, y: 100, z: 2 },
        { x: 200, y: 200, z: 3 }, { x: 100, y: 200, z: 4 },
      ]
      vi.mocked(fetch).mockImplementation(async (url) => ({
        ok: true, json: async () => String(url).endsWith('/groups/')
          ? [{ id: 'test', name: 'Group', points, creation_date: '2026-11-07' }]
          : structuredClone(objects),
      } as Response))
      const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
      await flushPromises()
      const stage = wrapper.findComponent(Stage)
      stage.vm.$emit('click', { target: {
        id: () => 'map-group-test', getStage: () => ({}),
      } })
      await flushPromises()
      expect(wrapper.get('[role="dialog"]').text()).toContain('Group details')
      expect(wrapper.get('[role="dialog"]').text()).toContain('Drag a corner or edge')
      expect(wrapper.find('#object-name').exists()).toBe(false)
      const corner = () => wrapper.findAllComponents(Circle).find(c => c.props('config')?.id === 'group-corner-0')!
      expect(corner().props('config')).toMatchObject({ x: 100, y: 100, draggable: true })
      const node = { id: () => 'group-corner-0', x: () => 100, y: () => 100, getStage: () => ({}) }
      stage.vm.$emit('dragstart', { target: node })
      node.x = () => 80
      node.y = () => 90
      stage.vm.$emit('dragmove', { target: node })
      await flushPromises()
      expect(corner().props('config')).toMatchObject({ x: 80, y: 90 })
      expect(fetch).toHaveBeenCalledTimes(3)
      stage.vm.$emit('dragend', { target: node })
      await flushPromises()
      const afterCorner = [{ x: 80, y: 90, z: 1 }, ...points.slice(1)]
      expect(fetch).toHaveBeenLastCalledWith('/api/groups/test/update', expect.objectContaining({
        body: JSON.stringify({ points: afterCorner }),
      }))
      const edge = { id: () => 'group-edge-3', x: () => 90, y: () => 145, getStage: () => ({}) }
      stage.vm.$emit('dragstart', { target: edge })
      edge.x = () => 110
      edge.y = () => 175
      stage.vm.$emit('dragend', { target: edge })
      await flushPromises()
      expect(fetch).toHaveBeenLastCalledWith('/api/groups/test/update', expect.objectContaining({
        body: JSON.stringify({ points: [
          { x: 100, y: 120, z: 1 }, points[1], points[2], { x: 120, y: 230, z: 4 },
        ] }),
      }))
      expect(wrapper.text()).not.toContain('Group boundaries saved.')
      await wrapper.get('[aria-label="Close group details"]').trigger('click')
      expect(corner()).toBeUndefined()
      wrapper.unmount()
    })

    it('locks group selection while saving and restores boundaries on a failed save', async () => {
      const points = [{ x: 0, y: 0, z: 0 }, { x: 100, y: 0, z: 0 }, { x: 0, y: 100, z: 0 }]
      vi.mocked(fetch).mockImplementation(async (url) => ({
        ok: true, json: async () => String(url).endsWith('/groups/')
          ? [{ id: 'test', name: 'Group', points, creation_date: '2026-11-07' }]
          : structuredClone(objects),
      } as Response))
      const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
      await flushPromises()
      const stage = wrapper.findComponent(Stage)
      stage.vm.$emit('tap', { target: { id: () => 'map-group-test', getStage: () => ({}) } })
      await flushPromises()
      const node = { id: () => 'group-corner-0', x: () => 0, y: () => 0, getStage: () => ({}) }
      stage.vm.$emit('dragstart', { target: node })
      node.x = () => 25
      let finish!: (response: Response) => void
      vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
      stage.vm.$emit('dragend', { target: node })
      await flushPromises()
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      stage.vm.$emit('click', objectClickEvent('one'))
      await flushPromises()
      expect(wrapper.text()).toContain('Saving...')
      expect(wrapper.get('[role="dialog"]').text()).toContain('Group details')
      finish(new Response(null, { status: 500 }))
      await flushPromises()
      expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
      expect(wrapper.findAllComponents(Circle).find(c => c.props('config')?.id === node.id())!.props('config')).toMatchObject({ x: 0, y: 0 })
      stage.vm.$emit('click', objectClickEvent('one'))
      await flushPromises()
      expect(wrapper.find('[role="dialog"]').exists()).toBe(true)
      expect(wrapper.findAllComponents(Circle).some(c => c.props('config')?.id === node.id())).toBe(false)
      wrapper.unmount()
    })
  it('nests contained home objects and keeps children with outside parents at the root', async () => {
    const records = [
      { ...objects[0], id: 'leaf', name: 'Plant' },
      { ...objects[0], id: 'child', name: 'Tier', child_home_objects: ['leaf'] },
      { ...objects[0], id: 'parent', name: 'Tower', child_home_objects: ['child', 'outside'] },
      { ...objects[0], id: 'shared', name: 'Shared parent', child_home_objects: ['child'] },
      { ...objects[0], id: 'orphan', name: 'Inside child' },
      { ...objects[1], id: 'outside', name: 'Outside', child_home_objects: ['orphan'] },
    ]
    vi.mocked(fetch).mockImplementation(async url => new Response(JSON.stringify(
      String(url).endsWith('/groups/') ? [{
        id: 'test', name: 'Group', points: [
          { x: 100, y: 100, z: 0 }, { x: 200, y: 100, z: 0 },
          { x: 200, y: 200, z: 0 }, { x: 100, y: 200, z: 0 },
        ],
      }] : records,
    )))
    const wrapper = mount(MapView, { global: {
      renderStubDefaultSlot: true,
      stubs: { Stage: true, Layer: true, Group: true, Circle: true, Text: true, Rect: true, Line: true,
        HomeObjectBranch },
    } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', {
      target: { id: () => 'map-group-test', getStage: () => ({}) },
    })
    await flushPromises()
    const details = wrapper.get('aside.object-details')
    expect(details.findAll('ul > li > span').map(span => span.text())).toEqual([
      'Tower', 'Tier', 'Plant', 'Shared parent', 'Tier', 'Plant', 'Inside child',
    ])
    expect(details.findAll('ul > li[data-home-object-id="parent"] > ul > li[data-home-object-id="child"] > ul > li[data-home-object-id="leaf"]')).toHaveLength(1)
    expect(details.findAll('li[data-home-object-id="child"]')).toHaveLength(2)
    expect(details.find('li[data-home-object-id="outside"]').exists()).toBe(false)
    expect(details.get('li[data-home-object-id="orphan"]').element.parentElement?.parentElement?.tagName).toBe('ASIDE')
    wrapper.unmount()
  })

  it('lists contained objects and rejects a self-intersecting corner drop without saving', async () => {
    vi.mocked(fetch).mockImplementation(async (url) => ({
      ok: true, json: async () => String(url).endsWith('/groups/')
        ? [{
          id: 'test', name: 'Group', creation_date: '2026-11-07',
          points: [{ x: 100, y: 100, z: 0 }, { x: 200, y: 100, z: 0 },
            { x: 200, y: 200, z: 0 }, { x: 100, y: 200, z: 0 }],
        }] : structuredClone(objects),
    } as Response))
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', { target: { id: () => 'map-group-test', getStage: () => ({}) } })
    await flushPromises()
    const details = wrapper.get('[role="dialog"]')
    expect(details.findAll('li').map(item => item.text())).toEqual(['Living Room'])
    const node = { id: () => 'group-corner-0', x: () => 100, y: () => 100, getStage: () => ({}) }
    stage.vm.$emit('dragstart', { target: node })
    node.x = () => 250
    node.y = () => 150
    stage.vm.$emit('dragend', { target: node })
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(3)
    expect(details.get('[role="alert"]').text()).toContain('self-intersect')
    expect(wrapper.findAllComponents(Circle).find(c => c.props('config')?.id === node.id())!.props('config')).toMatchObject({ x: 100, y: 100 })
    expect(details.findAll('li').map(item => item.text())).toEqual(['Living Room'])
    wrapper.unmount()
  })

  it('loads tags once per opening, not on adding or focusing, and still saves custom tags', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'Add tag')!.trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/tags')
    expect(wrapper.get('#object-tag-0').attributes('list')).toBe('existing-home-object-tags')
    expect(wrapper.findAll('datalist option').map(option => option.attributes('value'))).toEqual(['indoor', 'sensor'])
    await wrapper.get('#object-tag-0').setValue('sensor')
    await wrapper.findAll('button').find(button => button.text() === 'Add tag')!.trigger('click')
    await flushPromises()
    await wrapper.get('#object-tag-1').setValue('My custom tag')
    await wrapper.get('#object-tag-0').trigger('focus')
    expect(fetch).toHaveBeenCalledTimes(4)
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/two/update', expect.objectContaining({
      body: JSON.stringify({ tags: ['sensor', 'My custom tag'], user_data: {} }),
    }))
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('[aria-label="Close object details"]').trigger('click')
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Unable to load tags (HTTP 500)')
    expect(wrapper.get<HTMLInputElement>('#object-tag-1').element.value).toBe('My custom tag')
    await wrapper.get('#object-tag-0').trigger('focus')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    await wrapper.get('[aria-label="Close object details"]').trigger('click')
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('renders each name above its circle in the same draggable group', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()

    const groups = wrapper.findAllComponents(Group)
    expect(groups).toHaveLength(objects.length)
    groups.forEach((group, index) => {
      const object = objects[index]!
      expect(group.props('config')).toMatchObject({
        id: object.id,
        x: object.location.x,
        y: object.location.y,
        draggable: true,
      })
      const label = group.findComponent(Text).props('config')
      const circle = group.findComponent(Circle).props('config')
      assert(label)
      assert(circle)
      expect(label).toMatchObject({
        text: object.name,
        align: 'center',
        verticalAlign: 'bottom',
      })
      expect(label.x + label.width * label.scaleX / 2).toBe(circle.x)
      expect(label.y + label.height * label.scaleY).toBeLessThan(circle.y - circle.radius)
    })

    wrapper.unmount()
  })

  it('keeps map text pixel-sized and unspaced at different zoom levels', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    for (let zoom = 0; zoom < 3; zoom++) {
      const scale = stage.props('config')!.scaleX
      assert(scale !== undefined)
      const label = wrapper.findComponent(Group).findComponent(Text).props('config')!
      expect(label.fontSize).toBe(14)
      expect(label.fontFamily).toBe('Arial, sans-serif')
      expect(label.letterSpacing).toBe(0)
      expect(label.scaleX * scale).toBeCloseTo(1)
      expect(label.scaleY * scale).toBeCloseTo(1)
      const origin = wrapper.findAllComponents(Text).find(text => text.props('config')?.text === '(0,0)')!.props('config')!
      expect(origin.fontSize).toBe(12)
      expect(origin.scaleX * scale).toBeCloseTo(1)
      await wrapper.get('[aria-label="Zoom in"]').trigger('click')
    }
    wrapper.unmount()
  })

  it('selects by click or tap, displays HTML details, and moves the selection box', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()

    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(wrapper.findComponent(Rect).exists()).toBe(false)

    const groups = wrapper.findAllComponents(Group)
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()

    expect(groups[0]!.findComponent(Rect).props('config')).toMatchObject({
      x: -0.7, y: -0.7, width: 1.4, height: 1.4,
      stroke: 'black', strokeWidth: 1, listening: false,
    })
    const details = wrapper.get('[role="dialog"]')
    expect(details.element.tagName).toBe('ASIDE')
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    expect(wrapper.get<HTMLInputElement>('#object-tag-0').element.value).toBe('indoor')
    expect(wrapper.get<HTMLInputElement>('#object-tag-1').element.value).toBe('sensor')
    expect(wrapper.get<HTMLInputElement>('#object-key-0').element.value).toBe('model')
    expect(wrapper.get<HTMLInputElement>('#object-value-0').element.value).toBe('Temperature sensor')
    expect(wrapper.get<HTMLInputElement>('#object-value-1').element.value).toBe('<b>Plain text</b>')
    expect(details.find('b').exists()).toBe(false)

    wrapper.findComponent(Stage).vm.$emit('tap', objectClickEvent('two'))
    await flushPromises()

    expect(groups[0]!.findComponent(Rect).exists()).toBe(false)
    expect(groups[1]!.findComponent(Rect).exists()).toBe(true)
    expect(wrapper.findAllComponents(Rect)).toHaveLength(1)
    expect(wrapper.get('#object-name-label').text()).toBe('Kitchen')
    expect(details.text()).toContain('No tags.')
    expect(details.text()).toContain('No user data.')
    expect(details.text()).not.toContain('Living Room')

    wrapper.unmount()
  })

  it('edits names on demand, updates only the name and preserves drafts on failure or cancel', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.find('#object-name').exists()).toBe(false)
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    expect(wrapper.text()).not.toContain('Home object details')
    await wrapper.get('#object-tag-0').setValue('Unsaved tag')
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('  ')
    await wrapper.get('.object-name-editor').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('empty')
    expect(fetch).toHaveBeenCalledTimes(4)
    await wrapper.get('#object-name').setValue('  New name  ')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('.object-name-editor').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('  New name  ')
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('Living Room')
    let finish!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await wrapper.get('.object-name-editor').trigger('submit')
    await wrapper.get('.object-name-editor').trigger('submit')
    stage.vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(6)
    finish(new Response(null, { status: 200 }))
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/one/update',
      expect.objectContaining({ body: JSON.stringify({ name: 'New name' }) }))
    expect(wrapper.get('#object-name-label').text()).toBe('New name')
    expect(wrapper.find('#object-name').exists()).toBe(false)
    expect(wrapper.get<HTMLInputElement>('#object-tag-0').element.value).toBe('Unsaved tag')
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('New name')
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Discard me')
    await wrapper.findAll('button').find(button => button.text() === 'Cancel')!.trigger('click')
    expect(wrapper.get('#object-name-label').text()).toBe('New name')
    wrapper.unmount()
  })

  it('does not open definitions when the boolean query flag is false', async () => {
    await router.replace('/pi-website/?show-definitions=false&definition=def')
    const wrapper = shallowMount(MapView)
    await flushPromises()
    expect(wrapper.findComponent(HomeObjectDefinitionsDialog).exists()).toBe(false)
    wrapper.unmount()
  })

  it('saves tags and key/value rows separately from name without changing location or orientation', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()

    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Updated room')
    await wrapper.get('#object-tag-0').setValue('outside')
    await wrapper.get('[aria-label="Remove tag 2"]').trigger('click')
    await wrapper.findAll('button').find(button => button.text() === 'Add tag')!.trigger('click')
    await wrapper.get('#object-tag-1').setValue('new tag')
    await wrapper.get('#object-key-0').setValue('type')
    await wrapper.get('#object-value-0').setValue('Updated sensor')
    await wrapper.get('[aria-label="Remove user data 2"]').trigger('click')
    await wrapper.findAll('button').find(button => button.text() === 'Add user data')!.trigger('click')
    await wrapper.get('#object-key-1').setValue('new key')
    await wrapper.get('#object-value-1').setValue('new value')
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('Living Room')

    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()

    expect(fetch).toHaveBeenLastCalledWith('/api/home-objects/one/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tags: ['outside', 'new tag'],
        user_data: { type: 'Updated sensor', 'new key': 'new value' },
      }),
    })
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('Living Room')
    expect(wrapper.get('[role="status"]').text()).toBe('Saved.')

    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')
    wrapper.unmount()
  })

  it('sends empty collections when all tags and user data are removed', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    for (let index = 0; index < 2; index++) {
      await wrapper.get('[aria-label="Remove tag 1"]').trigger('click')
      await wrapper.get('[aria-label="Remove user data 1"]').trigger('click')
    }
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith(
      '/api/home-objects/one/update',
      expect.objectContaining({
        body: JSON.stringify({ tags: [], user_data: {} }),
      }),
    )
    wrapper.unmount()
  })

  it('rejects duplicate keys and preserves drafts on HTTP or network failure for retry', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('#object-key-1').setValue('model')
    await wrapper.get('.object-data-editor').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('unique')
    expect(fetch).toHaveBeenCalledTimes(4)

    await wrapper.get('#object-key-1').setValue('notes')
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Draft')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('Living Room')
    expect(wrapper.get<HTMLInputElement>('#object-name').element.value).toBe('Draft')
    expect(wrapper.find('[role="status"]').exists()).toBe(false)

    vi.mocked(fetch).mockRejectedValueOnce(new Error('Network unavailable'))
    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Network unavailable')

    await wrapper.get('.object-data-editor').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.text).toBe('Living Room')
    wrapper.unmount()
  })

  it('discards unsaved edits when switching objects and prevents duplicate saves', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('[aria-label="Edit name"]').trigger('click')
    await wrapper.get('#object-name').setValue('Unsaved')
    stage.vm.$emit('click', objectClickEvent('two'))
    await flushPromises()
    stage.vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')

    let finishSave!: (response: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finishSave = resolve }))
    await wrapper.get('.object-data-editor').trigger('submit')
    expect(wrapper.get<HTMLFieldSetElement>('fieldset').element.disabled).toBe(true)
    await wrapper.get('.object-data-editor').trigger('submit')
    stage.vm.$emit('click', objectClickEvent('two'))
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(7)
    expect(wrapper.get('#object-name-label').text()).toBe('Living Room')

    finishSave(new Response(null, { status: 200 }))
    await flushPromises()
    expect(wrapper.get<HTMLFieldSetElement>('fieldset').element.disabled).toBe(false)
    wrapper.unmount()
  })

  it('dismisses selection using close, Escape, or the empty canvas', async () => {
    const wrapper = shallowMount(MapView, {
      global: { renderStubDefaultSlot: true },
    })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const canvas = {}
    const emptyCanvasEvent = { target: { getStage: () => canvas } }
    emptyCanvasEvent.target = Object.assign(canvas, emptyCanvasEvent.target)

    for (const dismiss of [
      () => wrapper.get('button[aria-label="Close object details"]').trigger('click'),
      () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })),
      () => stage.vm.$emit('click', emptyCanvasEvent),
      () => stage.vm.$emit('tap', emptyCanvasEvent),
      () => document.body.dispatchEvent(new MouseEvent('click', { bubbles: true })),
    ]) {
      stage.vm.$emit('click', objectClickEvent('one'))
      await flushPromises()
      expect(wrapper.find('[role="dialog"]').exists()).toBe(true)

      stage.vm.$emit('click', objectClickEvent('one'))
      await flushPromises()
      expect(wrapper.find('[role="dialog"]').exists()).toBe(true)

      await dismiss()
      await flushPromises()
      expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
      expect(wrapper.findComponent(Rect).exists()).toBe(false)
    }

    wrapper.unmount()
  })

  it('keeps details open for inside clicks and removes the outside-click listener on unmount', async () => {
    const wrapper = shallowMount(MapView, { attachTo: document.body, global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    await wrapper.get('#object-tag-0').trigger('click')
    expect(wrapper.find('aside.object-details').exists()).toBe(true)
    const remove = vi.spyOn(window, 'removeEventListener')
    wrapper.unmount()
    expect(remove).toHaveBeenCalledWith('click', expect.any(Function))
  })

  it('uses one-quarter sensitivity for trackpad pinch zoom while preserving the cursor position', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const pinch = (deltaY: number) => stage.vm.$emit('wheel', {
      evt: { deltaY, ctrlKey: true, preventDefault: vi.fn() },
      target: { getStage: () => ({ getPointerPosition: () => ({ x: 200, y: 100 }) }) },
    })
    pinch(-1)
    await flushPromises()
    const config = stage.props('config')!
    assert(config.x !== undefined && config.y !== undefined && config.scaleX !== undefined)
    expect(config.scaleX).toBeCloseTo(20 * 1.1 ** 0.25)
    expect((200 - config.x) / config.scaleX).toBeCloseTo(-15)
    expect((100 - config.y) / config.scaleX).toBeCloseTo(-15)
    pinch(1)
    await flushPromises()
    expect(stage.props('config')?.scaleX).toBeCloseTo(20)
    wrapper.unmount()
  })

  it('zooms around the cursor with the wheel, clamps, and resets', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const preventDefault = vi.fn()
    const wheel = (deltaY: number) => stage.vm.$emit('wheel', {
      evt: { deltaY, preventDefault },
      target: { getStage: () => ({ getPointerPosition: () => ({ x: 200, y: 100 }) }) },
    })

    wheel(-1)
    await flushPromises()
    const config = stage.props('config') as { x: number; y: number; scaleX: number; scaleY: number }
    expect(preventDefault).toHaveBeenCalled()
    expect(config.scaleX).toBeCloseTo(20 * 1.1 ** 0.25)
    // Map point under the cursor stays fixed.
    expect((200 - config.x) / config.scaleX).toBeCloseTo(-15)
    expect((100 - config.y) / config.scaleY).toBeCloseTo(-15)
    expect(wrapper.text()).toContain('102%')

    for (let i = 0; i < 100; i++) wheel(1)
    await flushPromises()
    expect(stage.props('config')?.scaleX).toBe(4)
    expect(wrapper.get('[aria-label="Zoom out"]').attributes('disabled')).toBeDefined()

    await wrapper.get('[aria-label="Zoom in"]').trigger('click')
    expect(stage.props('config')?.scaleX).toBeCloseTo(4.4)

    await wrapper.findAll('button').find(b => b.text() === 'Reset view')!.trigger('click')
    expect(stage.props('config')).toMatchObject({ x: 500, y: 400, scaleX: 20, scaleY: 20, draggable: true })
    wrapper.unmount()
  })

  it('pans by dragging the stage without selecting or saving objects', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const stageNode = { x: () => 40, y: () => -30, id: () => '' }
    Object.assign(stageNode, { getStage: () => stageNode })

    stage.vm.$emit('dragstart', { target: stageNode })
    stage.vm.$emit('dragend', { target: stageNode })
    await flushPromises()

    expect(stage.props('config')).toMatchObject({ x: 40, y: -30 })
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    expect(fetch).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('saves dragged object location in map coordinates', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const stage = wrapper.findComponent(Stage)
    const groupNode = { id: () => 'one', x: () => 321, y: () => 654, getStage: () => ({}) }

    stage.vm.$emit('dragstart', { target: groupNode })
    stage.vm.$emit('dragend', { target: groupNode })
    await flushPromises()

    expect(fetch).toHaveBeenCalledWith('/api/home-objects/one/update', expect.objectContaining({
      body: JSON.stringify({ location: { x: 321, y: 654, z: 0 } }),
    }))
    const groups = wrapper.findAllComponents(Group)
    expect(groups[groups.length - 1]!.props('config')).toMatchObject({ x: 321, y: 654 })
    wrapper.unmount()
  })

  it('shows exactly 50 by 40 feet at 100% centered on the origin with a ten-foot grid', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    type LineConfig = { points: number[]; stroke: string }
    const lines = () => wrapper.findAllComponents(Line).map(l => l.props('config') as LineConfig)
    const verticalXs = () => lines().filter(l => l.points[0] === l.points[2]).map(l => l.points[0])

    expect(verticalXs()).toEqual([-30, -20, -10, 0, 10, 20])
    expect(lines()).toHaveLength(6 + 5)
    const stageConfig = wrapper.findComponent(Stage).props('config')!
    expect(stageConfig.width! / stageConfig.scaleX!).toBe(50)
    expect(stageConfig.height! / stageConfig.scaleY!).toBe(40)
    expect(stageConfig).toMatchObject({ x: 500, y: 400 })
    expect(wrapper.text()).toContain('100%')
    expect(wrapper.text()).toContain('1 unit = 1 foot')
    expect(wrapper.findComponent(Group).findComponent(Text).props('config')?.fontSize).toBe(14)
    const strokeAt = (x: number) => lines().find(l => l.points[0] === x && l.points[2] === x)!.stroke
    expect(strokeAt(10)).toBe(strokeAt(20))
    expect(strokeAt(0)).not.toBe(strokeAt(10))

    const texts = wrapper.findAllComponents(Text).map(t => t.props('config')?.text)
    expect(texts).toContain('(0,0)')

    // Panning into negative space adds negative grid lines.
    const stage = wrapper.findComponent(Stage)
    const stageNode = { x: () => 250, y: () => 0, id: () => '' }
    Object.assign(stageNode, { getStage: () => stageNode })
    stage.vm.$emit('dragmove', { target: stageNode })
    await flushPromises()
    expect(verticalXs()[0]).toBe(-20)
    wrapper.unmount()
  })

  it('labels every hundred feet along both axes and keeps labels screen-sized while panning and zooming', async () => {
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    const labels = () => wrapper.findAllComponents(Text).map(text => text.props('config'))
      .filter(config => config?.id?.startsWith('axis-label-'))
    expect(labels().filter(label => label?.id?.startsWith('axis-label-x')).map(label => label?.text))
      .toEqual(['0 ft'])
    expect(labels().filter(label => label?.id?.startsWith('axis-label-y')).map(label => label?.text))
      .toEqual(['0 ft'])
    expect(labels().find(label => label?.id === 'axis-label-x0')).toMatchObject({ x: 472, y: 4, fontSize: 11 })
    const stage = wrapper.findComponent(Stage)
    const node = { x: () => 2250, y: () => 2250, getStage: () => node }
    stage.vm.$emit('dragmove', { target: node })
    await flushPromises()
    expect(labels().some(label => label?.text === '-100 ft')).toBe(true)
    expect(labels().every(label => label?.x !== undefined && label.x >= 0
      && label.y !== undefined && label.y >= 0)).toBe(true)
    await wrapper.get('[aria-label="Zoom in"]').trigger('click')
    expect(labels().every(label => label?.fontSize === 11)).toBe(true)
    wrapper.unmount()
  })

  it('switches map canvas colours with the theme so labels and selection stay visible', async () => {
    const { theme } = useTheme()
    theme.value = 'light'
    const wrapper = shallowMount(MapView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    wrapper.findComponent(Stage).vm.$emit('click', objectClickEvent('one'))
    await flushPromises()
    const label = () => wrapper.findComponent(Group).findComponent(Text).props('config')?.fill
    const selection = () => wrapper.findComponent(Rect).props('config')?.stroke
    const origin = () => wrapper.findAllComponents(Text).find(t => t.props('config')?.text === '(0,0)')!.props('config')?.fill
    const lineStrokes = () => new Set(wrapper.findAllComponents(Line).map(l => l.props('config')?.stroke))

    expect([label(), selection()]).toEqual(['black', 'black'])
    const lightOrigin = origin()
    const lightStrokes = lineStrokes()

    theme.value = 'dark'
    await flushPromises()
    expect(label()).not.toBe('black')
    expect(selection()).not.toBe('black')
    expect(origin()).not.toBe(lightOrigin)
    expect(lineStrokes()).not.toEqual(lightStrokes)

    theme.value = 'light'
    wrapper.unmount()
  })
})
