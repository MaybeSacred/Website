<script setup lang="ts">
import { onUnmounted, shallowRef, ref, watch } from 'vue'
import { Circle as VCircle, Rect as VRect, Star as VStar, Image as VImage } from 'vue-konva'
import type { MapSymbol } from '@/types/homeObjectDefinition'

const props = defineProps<{
  symbol?: MapSymbol | null
  shadow: { shadowColor: string; shadowBlur: number; shadowOffsetX: number; shadowOffsetY: number;
    shadowOpacity: number; shadowForStrokeEnabled: boolean }
}>()
const emit = defineEmits<{ error: [message: string] }>()
const image = shallowRef<HTMLImageElement | null>(null)
const failed = ref(false)
let pending: HTMLImageElement | null = null
function detachImage() {
  if (pending) {
    pending.onload = null
    pending.onerror = null
    pending = null
  }
}
watch(() => props.symbol, symbol => {
  detachImage()
  image.value = null
  failed.value = false
  emit('error', '')
  if (symbol?.type !== 'image') return
  const loadingImage = new Image()
  pending = loadingImage
  loadingImage.onload = () => {
    image.value = loadingImage
    detachImage()
  }
  loadingImage.onerror = () => {
    failed.value = true
    emit('error', 'Unable to load map symbol image.')
    detachImage()
  }
  loadingImage.src = symbol.image
}, { immediate: true })
onUnmounted(detachImage)

const fill = (color: string) => `#${color.slice(3)}${color.slice(1, 3)}`
</script>

<template>
  <v-image v-if="symbol?.type === 'image' && image" :config="{
    ...shadow, image, x: -0.5, y: -0.5, width: 1, height: 1,
  }" />
  <v-rect v-else-if="symbol?.type === 'image' && !failed" :config="{
    x: -0.5, y: -0.5, width: 1, height: 1, fill: '#888',
  }" />
  <v-rect v-else-if="symbol?.type === 'square'" :config="{
    ...shadow, x: -0.5, y: -0.5, width: 1, height: 1, fill: fill(symbol.color),
  }" />
  <v-star v-else-if="symbol?.type === 'star'" :config="{
    ...shadow, x: 0, y: 0, numPoints: 5, innerRadius: 0.25, outerRadius: 0.5, fill: fill(symbol.color),
  }" />
  <v-circle v-else-if="symbol?.type === 'circle'" :config="{
    ...shadow, x: 0, y: 0, radius: 0.5, fill: fill(symbol.color),
  }" />
  <v-circle v-else :config="{
    ...shadow, x: 0, y: 0, radius: 0.5, fill: 'blue', stroke: 'black', strokeWidth: 1,
    strokeScaleEnabled: false, opacity: 0.8,
  }" />
</template>
