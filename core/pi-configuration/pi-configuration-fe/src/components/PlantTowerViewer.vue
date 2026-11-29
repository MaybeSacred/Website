<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import { BButton, BFormInput, BFormSelect } from 'bootstrap-vue-next'
import type { HomeObject } from '@/types/homeObject'
import type { Plant } from '@/types/plant'
import type { PlantTower, PlantTowerSection } from '@/types/plantTower'
import { planterColors } from '@/utils/planterColors'
import blueTier0 from '@/assets/greenstalk-blue-tier-0.svg?raw'
import blueTier30 from '@/assets/greenstalk-blue-tier-30.svg?raw'
import blueWater from '@/assets/greenstalk-blue-water-container.svg'
import topView from '@/assets/greenstalk-cream-top.svg?raw'

const props = defineProps<{ homeObject: HomeObject }>()
const emit = defineEmits<{ close: []; updated: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const tower = ref<PlantTower | null>(null)
const selectedIndex = ref(0)
const selectedSection = computed(() => tower.value?.sections[selectedIndex.value])
const selectedSlotIndex = ref(0)
const multiSelect = ref(false)
const selectedSlots = ref<{ section: number; slot: number }[]>([])
const slotSelected = (slot: number) => multiSelect.value
  ? selectedSlots.value.some(target => target.section === selectedIndex.value && target.slot === slot)
  : selectedSlotIndex.value === slot
function toggleMultiSelect() {
  if (saving.value) return
  multiSelect.value = !multiSelect.value
  selectedSlots.value = []
  resetPlantEditor()
}
function selectAllSlots() {
  if (saving.value) return
  selectedSlots.value = [
    ...selectedSlots.value.filter(target => target.section !== selectedIndex.value),
    ...pockets.map((_, slot) => ({ section: selectedIndex.value, slot })),
  ]
}
const selectedSlot = computed(() => selectedSection.value?.plant_slots[selectedSlotIndex.value])
const plants = ref<HomeObject[]>([])
const plantRecords = ref<Plant[]>([])
const plantedDate = ref('')
const expectedHarvestDate = ref('')
const pendingPlants = new Map<string, { homeObject: HomeObject; plant?: Plant }>()
const plantObject = (id: string) => {
  const record = plantRecords.value.find(plant => plant.id === id)
  return plants.value.find(object => object.id === record?.home_object_id)
}
const plantName = ref('')
const editingPlantId = ref<string | null>(null)
const removingPlantId = ref<string | null>(null)
const plantRemovalDialog = ref<HTMLDialogElement | null>(null)
watch(removingPlantId, id => {
  if (id) {
    errorMessage.value = ''
    plantRemovalDialog.value?.showModal()
  } else {
    plantRemovalDialog.value?.close()
  }
})
function cancelPlantRemoval() {
  if (!saving.value) removingPlantId.value = null
}
const pocketClipId = useId()
const selectedPlants = computed(() => (selectedSlot.value?.plants ?? []).map(id => ({
  id, name: plantObject(id)?.name ?? 'Plant home object unavailable',
})))
const pocketPlants = computed(() => pockets.map((_, index) =>
  (selectedSection.value?.plant_slots[index]?.plants ?? []).map(id => ({
    id, name: plantObject(id)?.name ?? 'Plant home object unavailable',
  })),
))
const pockets = Array.from({ length: 6 }, (_, index) => {
  const start = (index * 60 - 120) * Math.PI / 180
  const end = (index * 60 - 60) * Math.PI / 180
  const middle = (index * 60 - 90) * Math.PI / 180
  return {
    path: `M ${160 + 16 * Math.cos(start)} ${160 + 16 * Math.sin(start)}
      L ${160 + 160 * Math.cos(start)} ${160 + 160 * Math.sin(start)}
      A 160 160 0 0 1 ${160 + 160 * Math.cos(end)} ${160 + 160 * Math.sin(end)}
      L ${160 + 16 * Math.cos(end)} ${160 + 16 * Math.sin(end)}
      A 16 16 0 0 0 ${160 + 16 * Math.cos(start)} ${160 + 16 * Math.sin(start)} Z`,
    x: 160 + 102 * Math.cos(middle), y: 160 + 102 * Math.sin(middle),
    labelLeft: `${50 + 43 * Math.cos(middle)}%`,
    labelTop: `${50 + 43 * Math.sin(middle)}%`,
  }
})
const loading = ref(true)
const loaded = ref(false)
const saving = ref(false)
const errorMessage = ref('')
const statusMessage = ref('')
const confirmRemoval = ref(false)
const defaultColor = '#FF016372'
const colorOptions = planterColors
const selectedColor = computed(() => selectedSection.value?.color?.toUpperCase() ?? defaultColor)
const sectionColorOptions = computed(() => colorOptions.some(option => option.value === selectedColor.value)
  ? colorOptions : [...colorOptions, { value: selectedColor.value, text: `Current (${selectedColor.value})` }])

function sectionImage(source: string, section: PlantTowerSection) {
  const argb = section.color ?? defaultColor
  const rgb = `#${argb.slice(3).toLowerCase()}`
  const alpha = Number.parseInt(argb.slice(1, 3), 16) / 255
  const shade = (amount: number) => `#${[1, 3, 5].map(index => {
    const channel = Number.parseInt(rgb.slice(index, index + 2), 16)
    return Math.round(amount < 0 ? channel * (1 + amount) : channel + (255 - channel) * amount)
      .toString(16).padStart(2, '0')
  }).join('')}`
  const palette: [string, string, string, string, string] = argb.toUpperCase() === '#FF176381'
    ? ['#153e50', '#176381', '#207c9d', '#238bad', '#61b2c8']
    : argb.toUpperCase() === '#FFB96138'
      ? ['#824326', '#b96138', '#d77e4d', '#e69562', '#f3bb91']
      : [shade(-0.35), rgb, shade(0.12), shade(0.24), shade(0.5)]
  const replacements: Record<string, string> = {
    '#153e50': palette[0], '#176381': palette[1], '#207c9d': palette[2],
    '#238bad': palette[3], '#61b2c8': palette[4],
    '#837c69': palette[0], '#eee8d8': palette[1],
  }
  const svg = source.replace(/#[0-9a-f]{6}/gi, value => replacements[value.toLowerCase()] ?? value)
    .replace('Blue GreenStalk', 'GreenStalk').replace('cream GreenStalk', 'GreenStalk')
    .replace('<svg ', `<svg opacity="${alpha}" `)
  return `data:image/svg+xml,${encodeURIComponent(svg)}`
}

function changeSectionColor(value: unknown) {
  if (!tower.value || !selectedSection.value || typeof value !== 'string'
    || !colorOptions.some(option => option.value === value)) return
  void saveSections(tower.value.sections.map((section, index) => index === selectedIndex.value
    ? { ...section, color: value } : section), selectedIndex.value)
}
const loadController = new AbortController()
const baseUrl = '/api/plant-towers/'

async function checkedResponse(url: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(url, init)
  if (!response.ok) {
    let message = `Unable to ${init?.method ? 'save' : 'load'} plant tower (HTTP ${response.status}).`
    if (response.headers.get('content-type')?.includes('application/json')) {
      const body: { detail?: unknown } = await response.json()
      if (typeof body.detail === 'string') message += ` ${body.detail}`
    }
    throw new Error(message)
  }
  return response
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  return await (await checkedResponse(url, init)).json()
}

async function loadTower() {
  loading.value = true
  loaded.value = false
  errorMessage.value = ''
  try {
    const towers = await request<PlantTower[]>(baseUrl, { signal: loadController.signal })
    const match = towers.find(item => item.parent_home_object === props.homeObject.id)
    tower.value = match
      ? await request<PlantTower>(`${baseUrl}${encodeURIComponent(match.id)}`, { signal: loadController.signal })
      : null
    plants.value = await request<HomeObject[]>('/api/home-objects/', { signal: loadController.signal })
    plantRecords.value = await request<Plant[]>('/api/plants/', { signal: loadController.signal })
    selectedIndex.value = 0
    selectedSlots.value = []
    loaded.value = true
  } catch (error) {
    if (!loadController.signal.aborted) {
      errorMessage.value = error instanceof Error ? error.message : 'Unable to load plant tower.'
    }
  } finally {
    loading.value = false
  }
}

async function saveSections(sections: PlantTowerSection[], nextIndex: number) {
  if (saving.value || !loaded.value) return
  if (pendingPlants.size) {
    errorMessage.value = 'Finish attaching the pending plants before changing the tower layout.'
    return
  }
  saving.value = true
  errorMessage.value = ''
  statusMessage.value = ''
  try {
    const current = tower.value
    const result = await request<PlantTower>(current ? `${baseUrl}${encodeURIComponent(current.id)}` : baseUrl, {
      method: current ? 'PATCH' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(current ? { sections } : { parent_home_object: props.homeObject.id, sections }),
    })
    tower.value = result
    selectedSlots.value = []
    selectedIndex.value = Math.max(0, Math.min(nextIndex, result.sections.length - 1))
    resetPlantEditor()
    confirmRemoval.value = false
    statusMessage.value = 'Tower saved.'
    emit('updated')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Unable to save plant tower.'
  } finally {
    saving.value = false
  }
}

function selectSection(index: number) {
  if (saving.value) return
  selectedIndex.value = index
  selectedSlotIndex.value = 0
  resetPlantEditor()
  confirmRemoval.value = false
}

function resetPlantEditor() {
  plantName.value = ''
  editingPlantId.value = null
  removingPlantId.value = null
}

function selectSlot(index: number) {
  if (saving.value) return
  if (multiSelect.value) {
    const exists = slotSelected(index)
    selectedSlots.value = selectedSlots.value.filter(target =>
      target.section !== selectedIndex.value || target.slot !== index)
    if (!exists) selectedSlots.value.push({ section: selectedIndex.value, slot: index })
  }
  selectedSlotIndex.value = index
  resetPlantEditor()
  confirmRemoval.value = false
}

function editPlant(id: string, name: string) {
  editingPlantId.value = id
  plantName.value = name
  removingPlantId.value = null
}

async function savePlant() {
  if (saving.value || !tower.value || !selectedSection.value || !loaded.value) return
  const name = plantName.value.trim()
  if (!name) {
    errorMessage.value = 'Enter a plant name.'
    return
  }
  if (multiSelect.value && !selectedSlots.value.length) {
    errorMessage.value = 'Select at least one planting slot.'
    return
  }
  saving.value = true
  errorMessage.value = ''
  statusMessage.value = ''
  let createdCount = 0
  try {
    if (editingPlantId.value) {
      const id = editingPlantId.value
      const object = plantObject(id)
      if (!object) throw new Error('Plant home object unavailable. Reload the tower before editing.')
      await checkedResponse(`/api/home-objects/${encodeURIComponent(object.id)}/update`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }),
      })
      object.name = name
      emit('updated')
    } else {
      const targets = multiSelect.value ? [...selectedSlots.value]
        : [{ section: selectedIndex.value, slot: selectedSlotIndex.value }]
      const targetSections = new Set(targets.map(target => target.section))
      // Older towers may have fewer than six configured slots.
      if (tower.value.sections.some((section, index) => targetSections.has(index) && section.plant_slots.length < 6)) {
        const sections = tower.value.sections.map((section, index) => targetSections.has(index)
          ? { ...section, plant_slots: [...section.plant_slots, ...Array.from(
            { length: 6 - section.plant_slots.length }, () => ({ plants: [] }),
          )] } : section)
        tower.value = await request<PlantTower>(`${baseUrl}${encodeURIComponent(tower.value.id)}`, {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sections }),
        })
        emit('updated')
      }
      for (const target of targets) {
        const key = `${target.section}:${target.slot}`
        let pending = pendingPlants.get(key)
        if (!pending) {
          const id = crypto.randomUUID()
          const object: HomeObject = {
            id, name: multiSelect.value ? `${name} (${target.section + 1}.${target.slot + 1})` : name,
            creation_date: '', tags: ['plant'], user_data: {},
            location: { ...props.homeObject.location }, orientation: { ...props.homeObject.orientation },
          }
          await checkedResponse(`/api/home-objects/${id}`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              name: object.name, tags: object.tags, user_data: object.user_data,
              location: object.location, orientation: object.orientation,
            }),
          })
          pending = { homeObject: object }
          pendingPlants.set(key, pending)
          plants.value.push(object)
          emit('updated')
        }
        if (!pending.plant) {
          pending.plant = await request<Plant>('/api/plants/', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              home_object_id: pending.homeObject.id, planted_date: plantedDate.value || null,
              expected_harvest_date: expectedHarvestDate.value || null,
            }),
          })
          plantRecords.value.push(pending.plant)
          emit('updated')
        }
        const plant = pending.plant
        await checkedResponse(slotPlantsUrl(tower.value.id, target.section, target.slot), {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ plant_id: plant.id }),
        })
        pendingPlants.delete(key)
        createdCount++
        tower.value.sections[target.section]!.plant_slots[target.slot]!.plants.push(plant.id)
        selectedSlots.value = selectedSlots.value.filter(item => item.section !== target.section || item.slot !== target.slot)
        emit('updated')
      }
    }
    resetPlantEditor()
    statusMessage.value = multiSelect.value ? `Added ${createdCount} separate plants.` : 'Plant saved.'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Unable to save plant.'
    if (pendingPlants.size) errorMessage.value += ' Created records are retained; retry this slot to finish attaching the existing plant.'
    if (multiSelect.value) {
      errorMessage.value += ` ${createdCount} plants added; ${selectedSlots.value.length} slots remain selected. Retry to add only the remaining plants.`
    }
  } finally {
    saving.value = false
  }
}

function slotPlantsUrl(towerId: string, section = selectedIndex.value, slot = selectedSlotIndex.value) {
  return `${baseUrl}${encodeURIComponent(towerId)}/sections/${section}/slots/${slot}/plants`
}

async function removePlant() {
  if (saving.value || !tower.value || !removingPlantId.value || !selectedSlot.value) return
  saving.value = true
  errorMessage.value = ''
  statusMessage.value = ''
  try {
    const id = removingPlantId.value
    await checkedResponse(`${slotPlantsUrl(tower.value.id)}/${encodeURIComponent(id)}`, { method: 'DELETE' })
    selectedSlot.value.plants = selectedSlot.value.plants.filter(plant => plant !== id)
    resetPlantEditor()
    statusMessage.value = 'Plant removed.'
    emit('updated')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Unable to remove plant.'
  } finally {
    saving.value = false
  }
}

function addSection() {
  if (saving.value || (tower.value?.sections.length ?? 0) >= 10) return
  const sections = [...(tower.value?.sections ?? []), {
    color: defaultColor,
    plant_slots: Array.from({ length: 6 }, () => ({ plants: [] })),
  }]
  void saveSections(sections, sections.length - 1)
}

function moveSection(direction: -1 | 1) {
  if (saving.value || !tower.value || !selectedSection.value) return
  const nextIndex = selectedIndex.value + direction
  if (nextIndex < 0 || nextIndex >= tower.value.sections.length) return
  const sections = [...tower.value.sections]
  const [section] = sections.splice(selectedIndex.value, 1)
  if (!section) return
  sections.splice(nextIndex, 0, section)
  void saveSections(sections, nextIndex)
}

function removeSection(confirmed = false) {
  if (saving.value || !tower.value || !selectedSection.value) return
  if (!confirmed && selectedSection.value.plant_slots.some(slot => slot.plants.length)) {
    confirmRemoval.value = true
    return
  }
  void saveSections(tower.value.sections.filter((_, index) => index !== selectedIndex.value), selectedIndex.value)
}

function close() {
  if (saving.value) return
  loadController.abort()
  dialog.value?.close()
  emit('close')
}

onMounted(() => {
  dialog.value?.showModal()
  void loadTower()
})
onUnmounted(() => loadController.abort())
</script>

<template>
  <dialog ref="dialog" class="tower-dialog" aria-labelledby="tower-title" @cancel.prevent="close">
    <header class="d-flex justify-content-between align-items-center gap-3 mb-3">
      <h2 id="tower-title" class="h5 mb-0">Plant tower: {{ homeObject.name }}</h2>
      <BButton variant="outline-secondary" :disabled="saving" @click="close">Close</BButton>
    </header>
    <p v-if="loading" role="status">Loading plant tower...</p>
    <p v-if="errorMessage && !removingPlantId" role="alert" class="alert alert-danger">{{ errorMessage }}</p>
    <BButton v-if="!loaded && !loading" variant="outline-primary" @click="loadTower">Retry loading tower</BButton>
    <template v-if="loaded">
      <p v-if="!tower">No plant tower is connected. Add a section to create one.</p>
      <p v-else-if="!tower.sections.length">No sections. Add a section to start the tower.</p>
      <p class="small">Sections are ordered from top to bottom. Changes are saved immediately.</p>
      <div class="tower-layout">
        <div class="tower-side-view" aria-label="Plant tower sections">
          <img :src="blueWater" alt="Top watering container" class="water-container" />
          <button v-for="(section, index) in tower?.sections ?? []" :key="index" type="button"
            class="tower-section" :class="{ selected: selectedIndex === index }"
            :aria-label="`View section ${index + 1}`" :aria-pressed="selectedIndex === index"
            :disabled="saving" @click="selectSection(index)">
            <img :src="sectionImage(index % 2 ? blueTier30 : blueTier0, section)" :alt="`Section ${index + 1}, ${index % 2 ? 30 : 0} degree view`" />
            <span>Section {{ index + 1 }}</span>
          </button>
        </div>
        <section v-if="selectedSection" class="section-top-view" aria-labelledby="section-title">
          <h3 id="section-title" class="h5">Section {{ selectedIndex + 1 }}: top-down view</h3>
          <label for="tower-color" class="form-label">Section color</label>
          <BFormSelect id="tower-color" :model-value="selectedColor" class="mb-3"
            :disabled="saving" :options="sectionColorOptions" @update:model-value="changeSectionColor" />
          <div class="d-flex flex-wrap gap-2 mb-2">
            <BButton :aria-pressed="multiSelect" :disabled="saving" variant="outline-primary"
              @click="toggleMultiSelect">Select multiple slots</BButton>
            <template v-if="multiSelect">
              <BButton :disabled="saving" @click="selectAllSlots">Select all slots in section</BButton>
              <BButton :disabled="saving" @click="selectedSlots = []">Clear selection</BButton>
            </template>
          </div>
          <p v-if="multiSelect" role="status">
            {{ selectedSlots.length }} slots selected across sections. One separate plant will be added to each.
          </p>
          <div class="pocket-map">
            <img :src="sectionImage(topView, selectedSection)" :alt="`Top-down view of section ${selectedIndex + 1}`" />
            <svg viewBox="0 0 320 320" class="pocket-overlay" aria-label="Select a plant slot">
              <defs>
                <clipPath :id="pocketClipId">
                  <path d="M100 56 C112 24 132 24 160 24 C188 24 208 24 220 56
                    C254 51 264 68 278 92 C292 116 304 136 280 160
                    C304 184 292 204 278 228 C264 252 254 269 220 264
                    C208 296 188 296 160 296 C132 296 112 296 100 264
                    C66 269 56 252 42 228 C28 204 16 184 40 160
                    C16 136 28 116 42 92 C56 68 66 51 100 56Z" />
                </clipPath>
              </defs>
              <g v-for="(pocket, index) in pockets" :key="index" :clip-path="`url(#${pocketClipId})`">
                <path :d="pocket.path" role="button" :tabindex="saving ? -1 : 0"
                  :aria-label="`Select slot ${index + 1}`" :aria-pressed="slotSelected(index)"
                  :aria-disabled="saving" class="pocket" :class="{ selected: slotSelected(index) }"
                  @click="selectSlot(index)" @keydown.enter.prevent="selectSlot(index)"
                  @keydown.space.prevent="selectSlot(index)" />
                <text :x="pocket.x" :y="pocket.y" text-anchor="middle" dominant-baseline="middle">{{ index + 1 }}</text>
              </g>
            </svg>
            <div v-for="(pocket, index) in pockets" :key="index" class="pocket-plants"
              :aria-label="`Slot ${index + 1} plant names`"
              :style="{ left: pocket.labelLeft, top: pocket.labelTop }">
              <span v-for="plant in pocketPlants[index]" :key="plant.id">{{ plant.name }}</span>
            </div>
          </div>
          <h4 v-if="!multiSelect" class="h6">Slot {{ selectedSlotIndex + 1 }} plants</h4>
          <div v-if="!multiSelect" class="d-flex flex-wrap gap-2 mb-3">
            <span v-for="plant in selectedPlants" :key="plant.id" class="plant-chip badge rounded-pill text-bg-success">
              {{ plant.name }}
              <button type="button" class="chip-action" :aria-label="`Edit ${plant.name}`" :disabled="saving"
                @click="editPlant(plant.id, plant.name)">Edit</button>
              <button type="button" class="chip-action" :aria-label="`Remove ${plant.name}`" :disabled="saving"
                @click="removingPlantId = plant.id">Remove</button>
            </span>
            <p v-if="!selectedPlants.length">No plants in this slot.</p>
          </div>
          <form @submit.prevent="savePlant">
            <label for="slot-plant-name" class="form-label">Plant name</label>
            <BFormInput id="slot-plant-name" v-model="plantName" required :disabled="saving" />
            <template v-if="!editingPlantId">
              <label for="plant-planted-date" class="form-label mt-2">Planted date (optional)</label>
              <input id="plant-planted-date" v-model="plantedDate" type="date" class="form-control" :disabled="saving" />
              <label for="plant-harvest-date" class="form-label mt-2">Expected harvest date (optional)</label>
              <input id="plant-harvest-date" v-model="expectedHarvestDate" type="date" class="form-control" :disabled="saving" />
            </template>
            <BButton type="submit" variant="primary" class="mt-2"
              :disabled="saving || !plantName.trim() || (multiSelect && !selectedSlots.length)">
              {{ multiSelect ? 'Add plant to selected slots' : editingPlantId ? 'Save plant name' : 'Add plant' }}
            </BButton>
            <BButton v-if="editingPlantId" variant="outline-secondary" class="mt-2 ms-2" :disabled="saving"
              @click="resetPlantEditor">Cancel edit</BButton>
          </form>
        </section>
      </div>
    </template>
    <div class="d-flex flex-wrap gap-2 mt-3">
      <BButton variant="primary" :disabled="!loaded || loading || saving || (tower?.sections.length ?? 0) >= 10" @click="addSection">Add section</BButton>
      <BButton variant="outline-primary" :disabled="saving || !selectedSection || selectedIndex === 0" @click="moveSection(-1)">Move up</BButton>
      <BButton variant="outline-primary" :disabled="saving || !selectedSection || selectedIndex === (tower?.sections.length ?? 0) - 1" @click="moveSection(1)">Move down</BButton>
      <BButton variant="outline-danger" :disabled="saving || !selectedSection" @click="removeSection()">Remove section</BButton>
    </div>
    <div v-if="confirmRemoval" class="alert alert-warning mt-3" role="alert">
      <p>Removing this section permanently deletes its plant home objects. This cannot be undone.</p>
      <BButton variant="danger" class="me-2" :disabled="saving" @click="removeSection(true)">Confirm removal</BButton>
      <BButton variant="outline-secondary" :disabled="saving" @click="confirmRemoval = false">Cancel removal</BButton>
    </div>
    <p v-if="saving" role="status" class="mt-3">Saving tower...</p>
    <p v-else-if="statusMessage" role="status" class="mt-3">{{ statusMessage }}</p>
    <p v-if="tower?.sections.length === 10" class="mt-3">Maximum of 10 sections reached.</p>
    <dialog ref="plantRemovalDialog" class="plant-removal-dialog"
      aria-labelledby="plant-removal-title" aria-describedby="plant-removal-description"
      @cancel.stop.prevent="cancelPlantRemoval">
      <h3 id="plant-removal-title" class="h5">Remove plant from slot?</h3>
      <p id="plant-removal-description">Remove this plant from the slot? Its plant and home-object records will be retained.</p>
      <p v-if="errorMessage && removingPlantId" role="alert" class="alert alert-danger">{{ errorMessage }}</p>
      <div class="d-flex flex-wrap gap-2 justify-content-end">
        <BButton variant="outline-secondary" autofocus :disabled="saving" @click="cancelPlantRemoval">Cancel plant removal</BButton>
        <BButton variant="danger" :disabled="saving" @click="removePlant">Confirm plant removal</BButton>
      </div>
    </dialog>
  </dialog>
</template>

<style scoped>
.tower-dialog,
.plant-removal-dialog {
  width: min(1100px, calc(100vw - 2rem));
  max-height: calc(100dvh - 2rem);
  overflow-y: auto;
  margin: auto;
  padding: 1.25rem;
  background: var(--color-background);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: 8px;
}
.tower-dialog::backdrop,
.plant-removal-dialog::backdrop { background: rgb(0 0 0 / 40%); }
.plant-removal-dialog { width: min(520px, calc(100vw - 2rem)); }
#tower-color {
  color: var(--color-text);
  background-color: var(--color-background);
  border-color: var(--color-border);
  color-scheme: light;
}
#tower-color :deep(option) {
  color: var(--color-text);
  background-color: var(--color-background);
}
:global([data-bs-theme='dark'] #tower-color) { color-scheme: dark; }
.tower-layout { display: grid; grid-template-columns: minmax(140px, 1fr) minmax(0, 3fr); gap: 1.5rem; }
.tower-side-view { display: flex; flex-direction: column; align-items: center; gap: 0.5rem; }
.water-container { width: 140px; max-width: 100%; }
.tower-section {
  width: 100%;
  padding: 0.25rem;
  border: 2px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: inherit;
}
.tower-section.selected { border-color: var(--bs-primary); }
.tower-section img { display: block; width: 180px; max-width: 100%; margin: auto; }
.pocket-map { position: relative; width: 100%; max-width: 560px; aspect-ratio: 1; margin: 0 auto 1rem; }
.pocket-map img, .pocket-overlay { position: absolute; left: 18%; top: 18%; width: 64%; height: 64%; }
.pocket-map img { display: block; }
.pocket-overlay, .pocket-overlay g, .pocket { outline: none; }
.pocket { fill: transparent; cursor: pointer; }
.pocket.selected { fill: rgb(13 110 253 / 25%); stroke: var(--bs-primary); stroke-width: 2; }
.pocket:hover, .pocket:focus-visible { fill: rgb(255 255 255 / 25%); stroke: var(--bs-primary); stroke-width: 3; outline: none; }
.pocket-overlay text { fill: white; font-weight: bold; font-size: 20px; pointer-events: none; }
.pocket-plants {
  position: absolute;
  transform: translate(-50%, -50%);
  width: 24%;
  color: var(--color-text);
  text-align: center;
  line-height: 1.3;
  overflow-wrap: anywhere;
  pointer-events: none;
}
.pocket-plants span { display: block; }
.plant-chip { white-space: normal; text-align: left; line-height: 1.5; overflow-wrap: anywhere; }
.chip-action { border: 0; background: transparent; color: inherit; text-decoration: underline; }
.section-top-view li { overflow-wrap: anywhere; }
@media (max-width: 600px) {
  .tower-layout { grid-template-columns: minmax(0, 1fr); gap: 0.75rem; }
  .tower-side-view { flex-direction: row; flex-wrap: wrap; justify-content: center; }
  .tower-section { width: 110px; }
  .water-container { width: 80px; }
  .pocket-plants { font-size: 0.8rem; }
}
</style>
