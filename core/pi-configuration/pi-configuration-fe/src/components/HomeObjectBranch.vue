<script setup lang="ts">
import { computed } from 'vue'
import type { HomeObject } from '@/types/homeObject'

const props = defineProps<{
  object: HomeObject
  objects: HomeObject[]
  ancestors?: string[]
}>()
const path = computed(() => [...(props.ancestors ?? []), props.object.id])
const children = computed(() => (props.object.child_home_objects ?? [])
  .map(id => props.objects.find(object => object.id === id))
  .filter((object): object is HomeObject => !!object && !path.value.includes(object.id)))
</script>

<template>
  <li :data-home-object-id="object.id">
    <span>{{ object.name }}</span>
    <ul v-if="children.length">
      <HomeObjectBranch v-for="child in children" :key="child.id"
        :object="child" :objects="objects" :ancestors="path" />
    </ul>
  </li>
</template>
