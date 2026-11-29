<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { BButton } from 'bootstrap-vue-next'
import type { Library, LibraryDetail, LibraryDocument, ImagePreviewResult, OcrPageResult, OcrBackend } from '@/types/library'
import OcrResultsModal from '@/components/OcrResultsModal.vue'

const baseUrl = '/api/libraries'
const libraries = ref<Library[]>([])
const selectedLibrary = ref<LibraryDetail | null>(null)
const selectedDocument = ref<LibraryDocument | null>(null)
const libraryName = ref('')
const documentDraft = ref({ name: '', description: '', ocr_text: '' })
const busy = ref(false)
const error = ref('')
const imageVersion = ref(0)
const rotation = ref(0)
const detection = ref<OcrPageResult | null>(null)
const detectionSource = ref('')
const detectionName = ref('')
const showDetection = ref(false)
const pendingImage = ref<File | null>(null)
const preview = ref<ImagePreviewResult | null>(null)
const previewBackend = ref<OcrBackend>('portable')
const initialBackend = ref<OcrBackend>('portable')

function clearPreview() {
  showDetection.value = false
  detection.value = null
  preview.value = null
  if (detectionSource.value) URL.revokeObjectURL(detectionSource.value)
  detectionSource.value = ''
}

function clearPendingImage() {
  clearPreview()
  pendingImage.value = null
}

watch(rotation, clearPreview)
watch(initialBackend, clearPreview)
onBeforeUnmount(clearPreview)

function request<T>(path: string, options?: RequestInit): Promise<T>
async function request(path: string, options?: RequestInit): Promise<unknown> {
  const response = await fetch(`${baseUrl}${path}`, options)
  if (!response.ok) {
    const failure = response.headers.get('content-type')?.includes('application/json')
      ? await response.json() : null
    const detail = typeof failure?.detail === 'string' ? ` ${failure.detail}` : ''
    throw new Error(`Library request failed (HTTP ${response.status}).${detail}`)
  }
  return response.status === 204 ? undefined : await response.json()
}

async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Unable to update libraries.'
  } finally {
    busy.value = false
  }
}

function jsonOptions(method: string, data: object): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

function newDocument() {
  clearPendingImage()
  selectedDocument.value = null
  documentDraft.value = { name: '', description: '', ocr_text: '' }
}

function newLibrary() {
  selectedLibrary.value = null
  libraryName.value = ''
  newDocument()
}

function editDocument(document: LibraryDocument) {
  clearPendingImage()
  selectedDocument.value = document
  documentDraft.value = {
    name: document.name, description: document.description ?? '', ocr_text: document.ocr_text ?? '',
  }
  imageVersion.value++
}

async function openLibrary(id: string) {
  await perform(async () => {
    const library = await request<LibraryDetail>(`/${id}`)
    selectedLibrary.value = library
    libraryName.value = library.name
    newDocument()
  })
}

async function saveLibrary() {
  await perform(async () => {
    if (!libraryName.value.trim()) throw new Error('Enter a library name.')
    const existing = selectedLibrary.value
    const library = await request<Library>(existing ? `/${existing.id}` : '/',
      jsonOptions(existing ? 'PATCH' : 'POST', { name: libraryName.value.trim() }))
    const index = libraries.value.findIndex(item => item.id === library.id)
    if (index < 0) libraries.value.push(library)
    else libraries.value[index] = library
    selectedLibrary.value = { ...library, documents: existing?.documents ?? [] }
    libraryName.value = library.name
  })
}

async function removeLibrary() {
  const library = selectedLibrary.value
  if (!library || !window.confirm(`Delete "${library.name}" and all its documents?`)) return
  await perform(async () => {
    await request<void>(`/${library.id}`, { method: 'DELETE' })
    libraries.value = libraries.value.filter(item => item.id !== library.id)
    newLibrary()
  })
}

async function saveDocument() {
  const library = selectedLibrary.value
  if (!library) return
  await perform(async () => {
    if (!documentDraft.value.name.trim()) throw new Error('Enter a document name.')
    const existing = selectedDocument.value
    const document = await request<LibraryDocument>(
      `/${library.id}/documents/${existing?.id ?? ''}`,
      jsonOptions(existing ? 'PATCH' : 'POST', {
        name: documentDraft.value.name.trim(),
        description: documentDraft.value.description || null,
        ocr_text: documentDraft.value.ocr_text || null,
      }))
    const index = library.documents.findIndex(item => item.id === document.id)
    if (index < 0) library.documents.push(document)
    else library.documents[index] = document
    editDocument(document)
  })
}

async function removeDocument() {
  const library = selectedLibrary.value
  const document = selectedDocument.value
  if (!library || !document || !window.confirm(`Delete document "${document.name}"?`)) return
  await perform(async () => {
    await request<void>(`/${library.id}/documents/${document.id}`, { method: 'DELETE' })
    library.documents = library.documents.filter(item => item.id !== document.id)
    newDocument()
  })
}

function selectImage(event: Event) {
  clearPendingImage()
  const input = event.target instanceof HTMLInputElement ? event.target : null
  const file = input?.files?.[0]
  if (file) {
    if (file.size > 10 * 1024 * 1024) error.value = 'Image exceeds 10 MiB.'
    else { pendingImage.value = file; error.value = '' }
  }
  if (input) input.value = ''
}

async function previewImage(backend: OcrBackend = 'portable') {
  const library = selectedLibrary.value
  const document = selectedDocument.value
  const file = pendingImage.value
  if (!library || !document || !file || busy.value) return
  await perform(async () => {
    const body = new FormData()
    body.append('image', file)
    body.append('rotation', String(rotation.value))
    const suffix = { portable: '', apple: '/apple', 'apple-easyocr': '/apple/easyocr' }[backend]
    const result = await request<ImagePreviewResult>(
      `/${library.id}/documents/${document.id}/image/preview${suffix}`,
      { method: 'POST', body })
    if (detectionSource.value) URL.revokeObjectURL(detectionSource.value)
    detectionSource.value = URL.createObjectURL(file)
    preview.value = result
    previewBackend.value = backend
    detection.value = result.detection
    detectionName.value = document.name
    showDetection.value = true
  })
}

async function saveImage() {
  const library = selectedLibrary.value
  const document = selectedDocument.value
  const file = pendingImage.value
  const result = preview.value
  if (!library || !document || !file || !result) return
  await perform(async () => {
    const body = new FormData()
    body.append('image', file)
    body.append('ocr_text', result.ocr_text)
    const updated = await request<LibraryDocument>(
      `/${library.id}/documents/${document.id}/image`, { method: 'PUT', body })
    library.documents = library.documents.map(item => item.id === updated.id ? updated : item)
    editDocument(updated)
  })
}

async function removeImage() {
  const library = selectedLibrary.value
  const document = selectedDocument.value
  if (!library || !document) return
  await perform(async () => {
    const path = `/${library.id}/documents/${document.id}/image`
    await request<void>(path, { method: 'DELETE' })
    document.has_image = false
    imageVersion.value++
    clearPendingImage()
  })
}

onMounted(() => perform(async () => { libraries.value = await request<Library[]>('/') }))
</script>

<template>
  <main class="libraries-page">
    <h1>Libraries</h1>
    <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
    <p v-if="busy" role="status">Loading or saving...</p>
    <fieldset :disabled="busy">
      <BButton variant="outline-primary" @click="newLibrary">Add library</BButton>
      <BButton variant="outline-secondary" class="ms-2"
        @click="perform(async () => { libraries = await request<Library[]>('/') })">Refresh libraries</BButton>
      <ul class="library-list">
        <li v-for="library in libraries" :key="library.id">
          <BButton variant="link" :aria-pressed="selectedLibrary?.id === library.id"
            @click="openLibrary(library.id)">{{ library.name }}</BButton>
        </li>
      </ul>
      <p v-if="!libraries.length && !busy">No libraries yet.</p>
      <form @submit.prevent="saveLibrary">
        <h2>{{ selectedLibrary ? 'Edit library' : 'New library' }}</h2>
        <label for="library-name" class="form-label">Library name</label>
        <input id="library-name" v-model="libraryName" class="form-control" required />
        <BButton type="submit" variant="primary" class="mt-2">Save library</BButton>
        <BButton v-if="selectedLibrary" variant="outline-danger" class="mt-2 ms-2"
          @click="removeLibrary">Delete library</BButton>
      </form>
      <section v-if="selectedLibrary">
        <h2>Documents in {{ selectedLibrary.name }}</h2>
        <BButton variant="outline-primary" @click="newDocument">Add document</BButton>
        <ul>
          <li v-for="document in selectedLibrary.documents" :key="document.id">
            <BButton variant="link" :aria-pressed="selectedDocument?.id === document.id"
              @click="editDocument(document)">{{ document.name }}</BButton>
          </li>
        </ul>
        <p v-if="!selectedLibrary.documents.length">No documents yet.</p>
        <form @submit.prevent="saveDocument">
          <h3>{{ selectedDocument ? 'Edit document' : 'New document' }}</h3>
          <label for="document-name" class="form-label">Document name</label>
          <input id="document-name" v-model="documentDraft.name" class="form-control" required />
          <label for="document-description" class="form-label mt-2">Description</label>
          <textarea id="document-description" v-model="documentDraft.description" class="form-control" rows="3" />
          <label for="document-ocr" class="form-label mt-2">OCR text</label>
          <textarea id="document-ocr" v-model="documentDraft.ocr_text" class="form-control" rows="6" />
          <BButton type="submit" variant="primary" class="mt-2">Save document</BButton>
          <BButton v-if="selectedDocument" variant="outline-danger" class="mt-2 ms-2"
            @click="removeDocument">Delete document</BButton>
        </form>
        <div v-if="selectedDocument" class="mt-3">
          <label for="document-image" class="form-label">Select image (up to 10 MiB)</label>
          <label for="image-rotation" class="form-label">Rotate for text detection</label>
          <select id="image-rotation" v-model.number="rotation" class="form-select">
            <option :value="0">No rotation</option>
            <option :value="-90">90 degrees clockwise</option>
            <option :value="90">90 degrees counterclockwise</option>
            <option :value="180">180 degrees</option>
          </select>
          <label for="image-ocr-backend" class="form-label">Preview OCR engine</label>
          <select id="image-ocr-backend" v-model="initialBackend" class="form-select">
            <option value="portable">EasyOCR + TrOCR (with Tesseract)</option>
            <option value="apple">Apple Vision (macOS server)</option>
            <option value="apple-easyocr">EasyOCR + Apple Vision (macOS server)</option>
          </select>
          <input id="document-image" type="file" accept="image/*" class="form-control" @change="selectImage" />
          <p v-if="pendingImage">{{ pendingImage.name }} (not saved)</p>
          <BButton :disabled="!pendingImage" variant="outline-primary" class="mt-2"
            @click="previewImage(initialBackend)">Preview image</BButton>
          <BButton :disabled="!preview" variant="primary" class="mt-2 ms-2"
            @click="saveImage">Save image</BButton>
          <template v-if="selectedDocument.has_image">
            <img :src="`${baseUrl}/${selectedLibrary.id}/documents/${selectedDocument.id}/image?v=${imageVersion}`"
              :alt="selectedDocument.name" class="document-image"
              @error="error = 'Unable to load document image.'" />
            <BButton variant="outline-danger" @click="removeImage">Remove image</BButton>
          </template>
        </div>
      </section>
    </fieldset>
    <OcrResultsModal v-if="detection" v-model="showDetection" :result="detection"
      :source="detectionSource" :name="detectionName" :ocr-text="preview?.ocr_text"
      :backend="previewBackend" :busy="busy" :error="error" @preview="previewImage" />
  </main>
</template>

<style scoped>
.libraries-page { min-width: 0; padding: 1rem; }
fieldset { min-width: 0; }
section { margin-top: 2rem; }
.document-image { display: block; max-width: 100%; max-height: 400px; margin: 1rem 0; }
</style>
