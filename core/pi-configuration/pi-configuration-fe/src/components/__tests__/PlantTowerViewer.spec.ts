import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PlantTowerViewer from '../PlantTowerViewer.vue'
import type { HomeObject } from '@/types/homeObject'
import type { PlantTower, PlantTowerSection } from '@/types/plantTower'

const homeObject: HomeObject = {
  id: 'home-id', name: 'Garden tower', creation_date: '2026-01-01',
  tags: ['plant tower'], user_data: {}, location: { x: 0, y: 0, z: 0 },
  orientation: { x: 0, y: 0, z: 0, w: 1 },
}
const section = (plants: string[] = []): PlantTowerSection => ({
  color: '#FF016372',
  plant_slots: Array.from({ length: 6 }, (_, index) => ({ plants: index === 0 ? plants : [] })),
})
const tower: PlantTower = {
  id: 'tower-id', parent_home_object: 'home-id', sections: [section(['plant-a']), section(['plant-b'])],
  metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
}
const plantObjects = [
  { ...homeObject, id: 'plant-a', name: 'Basil' },
  { ...homeObject, id: 'plant-b', name: 'Mint' },
]
const plantRecords = plantObjects.map(object => ({
  id: object.id, home_object_id: object.id, planted_date: '2026-01-01',
  expected_harvest_date: '2026-06-01', notes: null,
}))
const createdPlant = (id: string, homeObjectId: string) => ({
  ...plantRecords[0], id, home_object_id: homeObjectId,
})
const response = (value: unknown) => new Response(JSON.stringify(value), {
  status: 200, headers: { 'Content-Type': 'application/json' },
})

describe('PlantTowerViewer', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url, init?: RequestInit) => {
      if (url === '/api/home-objects/') return response(plantObjects)
      if (url === '/api/plants/') return response(plantRecords)
      if (init?.body) return response({ ...tower, ...JSON.parse(init.body as string) })
      return response([tower])
    }).mockResolvedValueOnce(response([{ ...tower, parent_home_object: 'other' }, tower]))
      .mockResolvedValueOnce(response(tower)))
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
      configurable: true, value: function (this: HTMLDialogElement) { this.open = true },
    })
    Object.defineProperty(HTMLDialogElement.prototype, 'close', {
      configurable: true, value: function (this: HTMLDialogElement) { this.open = false },
    })
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal')
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'close')
  })

  const button = (wrapper: ReturnType<typeof mount>, name: string) =>
    wrapper.findAll('button').find(item => item.text() === name)!
  const dates = async (wrapper: ReturnType<typeof mount>) => {
    await wrapper.get('#plant-planted-date').setValue('2026-01-01')
    await wrapper.get('#plant-harvest-date').setValue('2026-06-01')
  }

  it('renders optional native calendar date pickers', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    for (const id of ['plant-planted-date', 'plant-harvest-date']) {
      const input = wrapper.get<HTMLInputElement>(`#${id}`)
      expect(input.element.type).toBe('date')
      expect(input.element.required).toBe(false)
      expect(input.element.value).toBe('')
      await input.setValue('2026-06-01')
      expect(input.element.value).toBe('2026-06-01')
    }
    wrapper.unmount()
  })

  it('bulk adds independent plants across sections and retries only unfinished slots after failure', async () => {
    const firstId = '00000000-0000-4000-8000-000000000001'
    const secondId = '00000000-0000-4000-8000-000000000002'
    vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(firstId).mockReturnValueOnce(secondId)
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await button(wrapper, 'Select multiple slots').trigger('click')
    await wrapper.get('[aria-label="Select slot 2"]').trigger('click')
    await wrapper.get('[aria-label="View section 2"]').trigger('click')
    await wrapper.get('[aria-label="Select slot 3"]').trigger('keydown', { key: 'Enter' })
    expect(wrapper.text()).toContain('2 slots selected')
    await wrapper.get('#slot-plant-name').setValue('Thyme')
    await dates(wrapper)
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(createdPlant('thyme-one', firstId)))
      .mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(createdPlant('thyme-two', secondId)))
      .mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('.section-top-view form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('1 plants added; 1 slots remain')
    expect(wrapper.get('[aria-label="Slot 3 plant names"]').text()).toBe('')
    expect(wrapper.emitted('updated')).toHaveLength(5)
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
    await wrapper.get('.section-top-view form').trigger('submit')
    await flushPromises()
    const creates = vi.mocked(fetch).mock.calls.filter(([url, init]) =>
      init?.method === 'POST' && String(url).includes('/slots/'))
    expect(creates.map(([url]) => url)).toEqual([
      '/api/plant-towers/tower-id/sections/0/slots/1/plants',
      '/api/plant-towers/tower-id/sections/1/slots/2/plants',
      '/api/plant-towers/tower-id/sections/1/slots/2/plants',
    ])
    expect(creates.map(([, init]) => JSON.parse(init!.body as string))).toEqual([
      { plant_id: 'thyme-one' }, { plant_id: 'thyme-two' }, { plant_id: 'thyme-two' },
    ])
    const homeCreates = vi.mocked(fetch).mock.calls.filter(([url]) => /^\/api\/home-objects\/[^/]+$/.test(String(url)))
    expect(homeCreates).toHaveLength(2)
    expect(JSON.parse(homeCreates[0]![1]!.body as string).name).toBe('Thyme (1.2)')
    expect(wrapper.get('[aria-label="Slot 3 plant names"]').text()).toBe('Thyme (2.3)')
    await wrapper.get('[aria-label="View section 1"]').trigger('click')
    expect(wrapper.get('[aria-label="Slot 2 plant names"]').text()).toBe('Thyme (1.2)')
    expect(wrapper.get('[aria-label="Slot 1 plant names"]').text()).toBe('Basil')
    await button(wrapper, 'Select all slots in section').trigger('click')
    expect(wrapper.text()).toContain('6 slots selected')
    await wrapper.get('[aria-label="Select slot 1"]').trigger('click')
    expect(wrapper.text()).toContain('5 slots selected')
    await button(wrapper, 'Clear selection').trigger('click')
    expect(wrapper.text()).toContain('0 slots selected')
    wrapper.unmount()
  })

  it('creates the plant before attaching and retries plant creation without recreating its home object', async () => {
    const objectId = '00000000-0000-4000-8000-000000000005'
    vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(objectId)
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('#slot-plant-name').setValue('Kale')
    expect(fetch).toHaveBeenCalledTimes(4)
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(new Response(null, { status: 422 }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 422')
    expect(fetch).toHaveBeenLastCalledWith('/api/plants/', expect.objectContaining({
      body: JSON.stringify({ home_object_id: objectId,
        planted_date: null, expected_harvest_date: null }),
    }))
    expect(wrapper.get('[aria-label="Slot 1 plant names"]').text()).toBe('Basil')
    await button(wrapper, 'Move down').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('Finish attaching')
    vi.mocked(fetch).mockResolvedValueOnce(response(createdPlant('kale-id', objectId)))
      .mockResolvedValueOnce(response(null))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(vi.mocked(fetch).mock.calls.slice(4).map(([url]) => url)).toEqual([
      `/api/home-objects/${objectId}`, '/api/plants/', '/api/plants/',
      '/api/plant-towers/tower-id/sections/0/slots/0/plants',
    ])
    expect(wrapper.get('[aria-label="Slot 1 plant names"]').text()).toBe('BasilKale')
    wrapper.unmount()
  })

  it('loads the matching backend tower, selects image sections and displays their own slots', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(fetch).toHaveBeenNthCalledWith(1, '/api/plant-towers/', expect.anything())
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/plant-towers/tower-id', expect.anything())
    expect(wrapper.get<HTMLDialogElement>('dialog').element.open).toBe(true)
    expect(wrapper.findAll('.tower-section')).toHaveLength(2)
    expect(wrapper.get('.section-top-view').text()).toContain('Basil')
    await wrapper.get('[aria-label="View section 2"]').trigger('click')
    expect(wrapper.get('.section-top-view').text()).toContain('Mint')
    expect(wrapper.get('.section-top-view').text()).not.toContain('Basil')
    expect(wrapper.findAll('[aria-label^="Select slot"]')).toHaveLength(6)
    await wrapper.get('[aria-label="Select slot 2"]').trigger('keydown', { key: 'Enter' })
    expect(wrapper.get('.section-top-view').text()).toContain('Slot 2 plants')
    expect(wrapper.find('.plant-chip').exists()).toBe(false)
    expect(wrapper.get('[aria-label="Slot 1 plant names"]').text()).toBe('Mint')
    expect(decodeSvg(wrapper.get('.section-top-view img').attributes('src'))).toContain('fill="#4d4137"')
    await wrapper.get('#tower-color').setValue('#FFEDAB73')
    await flushPromises()
    expect(decodeSvg(wrapper.findAll('.tower-section img')[1]!.attributes('src'))).toContain('fill="#edab73"')
    expect(decodeSvg(wrapper.findAll('.tower-section img')[0]!.attributes('src'))).toContain('fill="#016372"')
    wrapper.unmount()
  })

  const decodeSvg = (src: string | undefined) => {
    if (!src) throw new Error('Missing SVG source')
    return decodeURIComponent(src.split(',')[1]!)
  }

  it('saves each section color independently, recolors both SVG views, and preserves colors when moving', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    const options = wrapper.findAll('#tower-color option')
    expect(options.map(option => option.text())).toEqual([
      'Teal', 'Terracotta', 'Sage', 'Salmon', 'Purple', 'Yellow', 'Stone',
    ])
    for (const option of options) {
      const value = option.attributes('value')
      if (!value) throw new Error('Missing color option value')
      expect(value).toMatch(/^#[0-9A-F]{8}$/)
      await wrapper.get('#tower-color').setValue(value)
      await flushPromises()
      expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe(option.attributes('value'))
      const rgb = value.slice(3).toLowerCase()
      expect(decodeSvg(wrapper.get('.tower-section img').attributes('src')).toLowerCase()).toContain(`fill="#${rgb}"`)
      expect(decodeSvg(wrapper.get('.section-top-view img').attributes('src')).toLowerCase()).toContain(`stroke="#${rgb}"`)
    }
    const graySection = { ...tower.sections[0], color: '#FFE4E0D6' }
    expect(fetch).toHaveBeenLastCalledWith('/api/plant-towers/tower-id', expect.objectContaining({
      method: 'PATCH', body: JSON.stringify({ sections: [graySection, tower.sections[1]] }),
    }))
    await wrapper.get('[aria-label="View section 2"]').trigger('click')
    expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe('#FF016372')
    await button(wrapper, 'Move up').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/plant-towers/tower-id', expect.objectContaining({
      body: JSON.stringify({ sections: [tower.sections[1], graySection] }),
    }))
    wrapper.unmount()
  })

  it('retains the saved color on failure and locks changes during a pending save', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('#tower-color').setValue('#FFF16F86')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe('#FF016372')
    expect(decodeSvg(wrapper.get('.tower-section img').attributes('src'))).toContain('fill="#016372"')
    let complete!: (value: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { complete = resolve }))
    await wrapper.get('#tower-color').setValue('#FFF16F86')
    expect(wrapper.get('#tower-color').attributes('disabled')).toBeDefined()
    expect(button(wrapper, 'Move down').attributes('disabled')).toBeDefined()
    complete(response({ ...tower, sections: [{ ...tower.sections[0], color: '#FFF16F86' }, tower.sections[1]] }))
    await flushPromises()
    expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe('#FFF16F86')
    wrapper.unmount()
  })

  it('displays unassigned sections as teal and retains arbitrary saved ARGB colors', async () => {
    vi.mocked(fetch).mockReset().mockResolvedValueOnce(response([tower]))
      .mockResolvedValueOnce(response({
        ...tower, sections: [{ ...section(), color: null }, { ...section(), color: '#80445566' }],
      })).mockResolvedValueOnce(response(plantObjects)).mockResolvedValueOnce(response(plantRecords))
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe('#FF016372')
    await wrapper.get('[aria-label="View section 2"]').trigger('click')
    expect(wrapper.get<HTMLSelectElement>('#tower-color').element.value).toBe('#80445566')
    const svg = decodeSvg(wrapper.findAll('.tower-section img')[1]!.attributes('src'))
    expect(svg).toContain('fill="#445566"')
    expect(svg).toContain('opacity="0.5019607843137255"')
    expect(wrapper.findAll('#tower-color option').map(option => option.text())).toContain('Current (#80445566)')
    wrapper.unmount()
  })

  it('persists moves while preserving plants and follows the selected section', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(button(wrapper, 'Move up').attributes('disabled')).toBeDefined()
    await button(wrapper, 'Move down').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/plant-towers/tower-id', expect.objectContaining({
      method: 'PATCH', body: JSON.stringify({ sections: [tower.sections[1], tower.sections[0]] }),
    }))
    expect(wrapper.get('.section-top-view').text()).toContain('Section 2')
    expect(wrapper.get('.section-top-view').text()).toContain('Basil')
    expect(button(wrapper, 'Move down').attributes('disabled')).toBeDefined()
    await button(wrapper, 'Move up').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/plant-towers/tower-id', expect.objectContaining({
      body: JSON.stringify({ sections: tower.sections }),
    }))
    wrapper.unmount()
  })

  it('adds six empty slots, confirms destructive removal, and allows an empty tower', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await button(wrapper, 'Add section').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.tower-section')).toHaveLength(3)
    expect(JSON.parse(vi.mocked(fetch).mock.lastCall![1]!.body as string).sections[2]).toEqual(section())
    await button(wrapper, 'Remove section').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.tower-section')).toHaveLength(2)
    await button(wrapper, 'Remove section').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('permanently deletes')
    const before = vi.mocked(fetch).mock.calls.length
    await button(wrapper, 'Cancel removal').trigger('click')
    expect(fetch).toHaveBeenCalledTimes(before)
    await button(wrapper, 'Remove section').trigger('click')
    await button(wrapper, 'Confirm removal').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.tower-section')).toHaveLength(1)
    await button(wrapper, 'Remove section').trigger('click')
    await button(wrapper, 'Confirm removal').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('No sections')
    expect(wrapper.find('.section-top-view').exists()).toBe(false)
    wrapper.unmount()
  })

  it('does not create a missing tower until Add section is pressed', async () => {
    vi.mocked(fetch).mockReset().mockResolvedValueOnce(response([]))
      .mockResolvedValueOnce(response([]))
      .mockResolvedValueOnce(response([]))
      .mockResolvedValueOnce(response({ ...tower, sections: [section()] }))
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(wrapper.text()).toContain('No plant tower is connected')
    expect(fetch).toHaveBeenCalledTimes(3)
    await button(wrapper, 'Add section').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('/api/plant-towers/', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ parent_home_object: homeObject.id, sections: [section()] }),
    }))
    wrapper.unmount()
  })

  it('reports load and write errors, retries loading, and retains the saved layout on failure', async () => {
    vi.mocked(fetch).mockReset().mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(response([tower])).mockResolvedValueOnce(response(tower))
      .mockResolvedValueOnce(response(plantObjects)).mockResolvedValueOnce(response(plantRecords))
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 503')
    expect(button(wrapper, 'Add section').attributes('disabled')).toBeDefined()
    await button(wrapper, 'Retry loading tower').trigger('click')
    await flushPromises()
    vi.mocked(fetch).mockResolvedValueOnce(new Response(
      JSON.stringify({ detail: 'A plant is still referenced' }), {
        status: 409, headers: { 'Content-Type': 'application/json' },
      },
    ))
    await button(wrapper, 'Move down').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('A plant is still referenced')
    expect(wrapper.findAll('.tower-section')).toHaveLength(2)
    expect(wrapper.get('.section-top-view').text()).toContain('Basil')
    wrapper.unmount()
  })

  it('enforces capacity and blocks duplicate writes and Escape during saving', async () => {
    vi.mocked(fetch).mockReset().mockResolvedValueOnce(response([tower]))
      .mockResolvedValueOnce(response({ ...tower, sections: Array.from({ length: 10 }, () => section()) }))
      .mockResolvedValueOnce(response(plantObjects)).mockResolvedValueOnce(response(plantRecords))
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    expect(button(wrapper, 'Add section').attributes('disabled')).toBeDefined()
    let finish!: (value: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await button(wrapper, 'Move down').trigger('click')
    await button(wrapper, 'Move down').trigger('click')
    await wrapper.get('dialog').trigger('cancel')
    expect(fetch).toHaveBeenCalledTimes(5)
    expect(wrapper.emitted('close')).toBeUndefined()
    finish(response({ ...tower, sections: Array.from({ length: 10 }, () => section()) }))
    await flushPromises()
    await wrapper.get('dialog').trigger('cancel')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('adds multiple named plant chips to the selected pocket and renames without replacing other fields', async () => {
    const firstId = '00000000-0000-4000-8000-000000000001'
    const secondId = '00000000-0000-4000-8000-000000000002'
    vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(firstId).mockReturnValueOnce(secondId)
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('[aria-label="Select slot 3"]').trigger('click')
    await wrapper.get('#slot-plant-name').setValue('  Thyme  ')
    await dates(wrapper)
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(createdPlant('thyme-id', firstId)))
      .mockResolvedValueOnce(response(null))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith(
      '/api/plant-towers/tower-id/sections/0/slots/2/plants',
      expect.objectContaining({
        method: 'POST', body: JSON.stringify({ plant_id: 'thyme-id' }),
      }),
    )
    expect(wrapper.get('.plant-chip').text()).toContain('Thyme')
    await wrapper.get('#slot-plant-name').setValue('Sage')
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(createdPlant('sage-id', secondId)))
      .mockResolvedValueOnce(response(null))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.findAll('.plant-chip')).toHaveLength(2)
    await wrapper.get('[aria-label="Edit Thyme"]').trigger('click')
    await wrapper.get('#slot-plant-name').setValue('Lemon thyme')
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith(`/api/home-objects/${firstId}/update`, expect.objectContaining({
      method: 'POST', body: JSON.stringify({ name: 'Lemon thyme' }),
    }))
    expect(wrapper.findAll('.plant-chip').map(chip => chip.text())).toEqual([
      expect.stringContaining('Lemon thyme'), expect.stringContaining('Sage'),
    ])
    await wrapper.get('[aria-label="Select slot 1"]').trigger('click')
    expect(wrapper.get('.plant-chip').text()).toContain('Basil')
    expect(wrapper.emitted('updated')).toHaveLength(7)
    wrapper.unmount()
  })

  it('confirms plant removal in a modal and retains chips when the backend rejects it', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('[aria-label="Remove Basil"]').trigger('click')
    const confirmation = wrapper.get<HTMLDialogElement>('.plant-removal-dialog')
    expect(confirmation.element.open).toBe(true)
    expect(confirmation.attributes('aria-labelledby')).toBe('plant-removal-title')
    await confirmation.trigger('cancel')
    expect(confirmation.element.open).toBe(false)
    expect(wrapper.emitted('close')).toBeUndefined()
    await wrapper.get('[aria-label="Remove Basil"]').trigger('click')
    await button(wrapper, 'Cancel plant removal').trigger('click')
    expect(confirmation.element.open).toBe(false)
    expect(fetch).toHaveBeenCalledTimes(4)
    await wrapper.get('[aria-label="Remove Basil"]').trigger('click')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Referenced by a device' }), {
      status: 409, headers: { 'Content-Type': 'application/json' },
    }))
    await button(wrapper, 'Confirm plant removal').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[role="alert"]')[0]!.text()).toContain('Referenced by a device')
    expect(confirmation.element.open).toBe(true)
    expect(confirmation.get('[role="alert"]').text()).toContain('Referenced by a device')
    expect(wrapper.get('.plant-chip').text()).toContain('Basil')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 204 }))
    await button(wrapper, 'Confirm plant removal').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith(
      '/api/plant-towers/tower-id/sections/0/slots/0/plants/plant-a', { method: 'DELETE' },
    )
    expect(wrapper.find('.plant-chip').exists()).toBe(false)
    expect(confirmation.element.open).toBe(false)
    expect(wrapper.text()).toContain('No plants in this slot')
    wrapper.unmount()
  })

  it('configures missing slots before adding, preserves existing plants, and reports failed additions', async () => {
    vi.mocked(fetch).mockReset().mockResolvedValueOnce(response([tower]))
      .mockResolvedValueOnce(response({ ...tower, sections: [{ color: '#FF016372', plant_slots: [{ plants: ['plant-a'] }] }] }))
      .mockResolvedValueOnce(response(plantObjects)).mockResolvedValueOnce(response(plantRecords))
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('[aria-label="Select slot 6"]').trigger('keydown', { key: ' ' })
    await wrapper.get('#slot-plant-name').setValue('Rosemary')
    await dates(wrapper)
    vi.mocked(fetch).mockResolvedValueOnce(response({ ...tower, sections: [section(['plant-a'])] }))
      .mockRejectedValueOnce(new Error('Network unavailable'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(vi.mocked(fetch).mock.calls[4]![1]!.body as string).sections[0]).toEqual(section(['plant-a']))
    expect(wrapper.get('[role="alert"]').text()).toContain('Network unavailable')
    expect(wrapper.get<HTMLInputElement>('#slot-plant-name').element.value).toBe('Rosemary')
    const objectId = '00000000-0000-4000-8000-000000000003'
    vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(objectId)
    vi.mocked(fetch).mockResolvedValueOnce(response(null))
      .mockResolvedValueOnce(response(createdPlant('rosemary', objectId)))
      .mockResolvedValueOnce(response(null))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith(
      '/api/plant-towers/tower-id/sections/0/slots/5/plants', expect.objectContaining({ method: 'POST' }),
    )
    expect(wrapper.get('.plant-chip').text()).toContain('Rosemary')
    wrapper.unmount()
  })

  it('blocks duplicate plant writes and changes of pocket or section during saving', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('#slot-plant-name').setValue('Parsley')
    await dates(wrapper)
    const objectId = '00000000-0000-4000-8000-000000000004'
    vi.spyOn(crypto, 'randomUUID').mockReturnValueOnce(objectId)
    let finish!: (value: Response) => void
    vi.mocked(fetch).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await wrapper.get('form').trigger('submit')
    await wrapper.get('form').trigger('submit')
    await wrapper.get('[aria-label="Select slot 2"]').trigger('click')
    await wrapper.get('dialog').trigger('cancel')
    expect(fetch).toHaveBeenCalledTimes(5)
    expect(wrapper.get('[aria-label="Select slot 1"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.emitted('close')).toBeUndefined()
    vi.mocked(fetch).mockResolvedValueOnce(response(createdPlant('parsley', objectId)))
      .mockResolvedValueOnce(response(null))
    finish(response(null))
    await flushPromises()
    expect(wrapper.findAll('.plant-chip')).toHaveLength(2)
    wrapper.unmount()
  })

  it('retains the old name and edit draft on failure, cancels edits, and rejects blank names', async () => {
    const wrapper = mount(PlantTowerViewer, { props: { homeObject } })
    await flushPromises()
    await wrapper.get('[aria-label="Edit Basil"]').trigger('click')
    await wrapper.get('#slot-plant-name').setValue('Sweet basil')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get('.plant-chip').text()).toContain('Basil')
    expect(wrapper.get<HTMLInputElement>('#slot-plant-name').element.value).toBe('Sweet basil')
    await button(wrapper, 'Cancel edit').trigger('click')
    expect(wrapper.get<HTMLInputElement>('#slot-plant-name').element.value).toBe('')
    await wrapper.get('#slot-plant-name').setValue('   ')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenCalledTimes(5)
    expect(wrapper.get('[role="alert"]').text()).toContain('Enter a plant name')
    wrapper.unmount()
  })
})
