import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import DeviceData from '../DeviceData.vue'
import PiPicoConfiguration from '../PiPicoConfiguration.vue'
import type { HomeObject } from '@/types/homeObject'

const homeObject: HomeObject = {
  id: 'device-home', name: 'Sensor', creation_date: '2026-01-01', tags: ['device'],
  user_data: { ip_address: 'sensor.local' }, location: { x: 0, y: 0, z: 0 },
  orientation: { x: 0, y: 0, z: 0, w: 1 },
}
const readings = { cpu_temperature: 38, temperature: 22, humidity: 56, moisture: 40 }
const render = () => mount(DeviceData, {
  props: { homeObject }, global: { stubs: { PiPicoConfiguration: true } },
})

describe('DeviceData', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(readings))))
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('loads readings from this object, displays values and refreshes the chosen address', async () => {
    const wrapper = render()
    await flushPromises()
    expect(fetch).toHaveBeenCalledWith('http://sensor.local/measurement', expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(wrapper.text()).toContain('CPU Temperature: 38°C')
    expect(wrapper.text()).toContain('Temperature: 22°C')
    expect(wrapper.text()).toContain('Humidity: 56%')
    expect(wrapper.text()).toContain('Moisture: 40%')
    expect(wrapper.getComponent(PiPicoConfiguration).props('ipAddress')).toBe('sensor.local')
    expect(wrapper.text()).toContain('IP Address: sensor.local')
    expect(wrapper.find('input').exists()).toBe(false)
    expect(wrapper.get('[aria-label="Device online"]').text()).toBe('Online')
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ ...readings, temperature: 0, moisture: null })))
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(fetch).toHaveBeenLastCalledWith('http://sensor.local/measurement', expect.anything())
    expect(wrapper.text()).toContain('Temperature: 0°C')
    expect(wrapper.text()).toContain('Moisture: N/A%')
    wrapper.unmount()
  })

  it('reports HTTP and malformed data errors without showing stale readings and allows retry', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response(null, { status: 503 }))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 503')
    expect(wrapper.find('[aria-label="Device online"]').exists()).toBe(true)
    expect(wrapper.findComponent(PiPicoConfiguration).exists()).toBe(false)
    vi.mocked(fetch).mockResolvedValueOnce(new Response('{}'))
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Invalid device measurement')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Temperature: 22°C')
    await wrapper.setProps({ homeObject: { ...homeObject, user_data: { ip_address: 'http://bad/path' } } })
    await wrapper.get('button').trigger('click')
    expect(wrapper.get('[role="alert"]').text()).toContain('valid device IP')
    expect(fetch).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('times out, prevents duplicate requests and aborts pending reads when the tab closes', async () => {
    vi.useFakeTimers()
    let signal: AbortSignal | undefined
    vi.mocked(fetch).mockImplementation((_url, options) => {
      signal = options?.signal ?? undefined
      return new Promise((_resolve, reject) => {
        signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
      })
    })
    const wrapper = render()
    await wrapper.get('button').trigger('click')
    expect(fetch).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(5000)
    expect(signal?.aborted).toBe(true)
    expect(wrapper.get('[role="alert"]').text()).toContain('timed out')
    expect(wrapper.find('[aria-label="Device offline"]').exists()).toBe(true)
    await wrapper.get('button').trigger('click')
    expect(fetch).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    await flushPromises()
    expect(signal?.aborted).toBe(true)
  })

  it('shows Offline after a network failure and Online after a successful retry', async () => {
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.get('[aria-label="Device offline"]').text()).toBe('Offline')
    expect(wrapper.get('[role="alert"]').text()).toContain('Failed to fetch')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Device online"]').text()).toBe('Online')
    wrapper.unmount()
  })
})
