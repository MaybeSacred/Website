import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import LibrariesView from '../LibrariesView.vue'
import OcrResultsModal from '@/components/OcrResultsModal.vue'

const library = { id: 'lib', name: 'Manuals', creation_date: '2026-11-07' }
const document = {
  id: 'doc', library_id: 'lib', name: 'Guide', creation_date: '2026-11-07',
  description: 'Instructions', ocr_text: 'Text', has_image: false,
}
const response = (data: unknown) => new Response(JSON.stringify(data), { status: 200 })
const click = async (wrapper: ReturnType<typeof mount>, name: string) => {
  await wrapper.findAll('button').find(button => button.text() === name)!.trigger('click')
  await flushPromises()
}

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

describe('Libraries page', () => {
  it('selects the hybrid engine initially and in the modal, then saves its text', async () => {
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = vi.fn().mockReturnValue('blob:preview')
      static revokeObjectURL = vi.fn()
    })
    const hybrid = { ocr_text: 'Apple crop text',
      detection: { rotation: -90, width: 100, height: 100, sections: [], text: 'Apple crop text' } }
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
      .mockResolvedValueOnce(response(hybrid))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    const file = new File(['image'], 'scan.png', { type: 'image/png' })
    Object.defineProperty(wrapper.get('#document-image').element, 'files', { value: [file] })
    await wrapper.get('#document-image').trigger('change')
    await wrapper.get('#image-ocr-backend').setValue('apple-easyocr')
    await wrapper.get('#image-rotation').setValue(-90)
    await click(wrapper, 'Preview image')
    const endpoint = '/api/libraries/lib/documents/doc/image/preview/apple/easyocr'
    expect(fetchMock).toHaveBeenLastCalledWith(endpoint, expect.objectContaining({ method: 'POST' }))
    const previewBody = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1].body as FormData
    expect(previewBody.get('image')).toBe(file)
    expect(previewBody.get('rotation')).toBe('-90')
    const modal = wrapper.getComponent(OcrResultsModal)
    expect(modal.props('backend')).toBe('apple-easyocr')
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 503 }))
    modal.vm.$emit('preview', 'apple-easyocr')
    await flushPromises()
    expect(modal.props('result')).toEqual(hybrid.detection)
    expect(modal.props('modelValue')).toBe(true)
    expect(modal.props('error')).toContain('HTTP 503')
    fetchMock.mockResolvedValueOnce(response(hybrid))
    modal.vm.$emit('preview', 'apple-easyocr')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith(endpoint, expect.objectContaining({ method: 'POST' }))
    fetchMock.mockResolvedValueOnce(response({ ...document, has_image: true, ocr_text: hybrid.ocr_text }))
    await click(wrapper, 'Save image')
    const savedBody = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1].body as FormData
    expect(savedBody.get('ocr_text')).toBe('Apple crop text')
    wrapper.unmount()
  })
  it('compares Apple and portable previews in the modal and saves the active result', async () => {
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = vi.fn().mockReturnValue('blob:preview')
      static revokeObjectURL = vi.fn()
    })
    const portable = { ocr_text: 'Tesseract text',
      detection: { rotation: 0, width: 100, height: 100, sections: [], text: 'TrOCR text' } }
    const apple = { ocr_text: 'Apple text',
      detection: { ...portable.detection, text: 'Apple text' } }
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
      .mockResolvedValueOnce(response(portable))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    const file = new File(['image'], 'scan.png', { type: 'image/png' })
    Object.defineProperty(wrapper.get('#document-image').element, 'files', { value: [file] })
    await wrapper.get('#document-image').trigger('change')
    await click(wrapper, 'Preview image')
    const modal = wrapper.getComponent(OcrResultsModal)
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Apple Vision requires macOS' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } }))
    modal.vm.$emit('preview', 'apple')
    await flushPromises()
    expect(modal.props('modelValue')).toBe(true)
    expect(modal.props('backend')).toBe('portable')
    expect(modal.props('error')).toContain('requires macOS')
    expect(modal.props('result')).toEqual(portable.detection)
    fetchMock.mockResolvedValueOnce(response(apple))
    modal.vm.$emit('preview', 'apple')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith(
      '/api/libraries/lib/documents/doc/image/preview/apple',
      expect.objectContaining({ method: 'POST' }))
    expect(modal.props('backend')).toBe('apple')
    expect(modal.props('ocrText')).toBe('Apple text')
    fetchMock.mockResolvedValueOnce(response(portable))
    modal.vm.$emit('preview', 'portable')
    await flushPromises()
    expect(modal.props('backend')).toBe('portable')
    fetchMock.mockResolvedValueOnce(response(apple))
    modal.vm.$emit('preview', 'apple')
    await flushPromises()
    fetchMock.mockResolvedValueOnce(response({ ...document, has_image: true, ocr_text: 'Apple text' }))
    await click(wrapper, 'Save image')
    const body = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1].body as FormData
    expect(body.get('ocr_text')).toBe('Apple text')
    expect(body.get('image')).toBe(file)
    wrapper.unmount()
  })
  it('views, edits, creates and removes libraries and documents', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    fetchMock.mockResolvedValueOnce(response({ ...library, documents: [document] }))
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    expect(wrapper.get<HTMLTextAreaElement>('#document-description').element.value).toBe('Instructions')
    expect(wrapper.get<HTMLTextAreaElement>('#document-ocr').element.value).toBe('Text')
    await wrapper.get('#document-name').setValue('Updated')
    fetchMock.mockResolvedValueOnce(response({ ...document, name: 'Updated' }))
    await wrapper.findAll('form')[1]!.trigger('submit')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib/documents/doc',
      expect.objectContaining({ method: 'PATCH', body: JSON.stringify({
        name: 'Updated', description: 'Instructions', ocr_text: 'Text',
      }) }))
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await click(wrapper, 'Delete document')
    expect(wrapper.text()).toContain('No documents yet.')
    await click(wrapper, 'Add document')
    await wrapper.get('#document-name').setValue('New')
    fetchMock.mockResolvedValueOnce(response({ ...document, name: 'New' }))
    await wrapper.findAll('form')[1]!.trigger('submit')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib/documents/',
      expect.objectContaining({ method: 'POST' }))
    await wrapper.get('#library-name').setValue('Renamed')
    fetchMock.mockResolvedValueOnce(response({ ...library, name: 'Renamed' }))
    await wrapper.findAll('form')[0]!.trigger('submit')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib',
      expect.objectContaining({ method: 'PATCH' }))
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await click(wrapper, 'Delete library')
    expect(wrapper.text()).toContain('No libraries yet.')
    await wrapper.get('#library-name').setValue('Created')
    fetchMock.mockResolvedValueOnce(response({ ...library, name: 'Created' }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/',
      expect.objectContaining({ method: 'POST', body: '{"name":"Created"}' }))
    wrapper.unmount()
  })

  it('preserves edits on failure and cancels destructive operations', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Delete library')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    await wrapper.get('#library-name').setValue('Draft')
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 500 }))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLInputElement>('#library-name').element.value).toBe('Draft')
    expect(wrapper.get('fieldset').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('uploads an image, displays OCR results, and removes the image', async () => {
    const createUrl = vi.fn().mockReturnValue('blob:preview')
    const revokeUrl = vi.fn()
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = createUrl
      static revokeObjectURL = revokeUrl
    })
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    const file = new File(['image'], 'scan.png', { type: 'image/png' })
    Object.defineProperty(wrapper.get('#document-image').element, 'files', { value: [file] })
    fetchMock.mockResolvedValueOnce(response({
      ocr_text: 'Scanned text',
      detection: { rotation: 0, width: 100, height: 100, sections: [], text: '' },
    }))
    await wrapper.get('#document-image').trigger('change')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    await click(wrapper, 'Preview image')
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib/documents/doc/image/preview',
      expect.objectContaining({ method: 'POST', body: expect.any(FormData) }))
    expect(wrapper.get<HTMLTextAreaElement>('#document-ocr').element.value).toBe('Text')
    const modal = wrapper.getComponent(OcrResultsModal)
    expect(modal.props('modelValue')).toBe(true)
    expect(modal.props('source')).toBe('blob:preview')
    expect(modal.props('result').sections).toEqual([])
    expect(wrapper.find('img.document-image').exists()).toBe(false)
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 500 }))
    await click(wrapper, 'Save image')
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLTextAreaElement>('#document-ocr').element.value).toBe('Text')
    expect(revokeUrl).not.toHaveBeenCalled()
    expect(wrapper.findAll('button').find(button => button.text() === 'Save image')!.attributes('disabled')).toBeUndefined()
    fetchMock.mockResolvedValueOnce(response({ ...document, has_image: true, ocr_text: 'Scanned text' }))
    await click(wrapper, 'Save image')
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib/documents/doc/image',
      expect.objectContaining({ method: 'PUT' }))
    const savedBody = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1].body as FormData
    expect(savedBody.get('ocr_text')).toBe('Scanned text')
    expect(savedBody.get('image')).toBe(file)
    expect(wrapper.get<HTMLTextAreaElement>('#document-ocr').element.value).toBe('Scanned text')
    expect(revokeUrl).toHaveBeenCalledWith('blob:preview')
    expect(wrapper.get('img.document-image').attributes('src')).toContain('/lib/documents/doc/image')
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await click(wrapper, 'Remove image')
    expect(wrapper.find('img.document-image').exists()).toBe(false)
    expect(fetchMock).toHaveBeenLastCalledWith('/api/libraries/lib/documents/doc/image',
      { method: 'DELETE' })
    wrapper.unmount()
  })

  it('locks controls and prevents duplicate submissions until a request finishes', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(response([]))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await wrapper.get('#library-name').setValue('Pending')
    let finish!: (response: Response) => void
    fetchMock.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await wrapper.get('form').trigger('submit')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    finish(response({ ...library, name: 'Pending' }))
    await flushPromises()
    expect(wrapper.get('fieldset').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('opens the overlay only after successful preview and sends the selected rotation', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    await wrapper.get('#image-rotation').setValue(-90)
    Object.defineProperty(wrapper.get('#document-image').element, 'files', {
      value: [new File(['image'], 'scan.png', { type: 'image/png' })],
    })
    let finish!: (response: Response) => void
    fetchMock.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    await wrapper.get('#document-image').trigger('change')
    await click(wrapper, 'Preview image')
    expect(wrapper.findComponent(OcrResultsModal).exists()).toBe(false)
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    const options = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1] as RequestInit
    expect((options.body as FormData).get('rotation')).toBe('-90')
    finish(new Response(null, { status: 500 }))
    await flushPromises()
    expect(wrapper.findComponent(OcrResultsModal).exists()).toBe(false)
    expect(wrapper.get('[role="alert"]').text()).toContain('HTTP 500')
    expect(wrapper.get<HTMLTextAreaElement>('#document-ocr').element.value).toBe('Text')
    wrapper.unmount()
  })

  it('invalidates previews when rotation, file, or document changes', async () => {
    const revokeUrl = vi.fn()
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = vi.fn().mockReturnValue('blob:preview')
      static revokeObjectURL = revokeUrl
    })
    const fetchMock = vi.fn().mockResolvedValueOnce(response([library]))
      .mockResolvedValueOnce(response({ ...library, documents: [document] }))
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(LibrariesView)
    await flushPromises()
    await click(wrapper, 'Manuals')
    await click(wrapper, 'Guide')
    const input = wrapper.get('#document-image')
    Object.defineProperty(input.element, 'files', {
      configurable: true, value: [new File(['image'], 'scan.png')],
    })
    await input.trigger('change')
    const previewResult = { ocr_text: '', detection: { rotation: 0, width: 100, height: 100, sections: [], text: '' } }
    for (const reset of [
      () => wrapper.get('#image-rotation').setValue(-90),
      () => input.trigger('change'),
      () => click(wrapper, 'Add document'),
    ]) {
      fetchMock.mockResolvedValueOnce(response(previewResult))
      await click(wrapper, 'Preview image')
      expect(wrapper.getComponent(OcrResultsModal).props('modelValue')).toBe(true)
      await reset()
      await flushPromises()
      expect(wrapper.findComponent(OcrResultsModal).exists()).toBe(false)
      const save = wrapper.findAll('button').find(button => button.text() === 'Save image')
      expect(!save || save.attributes('disabled') !== undefined).toBe(true)
    }
    expect(revokeUrl).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })
})
