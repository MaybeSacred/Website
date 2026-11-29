import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import HomeObjectDefinitionPicker from '../HomeObjectDefinitionPicker.vue'
import type { HomeObjectDefinition } from '@/types/homeObjectDefinition'

const definitions: HomeObjectDefinition[] = [
  { id: 'one', name: 'Herb tower', description: 'Garden planter', descriptive_image: null,
    urls: [], symbol: null, metadata: { created_date: '', last_updated_date: '' } },
  { id: 'two', name: 'Sensor', description: 'Indoor device', descriptive_image: null,
    urls: [], symbol: null, metadata: { created_date: '', last_updated_date: '' } },
]
describe('HomeObjectDefinitionPicker', () => {
  beforeEach(() => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() {} })
    Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value() {} })
  })
  afterEach(() => {
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal')
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'close')
  })
  it('filters by name and description without changing selection and confirms or clears', async () => {
    const wrapper = mount(HomeObjectDefinitionPicker, { props: {
      definitions, definitionId: 'two', loading: false, loadError: '', saving: false, error: '',
    } })
    expect(wrapper.get<HTMLInputElement>('input[value="two"]').element.checked).toBe(true)
    await wrapper.get('#definition-search').setValue('  GARDEN ')
    expect(wrapper.text()).toContain('Herb tower')
    expect(wrapper.text()).not.toContain('Indoor device')
    await wrapper.get('input[value="one"]').setValue(true)
    await wrapper.findAll('button').find(button => button.text() === 'Confirm definition')!.trigger('click')
    expect(wrapper.emitted('confirm')![0]).toEqual(['one'])
    await wrapper.get('#definition-search').setValue('Sensor')
    expect(wrapper.text()).toContain('Indoor device')
    await wrapper.get('input[value="none"]').setValue(true)
    await wrapper.findAll('button').find(button => button.text() === 'Confirm definition')!.trigger('click')
    expect(wrapper.emitted('confirm')![1]).toEqual([null])
    await wrapper.setProps({ saving: true })
    await wrapper.get('dialog').trigger('cancel')
    expect(wrapper.emitted('close')).toBeUndefined()
    wrapper.unmount()
  })
})
