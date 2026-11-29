<script setup lang="ts">
import { ref } from 'vue';
import type { Device } from '@/types/device';
import MapView from './MapView.vue';

const devices = ref<Device[]>([]);
const devicesLoading = ref(false);
const devicesError = ref('');
const deviceProvisioned = (device: Device) => {
  const index = devices.value.findIndex(existing => existing.id === device.id);
  devices.value = index === -1
    ? [...devices.value, device]
    : devices.value.map(existing => existing.id === device.id ? device : existing);
};
const homeObjectDeleted = (ids: string[]) => {
  devices.value = devices.value.filter(device =>
    device.device_status.case !== 'PROVISIONED' || !ids.includes(device.device_status.home_object_id));
};

const getDevices = async () => {
  devicesLoading.value = true;
  devicesError.value = '';
  try {
    const response = await fetch('/api/devices/', { method: 'GET' });
    if (!response.ok) throw new Error(`Unable to load device status (HTTP ${response.status}).`);
    const json: Device[] = await response.json();
    devices.value = json.filter(device => device.device_status.case === 'PROVISIONED');
  } catch (error) {
    devicesError.value = error instanceof Error ? error.message : 'Unable to load device status.';
  } finally {
    devicesLoading.value = false;
  }
}

getDevices();
</script>

<template>
  <MapView :devices="devices" :devices-loading="devicesLoading" :devices-error="devicesError"
    @device-provisioned="deviceProvisioned" @home-object-deleted="homeObjectDeleted" />
  <p v-if="devicesError" role="alert">{{ devicesError }}
    <button type="button" class="btn btn-outline-primary" @click="getDevices">Retry loading devices</button>
  </p>
  <div>
    <h2 class="h4">Devices</h2>
    <ul class="list-group mb-3">
      <li v-for="device in devices.filter(s => s.device_status.case === 'PROVISIONED')" :key="device.id" class="list-group-item">
        {{ device.name }} - {{ (device.device_status as { mac_address: string }).mac_address }}
      </li>
    </ul>
  </div>
</template>
