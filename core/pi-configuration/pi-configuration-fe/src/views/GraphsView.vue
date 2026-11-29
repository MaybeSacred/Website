<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { BButton } from 'bootstrap-vue-next'
import BarChart from '@/components/Chart.vue'
import type { Device } from '@/types/device'

const devices = ref<Device[]>([])
const loading = ref(false)
const error = ref('')

async function loadDevices() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const response = await fetch('/api/devices/', { method: 'GET' })
    if (!response.ok) throw new Error(`Unable to load devices (HTTP ${response.status}).`)
    const records: Device[] = await response.json()
    devices.value = records.filter(device => device.device_status.case === 'PROVISIONED')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Unable to load devices.'
  } finally {
    loading.value = false
  }
}

onMounted(loadDevices)
</script>

<template>
  <main>
    <h1 class="h4">Graphs</h1>
    <p v-if="loading" role="status">Loading devices...</p>
    <p v-if="error" role="alert">{{ error }}
      <BButton :disabled="loading" @click="loadDevices">Retry loading devices</BButton>
    </p>
    <BarChart :devices="devices" />
    <p v-if="!loading && !error && !devices.length">No provisioned devices to graph.</p>
  </main>
</template>
