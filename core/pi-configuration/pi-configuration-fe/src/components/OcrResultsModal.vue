<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { BButton, BModal } from 'bootstrap-vue-next'
import type { OcrBackend, OcrPageResult } from '@/types/library'

const open = defineModel<boolean>({ required: true })
const props = defineProps<{
  result: OcrPageResult; source: string; name: string; ocrText?: string
  backend?: OcrBackend; busy?: boolean; error?: string
}>()
const emit = defineEmits<{ preview: [backend: OcrBackend] }>()
const backendName = computed(() => ({
  portable: 'EasyOCR + TrOCR', apple: 'Apple Vision', 'apple-easyocr': 'EasyOCR + Apple Vision',
})[props.backend ?? 'portable'])
const selected = ref(0)
const imageError = ref(false)
watch(() => props.result, () => { selected.value = 0; imageError.value = false })
const section = computed(() => props.result.sections[selected.value])
const sourceImage = computed(() => props.result.source_image)
const sourceUrl = computed(() => sourceImage.value
  ? `data:${sourceImage.value.media_type};base64,${sourceImage.value.data}`
  : props.source)
const sideways = computed(() => !sourceImage.value && Math.abs(props.result.rotation) === 90)
const transform = computed(() => {
  if (sourceImage.value) return ''
  const { rotation, width, height } = props.result
  if (rotation === -90) return `translate(${width} 0) rotate(90)`
  if (rotation === 90) return `translate(0 ${height}) rotate(-90)`
  if (rotation === 180) return `translate(${width} ${height}) rotate(180)`
  return ''
})
</script>

<template>
  <BModal v-model="open" title="Detected text regions" size="xl" ok-only ok-title="Close">
    <div class="mb-3">
      <BButton :disabled="busy" :aria-pressed="(backend ?? 'portable') === 'portable'"
        variant="outline-primary" @click="emit('preview', 'portable')">Preview with EasyOCR + TrOCR</BButton>
      <BButton :disabled="busy" :aria-pressed="backend === 'apple'"
        variant="outline-primary" class="ms-2"
        @click="emit('preview', 'apple')">Preview with Apple Vision</BButton>
      <BButton :disabled="busy" :aria-pressed="backend === 'apple-easyocr'"
        variant="outline-primary" class="ms-2"
        @click="emit('preview', 'apple-easyocr')">Preview with EasyOCR + Apple Vision</BButton>
      <p class="mt-2">Apple Vision requires a macOS server. Current result: {{ backendName }}.</p>
      <p v-if="busy" role="status">Recognizing image...</p>
      <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
    </div>
    <p>Click a highlighted region or select it below to inspect its crop and {{ backendName }} text.</p>
    <p v-if="imageError" role="alert" class="alert alert-danger">Unable to load source image.</p>
    <svg class="ocr-overlay" :viewBox="`0 0 ${result.width} ${result.height}`"
      role="img" :aria-label="`Detected text regions on ${name}`">
      <image :href="sourceUrl" :width="sideways ? result.height : result.width"
        :height="sideways ? result.width : result.height" :transform="transform"
        preserveAspectRatio="none"
        @error="imageError = true" />
      <polygon v-for="(region, index) in result.sections" :key="index"
        :points="region.polygon.map(point => point.join(',')).join(' ')"
        :class="{ selected: selected === index }" tabindex="0" role="button"
        :aria-label="`Region ${index + 1}: ${region.text || 'No text recognized'}`"
        :aria-pressed="selected === index" @click="selected = index"
        @keydown.enter.prevent="selected = index" @keydown.space.prevent="selected = index">
        <title>{{ region.text || 'No text recognized' }}</title>
      </polygon>
    </svg>
    <p v-if="!result.sections.length">No text regions detected.</p>
    <template v-else>
      <label for="ocr-region" class="form-label">Detected region</label>
      <select id="ocr-region" v-model.number="selected" class="form-select">
        <option v-for="(region, index) in result.sections" :key="index" :value="index">
          {{ index + 1 }}: {{ region.text || 'No text recognized' }}
        </option>
      </select>
      <div v-if="section" class="mt-3">
        <img class="region-crop" :src="`data:${section.image.media_type};base64,${section.image.data}`"
          :alt="`Detected region ${selected + 1}`" />
        <pre>{{ section.text || 'No text recognized' }}</pre>
        <p v-if="section.confidence !== undefined">Confidence: {{ (section.confidence * 100).toFixed(1) }}%</p>
      </div>
    </template>
    <details class="mt-3">
      <summary>Whole text — {{ backendName }} sections</summary>
      <ol class="ocr-text-sections">
        <li v-for="(region, index) in result.sections" :key="index">
          <button type="button" class="btn btn-link" :aria-pressed="selected === index"
            @click="selected = index">Region {{ index + 1 }}</button>
          <pre>{{ region.text || 'No text recognized' }}</pre>
        </li>
      </ol>
      <p v-if="!result.sections.length">No text regions detected.</p>
    </details>
    <details v-if="ocrText !== undefined" class="mt-3">
      <summary>{{ backend && backend !== 'portable' ? 'Apple Vision' : 'Tesseract' }} text to be saved</summary>
      <pre>{{ ocrText || 'No text recognized' }}</pre>
    </details>
  </BModal>
</template>

<style scoped>
.ocr-overlay { display: block; width: 100%; max-height: 65vh; background: #eee; }
polygon { fill: #0d6efd22; stroke: #0d6efd; stroke-width: 2; cursor: pointer; }
polygon.selected, polygon:focus { fill: #ffc10744; stroke: #dc3545; outline: none; }
.region-crop { display: block; max-width: 100%; border: 1px solid #888; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
