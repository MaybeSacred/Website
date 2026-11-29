import { afterEach, describe, expect, it, vi } from 'vitest'
import { shallowMount } from '@vue/test-utils'
import { Circle, Rect, Star, Image as KonvaImage } from 'vue-konva'
import HomeObjectMapSymbol from '../HomeObjectMapSymbol.vue'

const shadow = { shadowColor: 'black', shadowBlur: 4, shadowOffsetX: 1,
  shadowOffsetY: 2, shadowOpacity: 0.35, shadowForStrokeEnabled: false }

describe('HomeObjectMapSymbol', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('renders defined shapes with ARGB alpha and preserves the default marker and shadows', async () => {
    const wrapper = shallowMount(HomeObjectMapSymbol, { props: { shadow } })
    expect(wrapper.getComponent(Circle).props('config')).toMatchObject({
      ...shadow, radius: 0.5, fill: 'blue', stroke: 'black', opacity: 0.8,
    })
    await wrapper.setProps({ symbol: { type: 'square', color: '#80016372' } })
    expect(wrapper.getComponent(Rect).props('config')).toMatchObject({
      ...shadow, x: -0.5, y: -0.5, width: 1, height: 1, fill: '#01637280',
    })
    await wrapper.setProps({ symbol: { type: 'star', color: '#FF7828A8' } })
    expect(wrapper.getComponent(Star).props('config')).toMatchObject({
      numPoints: 5, innerRadius: 0.25, outerRadius: 0.5, fill: '#7828A8FF',
    })
    await wrapper.setProps({ symbol: { type: 'circle', color: '#4000FF00' } })
    expect(wrapper.getComponent(Circle).props('config')).toMatchObject({ radius: 0.5, fill: '#00FF0040' })
    wrapper.unmount()
  })

  it('loads images at exactly 1 by 1 units, reloads replaced symbols and ignores obsolete loads', async () => {
    const images: HTMLImageElement[] = []
    vi.stubGlobal('Image', function () {
      const image = document.createElement('img')
      images.push(image)
      return image
    })
    const wrapper = shallowMount(HomeObjectMapSymbol, { props: {
      shadow, symbol: { type: 'image', image: 'https://example.com/one.png' },
    } })
    expect(wrapper.getComponent(Rect).props('config')).toMatchObject({ x: -0.5, y: -0.5, width: 1, height: 1 })
    const first = images[0]!
    expect(first.src).toBe('https://example.com/one.png')
    first.onload!(new Event('load'))
    await wrapper.vm.$nextTick()
    expect(wrapper.getComponent(KonvaImage).props('config')).toMatchObject({
      ...shadow, image: first, x: -0.5, y: -0.5, width: 1, height: 1,
    })
    await wrapper.setProps({ symbol: { type: 'image', image: 'https://example.com/one.png' } })
    expect(images).toHaveLength(2)
    await wrapper.setProps({ symbol: { type: 'image', image: 'https://example.com/two.png' } })
    expect(images[1]!.onload).toBeNull()
    images[2]!.onerror!(new Event('error'))
    await wrapper.vm.$nextTick()
    expect(wrapper.emitted('error')!.slice(-1)[0]).toEqual(['Unable to load map symbol image.'])
    expect(wrapper.getComponent(Circle).props('config')?.fill).toBe('blue')
    await wrapper.setProps({ symbol: { type: 'image', image: 'https://example.com/three.png' } })
    wrapper.unmount()
    expect(images[3]!.onload).toBeNull()
  })
})
