<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { BButton, BFormInput, BFormRadio } from 'bootstrap-vue-next'
import type { HomeObjectDefinition } from '@/types/homeObjectDefinition'

const props = defineProps<{
  definitions: HomeObjectDefinition[]
  definitionId?: string | null
  loading: boolean
  loadError: string
  saving: boolean
  error: string
}>()
const emit = defineEmits<{ close: []; confirm: [id: string | null]; reload: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const search = ref('')
const selectedId = ref(props.definitionId ?? 'none')
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return props.definitions.filter(definition =>
    definition.name.toLowerCase().includes(query) || (definition.description ?? '').toLowerCase().includes(query))
})
const validSelection = computed(() => selectedId.value === 'none' || props.definitions.some(item => item.id === selectedId.value))
onMounted(() => dialog.value?.showModal())
function close() {
  if (props.saving) return
  dialog.value?.close()
  emit('close')
}
</script>

<template>
  <dialog ref="dialog" class="definition-picker" aria-labelledby="definition-picker-title" @cancel.prevent="close">
    <h2 id="definition-picker-title" class="h5">Associate home definition</h2>
    <label for="definition-search" class="form-label">Search definitions</label>
    <BFormInput id="definition-search" v-model="search" placeholder="Name or description" :disabled="saving" />
    <p v-if="loading" role="status">Loading definitions...</p>
    <p v-if="loadError" role="alert">{{ loadError }}
      <BButton :disabled="saving || loading" @click="emit('reload')">Retry loading definitions</BButton>
    </p>
    <fieldset :disabled="saving || loading || !!loadError" class="my-3">
      <legend class="h6">Definition</legend>
      <BFormRadio v-model="selectedId" name="associate-definition" value="none">None</BFormRadio>
      <BFormRadio v-for="definition in filtered" :key="definition.id" v-model="selectedId"
        name="associate-definition" :value="definition.id">
        {{ definition.name }}
        <span v-if="definition.description" class="d-block small">{{ definition.description }}</span>
      </BFormRadio>
      <p v-if="!filtered.length && !loading">No matching definitions.</p>
    </fieldset>
    <p v-if="error" role="alert">{{ error }}</p>
    <BButton variant="primary" :disabled="saving || loading || !!loadError || !validSelection"
      @click="emit('confirm', selectedId === 'none' ? null : selectedId)">Confirm definition</BButton>
    <BButton class="ms-2" :disabled="saving" @click="close">Cancel</BButton>
  </dialog>
</template>

<style scoped>
.definition-picker {
  width: min(600px, calc(100vw - 2rem));
  max-height: calc(100dvh - 2rem);
  overflow: auto;
  margin: auto;
  padding: 1.25rem;
  background: var(--color-background);
  color: var(--color-text);
}
dialog::backdrop { background: rgb(0 0 0 / 45%); }
</style>
