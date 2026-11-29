<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { BButton } from 'bootstrap-vue-next';
import type { HomeObject } from '@/types/homeObject';
import PiPicoConfiguration from './PiPicoConfiguration.vue';

const props = defineProps<{ homeObject: HomeObject }>();
interface MeasurementData {
  cpu_temperature: number | null;
  temperature: number | null;
  humidity: number | null;
  moisture: number | null;
}
const isReading = (value: unknown): value is number | null =>
  value === null || (typeof value === 'number' && Number.isFinite(value));
const ipAddress = computed(() => props.homeObject.user_data.ip_address || '192.168.1.231');
const reachability = ref<'checking' | 'online' | 'offline'>('checking');
const loadedAddress = ref('');
const data = ref<MeasurementData | null>(null);
const loading = ref(false);
const errorMessage = ref('');
let controller: AbortController | undefined;

const refresh = async () => {
  if (loading.value) return;
  const address = ipAddress.value.trim();
  if (!address || !/^[a-zA-Z0-9.-]+(?::\d+)?$/.test(address)) {
    reachability.value = 'offline';
    errorMessage.value = 'Enter a valid device IP address or hostname, optionally with a port.';
    return;
  }
  loading.value = true;
  reachability.value = 'checking';
  data.value = null;
  loadedAddress.value = '';
  errorMessage.value = '';
  const request = new AbortController();
  controller = request;
  const timeout = window.setTimeout(() => request.abort(), 5000);
  try {
    const response = await fetch(`http://${address}/measurement`, { signal: request.signal });
    if (controller !== request || request.signal.aborted) return;
    reachability.value = 'online';
    if (!response.ok) throw new Error(`Unable to load device data (HTTP ${response.status}).`);
    const json: unknown = await response.json();
    if (!json || typeof json !== 'object') throw new Error('Invalid device measurement response.');
    if (!('cpu_temperature' in json) || !isReading(json.cpu_temperature)
      || !('temperature' in json) || !isReading(json.temperature)
      || !('humidity' in json) || !isReading(json.humidity)
      || !('moisture' in json) || !isReading(json.moisture)) {
      throw new Error('Invalid device measurement response.');
    }
    if (request.signal.aborted) return;
    data.value = {
      cpu_temperature: json.cpu_temperature, temperature: json.temperature,
      humidity: json.humidity, moisture: json.moisture
    };
    loadedAddress.value = address;
  } catch (error) {
    if (controller === request) {
      if (reachability.value !== 'online') reachability.value = 'offline';
      errorMessage.value = request.signal.aborted ? 'Device data request timed out.'
        : error instanceof Error ? error.message : 'Unable to load device data.';
    }
  } finally {
    window.clearTimeout(timeout);
    if (controller === request) {
      loading.value = false;
      controller = undefined;
    }
  }
};

onMounted(refresh);
onUnmounted(() => {
  const request = controller;
  controller = undefined;
  request?.abort();
});
</script>

<template>
  <section aria-label="Pi data">
    <div class="d-flex align-items-center gap-2 mb-3">
      <span>IP Address: {{ ipAddress }}</span>
      <span role="status" :aria-label="`Device ${reachability}`" class="d-inline-flex align-items-center gap-1">
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
          :class="reachability === 'online' ? 'text-success' : reachability === 'offline' ? 'text-danger' : 'text-secondary'">
          <circle cx="6" cy="6" r="5" fill="currentColor" />
        </svg>
        {{ reachability === 'online' ? 'Online' : reachability === 'offline' ? 'Offline' : 'Checking...' }}
      </span>
    </div>
    <h3 class="h4">Pi Data</h3>
    <div class="border rounded p-3 mb-3">
      <p>CPU Temperature: {{ data?.cpu_temperature ?? 'N/A' }}°C</p>
      <p>Temperature: {{ data?.temperature ?? 'N/A' }}°C</p>
      <p>Humidity: {{ data?.humidity ?? 'N/A' }}%</p>
      <p>Moisture: {{ data?.moisture ?? 'N/A' }}%</p>
    </div>
      <BButton type="button" variant="outline-primary" class="mt-2" :disabled="loading" @click="refresh">
        {{ loading ? 'Refreshing...' : 'Refresh' }}
      </BButton>
    <p v-if="errorMessage" role="alert" class="alert alert-danger mt-3">{{ errorMessage }}</p>
    <PiPicoConfiguration v-if="loadedAddress" :key="loadedAddress" :ip-address="loadedAddress" :exists="true" />
  </section>
</template>
