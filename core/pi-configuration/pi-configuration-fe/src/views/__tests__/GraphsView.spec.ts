import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import GraphsView from '../GraphsView.vue'
import TheWelcome from '@/components/TheWelcome.vue'
import BarChart from '@/components/Chart.vue'

describe('GraphsView', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('loads only provisioned devices into the chart', async () => {
    const device = { id: 'sensor', name: 'Sensor',
      device_status: { case: 'PROVISIONED', mac_address: 'aa:bb:cc:dd:ee:ff', home_object_id: 'home' } }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify([
      device, { id: 'new', device_status: { case: 'UNPROVISIONED' } },
    ]))))
    const wrapper = shallowMount(GraphsView)
    await flushPromises()
    expect(fetch).toHaveBeenCalledWith('/api/devices/', { method: 'GET' })
    expect(wrapper.findComponent(BarChart).props('devices')).toEqual([device])
    wrapper.unmount()
  })

  it('shows load errors, supports retry and reports an empty device list', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(new Response(null, { status: 500 }))
      .mockResolvedValueOnce(new Response('[]')))
    const wrapper = shallowMount(GraphsView, { global: { renderStubDefaultSlot: true } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    await wrapper.get('b-button-stub').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('No provisioned devices to graph.')
    wrapper.unmount()
  })

  it('keeps charts off the map while retaining its device list', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('[]')))
    const wrapper = shallowMount(TheWelcome)
    await flushPromises()
    expect(wrapper.findComponent(BarChart).exists()).toBe(false)
    expect(wrapper.text()).toContain('Devices')
    wrapper.unmount()
  })
})
