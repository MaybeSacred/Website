<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
import { useTheme } from './composables/useTheme'

useTheme()
</script>

<template>
  <nav class="nav nav-tabs mb-3" aria-label="Main navigation">
    <RouterLink to="/pi-website/" class="nav-link" exact-active-class="active">Map</RouterLink>
    <RouterLink to="/pi-website/graphs" class="nav-link" exact-active-class="active">Graphs</RouterLink>
  </nav>
  <RouterView />
</template>
