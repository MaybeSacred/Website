<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { BButton, BFormInput, BFormSelect, BFormTextarea } from 'bootstrap-vue-next'
import type { HomeObjectDefinition, MapSymbol } from '@/types/homeObjectDefinition'
import { planterColors } from '@/utils/planterColors'

const props = defineProps<{ definitions: HomeObjectDefinition[]; loading: boolean; loadError: string; definitionId?: string }>()
const emit = defineEmits<{ close: []; saved: [definition: HomeObjectDefinition]; deleted: [id: string]; reload: []; selected: [id: string] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const nameDialog = ref<HTMLDialogElement | null>(null)
const deleteDialog = ref<HTMLDialogElement | null>(null)
const deleteTarget = ref<HomeObjectDefinition | null>(null)
const deleteError = ref('')
const nameDialogPosition = ref({ left: '50vw', top: '50vh', maxWidth: 'calc(100vw - 2rem)' })
let parentObserver: ResizeObserver | undefined
function centerNameDialog() {
  if (!dialog.value) return
  const bounds = dialog.value.getBoundingClientRect()
  nameDialogPosition.value = {
    left: `${bounds.left + bounds.width / 2}px`,
    top: `${bounds.top + bounds.height / 2}px`,
    maxWidth: `${Math.max(0, bounds.width - 32)}px`,
  }
}
const selectedId = ref(props.definitionId ?? props.definitions[0]?.id ?? '')
watch(() => props.definitionId, id => { if (id) selectedId.value = id })
watch(selectedId, id => { emit('selected', id) })
const selected = computed(() => props.definitions.find(item => item.id === selectedId.value))
const newName = ref('')
const busy = ref(false)
const error = ref('')
const createError = ref('')
const status = ref('')
const draft = ref({
  name: '', description: '', descriptiveImage: '', urls: [] as string[],
  symbolType: 'none', color: '#FF016372', image: '',
})
const imageVersion = ref(0)
const descriptiveImageVersion = ref(0)
const newUrl = ref('')
const colorOptions = [
  ...planterColors,
  { value: '#FFF20D0D', text: 'Red' },
  { value: '#FF0D0DF2', text: 'Blue' },
  { value: '#FF0DF20D', text: 'Green' },
]
const symbolColorOptions = computed(() => colorOptions.some(option => option.value === draft.value.color.toUpperCase())
  ? colorOptions : [...colorOptions, { value: draft.value.color, text: `Current (${draft.value.color})` }])

watch(selected, definition => {
  if (!definition) return
  draft.value = {
    name: definition.name, description: definition.description ?? '',
    descriptiveImage: definition.descriptive_image ?? '', urls: [...definition.urls],
    symbolType: definition.symbol?.type ?? 'none',
    color: definition.symbol && definition.symbol.type !== 'image' ? definition.symbol.color : '#FF016372',
    image: definition.symbol?.type === 'image' ? definition.symbol.image : '',
  }
  error.value = ''
  status.value = ''
  newUrl.value = ''
}, { immediate: true })
watch(() => props.definitions, definitions => {
  if (!selectedId.value && definitions[0]) selectedId.value = definitions[0].id
})

const previewColor = computed(() => {
  if (!/^#[0-9a-f]{8}$/i.test(draft.value.color)) return 'transparent'
  return `#${draft.value.color.slice(3)}${draft.value.color.slice(1, 3)}`
})
const symbolOptions = [
  { value: 'none', text: 'None' }, { value: 'square', text: 'Square' },
  { value: 'circle', text: 'Circle' }, { value: 'star', text: 'Star' },
  { value: 'image', text: 'Custom image' },
]
const baseUrl = '/api/home-object-definitions/'

function addUrl() {
  error.value = ''
  let url: URL
  try {
    url = new URL(newUrl.value.trim())
  } catch {
    error.value = 'Enter a valid HTTP(S) link.'
    return
  }
  if (!['http:', 'https:'].includes(url.protocol)) {
    error.value = 'Enter a valid HTTP(S) link.'
    return
  }
  if (draft.value.urls.includes(url.href)) {
    error.value = 'This link is already added.'
    return
  }
  draft.value.urls.push(url.href)
  newUrl.value = ''
}

async function request(url: string, init: RequestInit): Promise<HomeObjectDefinition> {
  const response = await fetch(url, init)
  if (!response.ok) {
    let detail = ''
    if (response.headers.get('content-type')?.includes('application/json')) {
      const body: { detail?: unknown } = await response.json()
      if (typeof body.detail === 'string') detail = ` ${body.detail}`
    }
    throw new Error(`Unable to save definition (HTTP ${response.status}).${detail}`)
  }
  return await response.json()
}

function openCreate() {
  newName.value = ''
  createError.value = ''
  centerNameDialog()
  nameDialog.value?.showModal()
}

function openDelete() {
  if (busy.value || !selected.value) return
  deleteTarget.value = selected.value
  deleteError.value = ''
  centerNameDialog()
  deleteDialog.value?.showModal()
}

function cancelDelete() {
  if (busy.value) return
  deleteDialog.value?.close()
  deleteTarget.value = null
}

async function deleteDefinition() {
  const target = deleteTarget.value
  if (busy.value || !target) return
  busy.value = true
  deleteError.value = ''
  try {
    const response = await fetch(`${baseUrl}${encodeURIComponent(target.id)}`, { method: 'DELETE' })
    if (!response.ok) {
      let detail = ''
      if (response.headers.get('content-type')?.includes('application/json')) {
        const body: { detail?: unknown } = await response.json()
        if (typeof body.detail === 'string') detail = ` ${body.detail}`
      }
      throw new Error(`Unable to delete definition (HTTP ${response.status}).${detail}`)
    }
    emit('deleted', target.id)
    selectedId.value = props.definitions.find(item => item.id !== target.id)?.id ?? ''
    deleteDialog.value?.close()
    deleteTarget.value = null
    await nextTick()
    status.value = 'Definition deleted.'
  } catch (cause) {
    deleteError.value = cause instanceof Error ? cause.message : 'Unable to delete definition.'
  } finally {
    busy.value = false
  }
}

async function create() {
  if (busy.value || !newName.value.trim()) return
  busy.value = true
  createError.value = ''
  try {
    const definition = await request(baseUrl, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: newName.value.trim(),
        symbol: { type: 'square', color: '#FF0D0DF2' },
      }),
    })
    emit('saved', definition)
    selectedId.value = definition.id
    nameDialog.value?.close()
  } catch (cause) {
    createError.value = cause instanceof Error ? cause.message : 'Unable to create definition.'
  } finally {
    busy.value = false
  }
}

async function save() {
  if (busy.value || !selected.value) return
  let symbol: MapSymbol | null = null
  const type = draft.value.symbolType
  if (type === 'image') {
    symbol = { type, image: draft.value.image }
  } else if (type === 'square' || type === 'circle' || type === 'star') {
    if (!/^#[0-9a-f]{8}$/i.test(draft.value.color)) {
      error.value = 'Enter a color in #AARRGGBB format.'
      return
    }
    symbol = { type, color: draft.value.color }
  }
  busy.value = true
  error.value = ''
  status.value = ''
  try {
    const definition = await request(`${baseUrl}${encodeURIComponent(selected.value.id)}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: draft.value.name.trim(), description: draft.value.description || null,
        ...(draft.value.descriptiveImage !== (selected.value.descriptive_image ?? '')
          ? { descriptive_image: draft.value.descriptiveImage || null } : {}),
        urls: [...draft.value.urls],
        ...(JSON.stringify(symbol) !== JSON.stringify(selected.value.symbol) ? { symbol } : {}),
      }),
    })
    emit('saved', definition)
    await nextTick()
    status.value = 'Definition saved.'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Unable to save definition.'
  } finally {
    busy.value = false
  }
}

async function upload(event: Event, kind: 'symbol' | 'descriptive' = 'symbol') {
  const input = event.target
  if (!(input instanceof HTMLInputElement) || !input.files?.[0] || !selected.value || busy.value) return
  const file = input.files[0]
  if (file.size > 10 * 1024 * 1024) {
    error.value = 'Image exceeds 10 MiB.'
    input.value = ''
    return
  }
  busy.value = true
  error.value = ''
  status.value = ''
  try {
    const data = new FormData()
    data.append('image', file)
    const definition = await request(`${baseUrl}${encodeURIComponent(selected.value.id)}/${kind}-image`, {
      method: 'PUT', body: data,
    })
    // Preserve unrelated unsaved fields when replacing a saved image.
    const pending = { ...draft.value }
    emit('saved', definition)
    await nextTick()
    if (kind === 'symbol') {
      draft.value = { ...pending, symbolType: 'image', image: definition.symbol?.type === 'image' ? definition.symbol.image : '' }
      imageVersion.value++
    } else {
      draft.value = { ...pending, descriptiveImage: definition.descriptive_image ?? '' }
      descriptiveImageVersion.value++
    }
    status.value = kind === 'symbol' ? 'Symbol image uploaded.' : 'Descriptive image uploaded.'
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Unable to upload image.'
  } finally {
    busy.value = false
    input.value = ''
  }
}

function close() {
  if (busy.value || deleteTarget.value) return
  dialog.value?.close()
  emit('close')
}
onMounted(() => {
  dialog.value?.showModal()
  if (selectedId.value) emit('selected', selectedId.value)
  window.addEventListener('resize', centerNameDialog)
  if (typeof ResizeObserver !== 'undefined' && dialog.value) {
    parentObserver = new ResizeObserver(centerNameDialog)
    parentObserver.observe(dialog.value)
  }
})
onUnmounted(() => {
  window.removeEventListener('resize', centerNameDialog)
  parentObserver?.disconnect()
})
</script>

<template>
  <dialog ref="dialog" class="definitions-dialog" aria-labelledby="definitions-title" @cancel.prevent="close">
    <header class="d-flex justify-content-between align-items-center gap-3 mb-3">
      <h2 id="definitions-title" class="h5">Home object definitions</h2>
      <BButton :disabled="busy" variant="outline-secondary" @click="close">Close</BButton>
    </header>
    <p v-if="loading" role="status">Loading definitions...</p>
    <div v-if="loadError" role="alert">
      {{ loadError }}
      <BButton :disabled="busy || loading" @click="emit('reload')">Retry loading definitions</BButton>
    </div>
    <p v-if="!loading && !loadError && selectedId && !selected" role="alert">Definition not found.</p>
    <div class="definitions-layout">
      <nav aria-label="Definitions">
        <BButton variant="primary" :disabled="busy || loading || !!loadError" @click="openCreate">Add definition</BButton>
        <ul class="list-unstyled mt-3">
          <li v-for="definition in definitions" :key="definition.id">
            <BButton class="w-100 mb-1 text-start" :variant="selectedId === definition.id ? 'primary' : 'outline-secondary'"
              :aria-pressed="selectedId === definition.id" :disabled="busy" @click="selectedId = definition.id">
              {{ definition.name }}
            </BButton>
          </li>
        </ul>
      </nav>
      <section aria-label="Definition details">
        <p v-if="!selected">Select a definition or add a new one.</p>
        <form v-else @submit.prevent="save">
          <fieldset :disabled="busy">
            <label for="definition-name">Name</label>
            <BFormInput id="definition-name" v-model="draft.name" required />
            <label for="definition-description">Description</label>
            <BFormTextarea id="definition-description" v-model="draft.description" />
            <label for="definition-image">Descriptive image URL</label>
            <BFormInput id="definition-image" v-model="draft.descriptiveImage" type="url" />
            <label for="definition-image-upload">Or upload descriptive image</label>
            <input id="definition-image-upload" class="form-control" type="file" accept="image/*" @change="upload($event, 'descriptive')" />
            <img v-if="draft.descriptiveImage" :key="descriptiveImageVersion" :src="draft.descriptiveImage" alt="Definition descriptive image" class="descriptive-image"
              @error="error = 'Unable to load descriptive image.'" />
            <h3 class="h6 mt-3">Links</h3>
            <ul class="definition-links">
              <li v-for="(url, index) in draft.urls" :key="url" class="d-flex align-items-center gap-2 mb-2">
                <a :href="url" target="_blank" rel="noopener noreferrer">{{ url }}</a>
                <BButton type="button" variant="outline-danger" size="sm" :aria-label="`Remove link ${index + 1}`"
                  @click="draft.urls.splice(index, 1)">Remove</BButton>
              </li>
            </ul>
            <label for="definition-new-url">New link URL</label>
            <BFormInput id="definition-new-url" v-model="newUrl" @keydown.enter.prevent="addUrl" />
            <BButton type="button" class="mt-2" :disabled="!newUrl.trim()" @click="addUrl">Add link</BButton>
            <label for="definition-symbol">Map symbol</label>
            <BFormSelect id="definition-symbol" v-model="draft.symbolType" :options="symbolOptions" />
            <template v-if="draft.symbolType !== 'none' && draft.symbolType !== 'image'">
              <label for="definition-color">Symbol color (#AARRGGBB)</label>
              <BFormSelect id="definition-color" v-model="draft.color" :options="symbolColorOptions" />
            </template>
            <template v-if="draft.symbolType === 'image'">
              <label for="definition-symbol-url">Symbol image URL</label>
              <BFormInput id="definition-symbol-url" v-model="draft.image" type="url" required />
              <label for="definition-symbol-upload">Upload symbol image</label>
              <input id="definition-symbol-upload" class="form-control" type="file" accept="image/*" @change="upload" />
            </template>
            <div class="my-3" aria-label="Symbol preview">
              <img v-if="draft.symbolType === 'image' && draft.image"
                :key="imageVersion" :src="draft.image"
                alt="Symbol preview" class="symbol-preview" @error="error = 'Unable to load symbol image.'" />
              <svg v-else-if="draft.symbolType !== 'none' && draft.symbolType !== 'image'" class="symbol-preview"
                viewBox="0 0 32 32" role="img" aria-label="Symbol preview" :fill="previewColor">
                <rect v-if="draft.symbolType === 'square'" x="2" y="2" width="28" height="28" />
                <circle v-else-if="draft.symbolType === 'circle'" cx="16" cy="16" r="14" />
                <polygon v-else points="16,1 20,11 31,12 23,20 25,31 16,25 7,31 9,20 1,12 12,11" />
              </svg>
            </div>
            <BButton type="submit" variant="primary" :disabled="!draft.name.trim()">Save definition</BButton>
            <BButton type="button" variant="outline-danger" class="ms-2" @click="openDelete">Delete definition</BButton>
          </fieldset>
        </form>
        <p v-if="error" class="alert alert-danger mt-3" role="alert">{{ error }}</p>
        <p v-if="busy" role="status">Saving...</p>
        <p v-else-if="status" role="status">{{ status }}</p>
      </section>
    </div>
    <dialog ref="nameDialog" class="name-dialog" :style="nameDialogPosition"
      aria-labelledby="new-definition-title" @cancel.prevent="!busy && nameDialog?.close()">
      <h3 id="new-definition-title" class="h5">New definition</h3>
      <form @submit.prevent="create">
        <label for="new-definition-name">Name</label>
        <BFormInput id="new-definition-name" v-model="newName" required :disabled="busy" />
        <p v-if="createError" role="alert">{{ createError }}</p>
        <BButton type="submit" variant="primary" class="mt-3" :disabled="busy || !newName.trim()">Create definition</BButton>
        <BButton class="mt-3 ms-2" :disabled="busy" @click="nameDialog?.close()">Cancel</BButton>
      </form>
    </dialog>
    <dialog ref="deleteDialog" class="name-dialog" :style="nameDialogPosition"
      aria-labelledby="delete-definition-title" @cancel.prevent="cancelDelete">
      <form @submit.prevent="deleteDefinition">
        <h3 id="delete-definition-title" class="h5">Delete {{ deleteTarget?.name }}?</h3>
        <p>This permanently deletes this definition and its uploaded images.
          Definitions used by home objects cannot be deleted until their associations are removed.</p>
        <p v-if="deleteError" role="alert" class="alert alert-danger">{{ deleteError }}</p>
        <BButton type="submit" variant="danger" :disabled="busy">{{ busy ? 'Deleting...' : 'Delete' }}</BButton>
        <BButton type="button" variant="outline-secondary" class="ms-2" :disabled="busy" @click="cancelDelete">Cancel</BButton>
      </form>
    </dialog>
  </dialog>
</template>

<style scoped>
.definitions-dialog {
  width: min(900px, calc(100vw - 2rem));
  max-height: calc(100dvh - 2rem);
  overflow: auto;
  margin: auto;
  padding: 1.25rem;
  background: var(--color-background);
  color: var(--color-text);
}
.definitions-layout { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 1.5rem; }
.name-dialog {
  position: fixed;
  inset: auto;
  margin: 0;
  transform: translate(-50%, -50%);
  max-height: calc(100dvh - 2rem);
  overflow: auto;
}
label { display: block; margin-top: 0.75rem; }
.descriptive-image { display: block; max-width: 100%; max-height: 200px; margin-top: 0.75rem; object-fit: contain; }
.symbol-preview { display: block; width: 32px; height: 32px; object-fit: contain; }
.definition-links a { overflow-wrap: anywhere; min-width: 0; }
dialog::backdrop { background: rgb(0 0 0 / 45%); }
@media (max-width: 600px) { .definitions-layout { grid-template-columns: minmax(0, 1fr); } }
</style>
