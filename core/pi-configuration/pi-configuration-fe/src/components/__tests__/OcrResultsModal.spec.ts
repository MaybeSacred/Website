import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import OcrResultsModal from '../OcrResultsModal.vue'
import type { OcrPageResult } from '@/types/library'

const result: OcrPageResult = {
  rotation: -90, width: 100, height: 200, text: 'First\nSecond',
  sections: [
    { polygon: [[1, 2], [20, 2], [20, 10], [1, 10]],
      image: { media_type: 'image/png', encoding: 'base64', data: 'AAAA', width: 19, height: 8 },
      text: 'First' },
    { polygon: [[2, 30], [30, 30], [30, 40], [2, 40]],
      image: { media_type: 'image/png', encoding: 'base64', data: 'BBBB', width: 28, height: 10 },
      text: 'Second' },
  ],
}
const mountModal = (page = result) => mount(OcrResultsModal, {
  props: { modelValue: true, result: page, source: '/source.png', name: 'Notebook' },
  global: { stubs: { BModal: { props: ['modelValue'], template: '<div v-if="modelValue" role="dialog"><slot /></div>' } } },
})

describe('OCR results modal', () => {
  it('switches backends and displays whole text as selectable individual sections', async () => {
    const wrapper = mountModal()
    const buttons = wrapper.findAll('button')
    await buttons.find(button => button.text() === 'Preview with Apple Vision')!.trigger('click')
    expect(wrapper.emitted('preview')).toEqual([['apple']])
    const rows = wrapper.findAll('.ocr-text-sections li')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.get('pre').text()).toBe('First')
    expect(rows[1]!.get('pre').text()).toBe('Second')
    await rows[1]!.get('button').trigger('click')
    expect(wrapper.findAll('polygon')[1]!.attributes('aria-pressed')).toBe('true')
    await wrapper.setProps({ backend: 'apple', busy: true, error: 'Requires macOS',
      result: { ...result, sections: [{ ...result.sections[0]!, confidence: 0.95 }] } })
    expect(wrapper.text()).toContain('Current result: Apple Vision')
    expect(wrapper.text()).toContain('Confidence: 95.0%')
    expect(wrapper.get('[role="alert"]').text()).toBe('Requires macOS')
    expect(wrapper.findAll('button')[0]!.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })
  it('selects EasyOCR + Apple Vision with accurate labels and busy state', async () => {
    const wrapper = mountModal()
    const hybrid = wrapper.findAll('button').find(button =>
      button.text() === 'Preview with EasyOCR + Apple Vision')!
    await hybrid.trigger('click')
    expect(wrapper.emitted('preview')).toEqual([['apple-easyocr']])
    await wrapper.setProps({ backend: 'apple-easyocr', ocrText: 'Apple crop text' })
    expect(hybrid.attributes('aria-pressed')).toBe('true')
    expect(wrapper.findAll('button')[0]!.attributes('aria-pressed')).toBe('false')
    expect(wrapper.findAll('button')[1]!.attributes('aria-pressed')).toBe('false')
    expect(wrapper.text()).toContain('Whole text — EasyOCR + Apple Vision sections')
    expect(wrapper.text()).toContain('Apple Vision text to be saved')
    expect(wrapper.text()).not.toContain('Tesseract text to be saved')
    await wrapper.setProps({ busy: true })
    expect(hybrid.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })
  it('uses the exact detection image without rotating it again or letterboxing', () => {
    const wrapper = mountModal({
      ...result,
      source_image: {
        media_type: 'image/png', encoding: 'base64', data: 'SOURCE',
        width: 100, height: 200,
      },
    })
    const image = wrapper.get('image')
    expect(image.attributes('href')).toBe('data:image/png;base64,SOURCE')
    expect(image.attributes('transform')).toBe('')
    expect(image.attributes('width')).toBe('100')
    expect(image.attributes('height')).toBe('200')
    expect(image.attributes('preserveAspectRatio')).toBe('none')
    expect(wrapper.get('svg').attributes('viewBox')).toBe('0 0 100 200')
    wrapper.unmount()
  })
  it('aligns source image and overlays in rotated page coordinates and selects crops', async () => {
    const wrapper = mountModal()
    expect(wrapper.get('svg').attributes('viewBox')).toBe('0 0 100 200')
    expect(wrapper.get('image').attributes('transform')).toBe('translate(100 0) rotate(90)')
    expect(wrapper.get('image').attributes('width')).toBe('200')
    expect(wrapper.get('polygon').attributes('points')).toBe('1,2 20,2 20,10 1,10')
    expect(wrapper.get('.region-crop').attributes('src')).toBe('data:image/png;base64,AAAA')
    await wrapper.findAll('polygon')[1]!.trigger('keydown', { key: 'Enter' })
    expect(wrapper.get('.region-crop').attributes('src')).toBe('data:image/png;base64,BBBB')
    expect(wrapper.findAll('polygon')[1]!.attributes('aria-pressed')).toBe('true')
    await wrapper.get('#ocr-region').setValue(0)
    expect(wrapper.get('.region-crop').attributes('src')).toContain('AAAA')
    await wrapper.get('image').trigger('error')
    expect(wrapper.get('[role="alert"]').text()).toContain('Unable to load')
    wrapper.unmount()
  })

  it('handles empty detection and the other rotations', async () => {
    const wrapper = mountModal({ ...result, sections: [], text: '' })
    expect(wrapper.text()).toContain('No text regions detected.')
    expect(wrapper.find('polygon').exists()).toBe(false)
    for (const [rotation, transform] of [
      [0, ''], [90, 'translate(0 200) rotate(-90)'], [180, 'translate(100 200) rotate(180)'],
    ] as const) {
      await wrapper.setProps({ result: { ...result, rotation } })
      expect(wrapper.get('image').attributes('transform')).toBe(transform)
    }
    wrapper.unmount()
  })
})
