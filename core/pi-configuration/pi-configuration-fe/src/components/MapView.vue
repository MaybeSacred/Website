<script setup lang="ts">
import HomeObjectBranch from './HomeObjectBranch.vue';
import HomeObjectMapSymbol from './HomeObjectMapSymbol.vue';
import HomeObjectDefinitionsDialog from './HomeObjectDefinitionsDialog.vue';
import HomeObjectDefinitionPicker from './HomeObjectDefinitionPicker.vue';
import router from '@/router';
import type { HomeObjectDefinition } from '@/types/homeObjectDefinition';
import { BButton, BFormRadio, BFormInput } from 'bootstrap-vue-next';
import type { HomeObject, HomeObjectCreationUpdateDto, Vector3Dto } from '@/types/homeObject';
import type { GroupCreationDto, MapGroup } from '@/types/group';
import { isSimplePolygon, pointInPolygon } from '@/utils/polygon';
import { Stage as VStage, Layer as VLayer, Circle as VCircle, Group as VGroup, Text as VText, Rect as VRect, Line as VLine } from 'vue-konva';
import type { KonvaEventObject } from 'konva/lib/Node';
import { computed, nextTick, onMounted, onUnmounted, ref, watch, type VNodeRef } from 'vue';
import { useTheme } from '@/composables/useTheme';
import type { Device } from '@/types/device';
import ProvisionDeviceDialog from './ProvisionDeviceDialog.vue';
import PlantTowerViewer from './PlantTowerViewer.vue';
import DeviceData from './DeviceData.vue';

const props = withDefaults(defineProps<{
  devices?: Device[];
  devicesLoading?: boolean;
  devicesError?: string;
}>(), { devices: () => [], devicesLoading: false, devicesError: '' });
const connectedDevices = ref<Device[]>([]);
const selectedDevice = computed(() =>
  [...connectedDevices.value, ...props.devices.filter(device =>
    !connectedDevices.value.some(connected => connected.id === device.id))].find(device =>
    device.device_status.case === 'PROVISIONED'
    && device.device_status.home_object_id === selectedObjectId.value));
watch(() => props.devices, () => { connectedDevices.value = []; });

const emit = defineEmits<{
  'device-provisioned': [device: Device];
  'home-object-deleted': [ids: string[]];
}>();

const stageSize = {
  width: 1000,
  height: 800
};

const DEFAULT_SCALE = stageSize.width / 50;
const MIN_ZOOM = DEFAULT_SCALE * 0.2;
const MAX_ZOOM = DEFAULT_SCALE * 5;
const ZOOM_STEP = 1.1;

const center = { x: stageSize.width / 2, y: stageSize.height / 2 };
const view = ref({ ...center, scale: DEFAULT_SCALE });

const stageConfig = computed(() => ({
  ...stageSize,
  draggable: !pendingGroup.value,
  x: view.value.x,
  y: view.value.y,
  scaleX: view.value.scale,
  scaleY: view.value.scale
}));

// Zooms while keeping the given screen point fixed over the same map point.
const zoomAt = (point: { x: number; y: number }, nextScale: number) => {
  const { x, y, scale } = view.value;
  const clamped = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, nextScale));
  const mapX = (point.x - x) / scale;
  const mapY = (point.y - y) / scale;
  view.value = { x: point.x - mapX * clamped, y: point.y - mapY * clamped, scale: clamped };
};

const handleWheel = (event: KonvaEventObject<WheelEvent>) => {
  event.evt.preventDefault();
  const pointer = event.target.getStage()?.getPointerPosition();
  if (!pointer) return;
  const step = ZOOM_STEP ** 0.25;
  const factor = event.evt.deltaY > 0 ? 1 / step : step;
  zoomAt(pointer, view.value.scale * factor);
};

const zoomIn = () => zoomAt(center, view.value.scale * ZOOM_STEP);
const zoomOut = () => zoomAt(center, view.value.scale / ZOOM_STEP);
const resetView = () => {
  view.value = { ...center, scale: DEFAULT_SCALE };
};

const { theme } = useTheme();

// Konva draws on a canvas, so it can't use the page's CSS variables directly.
const canvasColors = {
  light: { gridMinor: '#181818', gridMajor: '#eee', origin: '#555', label: 'black', selection: 'black', shadowOpacity: 0.35 },
  dark: { gridMinor: '#555', gridMajor: '#333', origin: '#aaa', label: '#eee', selection: 'white', shadowOpacity: 0.9 }
};
const colors = computed(() => canvasColors[theme.value]);

const GRID_SPACING = 10;
const MAJOR_GRID_SPACING = 100;

// Grid lines covering only the currently visible map area.
const gridLines = computed(() => {
  const { x, y, scale } = view.value;
  // `+ 0` normalizes -0 when the view is at the origin.
  const left = -x / scale + 0;
  const top = -y / scale + 0;
  const right = left + stageSize.width / scale;
  const bottom = top + stageSize.height / scale;
  const lines: { key: string; points: number[]; major: boolean }[] = [];
  for (let gx = Math.floor(left / GRID_SPACING) * GRID_SPACING; gx <= right; gx += GRID_SPACING) {
    lines.push({ key: `x${gx}`, points: [gx, top, gx, bottom], major: gx % MAJOR_GRID_SPACING === 0 });
  }
  for (let gy = Math.floor(top / GRID_SPACING) * GRID_SPACING; gy <= bottom; gy += GRID_SPACING) {
    lines.push({ key: `y${gy}`, points: [left, gy, right, gy], major: gy % MAJOR_GRID_SPACING === 0 });
  }
  return lines;
});
const axisLabels = computed(() => gridLines.value.filter(line => line.major).flatMap(line => {
  const vertical = line.key.startsWith('x');
  const coordinate = line.points[vertical ? 0 : 1]!;
  const position = coordinate * view.value.scale + (vertical ? view.value.x : view.value.y);
  const limit = vertical ? stageSize.width : stageSize.height;
  if (position < 0 || position > limit) return [];
  return [{
    key: line.key,
    text: `${coordinate} ft`,
    x: vertical ? Math.max(4, Math.min(position - 28, stageSize.width - 60)) : 4,
    y: vertical ? 4 : Math.max(20, Math.min(position - 6, stageSize.height - 16)),
  }];
}));

const handleDragmove = (e: KonvaEventObject<DragEvent>) => {
  if (boundaryDrag.value) {
    moveBoundary(e);
    return;
  }
  if (e.target === e.target.getStage()) {
    view.value = { ...view.value, x: e.target.x(), y: e.target.y() };
  }
};

const stageRef = ref<VNodeRef | null>(null);

const dragItemId = ref<string | null>(null);

const homeObjects = ref<HomeObject[]>([]);
const definitions = ref<HomeObjectDefinition[]>([]);
const definitionsOpen = computed(() => router.currentRoute.value.query['show-definitions'] === 'true');
const editorDefinitionId = computed(() => {
  const id = router.currentRoute.value.query.definition;
  return typeof id === 'string' ? id : undefined;
});
const definitionsNavigationError = ref('');
const navigateDefinitions = async (open: boolean, id?: string) => {
  definitionsNavigationError.value = '';
  const initializeSelection = open && definitionsOpen.value && !editorDefinitionId.value && !!id;
  const query = { ...router.currentRoute.value.query };
  if (open) {
    query['show-definitions'] = 'true';
    if (id) query.definition = id;
    else if (id === '') delete query.definition;
  } else {
    delete query['show-definitions'];
    delete query.definition;
  }
  try {
    const destination = { path: router.currentRoute.value.path, query };
    if (initializeSelection) await router.replace(destination);
    else await router.push(destination);
  } catch (error) {
    definitionsNavigationError.value = error instanceof Error ? error.message : 'Unable to open definitions.';
  }
};
const loadingDefinitions = ref(false);
const definitionsError = ref('');
const loadDefinitions = async () => {
  if (loadingDefinitions.value) return;
  loadingDefinitions.value = true;
  definitionsError.value = '';
  try {
    const response = await fetch('/api/home-object-definitions/');
    if (!response.ok) throw new Error(`Unable to load definitions (HTTP ${response.status}).`);
    definitions.value = await response.json();
  } catch (error) {
    definitionsError.value = error instanceof Error ? error.message : 'Unable to load definitions.';
  } finally {
    loadingDefinitions.value = false;
  }
};
const saveDefinition = (definition: HomeObjectDefinition) => {
  const index = definitions.value.findIndex(item => item.id === definition.id);
  if (index < 0) definitions.value.push(definition);
  else definitions.value[index] = definition;
};
const visibleHomeObjects = computed(() => {
  const childIds = new Set(homeObjects.value.flatMap(object => object.child_home_objects ?? []));
  return homeObjects.value.filter(object => !childIds.has(object.id));
});
const mapDefinitions = computed(() => new Map(definitions.value.map(definition => [definition.id, definition])));
const objectSymbol = (object: HomeObject) => object.definition_id
  ? mapDefinitions.value.get(object.definition_id)?.symbol : undefined;
const symbolErrors = ref<Record<string, string>>({});
const setSymbolError = (id: string, message: string) => {
  if (message) symbolErrors.value[id] = message;
  else delete symbolErrors.value[id];
};
const visibleSymbolErrors = computed(() => visibleHomeObjects.value
  .filter(object => symbolErrors.value[object.id])
  .map(object => `${object.name}: ${symbolErrors.value[object.id]}`));

const selectedObjectId = ref<string | null>(null);
const selectedObject = computed(() =>
  visibleHomeObjects.value.find(object => object.id === selectedObjectId.value)
);
type DetailTab = 'general' | 'user-data' | 'device-data';
const activeTab = ref<DetailTab>('general');
const detailTabs = computed<{ id: DetailTab; label: string }[]>(() => [
  { id: 'general', label: 'General' },
  { id: 'user-data', label: 'User Data' },
  ...(selectedObject.value?.tags.includes('device') ? [{ id: 'device-data' as const, label: 'Device Data' }] : [])
]);
const navigateTabs = (event: KeyboardEvent, index: number) => {
  const count = detailTabs.value.length;
  const next = event.key === 'ArrowRight' ? (index + 1) % count
    : event.key === 'ArrowLeft' ? (index + count - 1) % count
    : event.key === 'Home' ? 0 : event.key === 'End' ? count - 1 : undefined;
  if (next === undefined) return;
  event.preventDefault();
  const tab = detailTabs.value[next]!;
  activeTab.value = tab.id;
  document.getElementById(`object-tab-${tab.id}`)?.focus();
};
watch(detailTabs, tabs => {
  if (!tabs.some(tab => tab.id === activeTab.value)) activeTab.value = 'general';
});
const deleteDialog = ref<HTMLDialogElement | null>(null);
const deletingObject = ref<HomeObject | null>(null);
const deleteError = ref('');
const selectedDefinition = computed(() => definitions.value.find(item => item.id === selectedObject.value?.definition_id));
const associationObject = ref<HomeObject | null>(null);
const associatingDefinition = ref(false);
const associationError = ref('');
const confirmDefinition = async (definitionId: string | null) => {
  const object = associationObject.value;
  if (!object || associatingDefinition.value) return;
  associatingDefinition.value = true;
  associationError.value = '';
  try {
    await updateHomeObject(object.id, { definition_id: definitionId });
    object.definition_id = definitionId;
    associationObject.value = null;
  } catch (error) {
    associationError.value = error instanceof Error ? error.message : 'Unable to associate definition.';
  } finally {
    associatingDefinition.value = false;
  }
};

const specialTags = ['device', 'plant tower', 'plant'] as const;
const selectedSpecialTag = ref('none');
const isSpecialTag = (tag: string) => specialTags.some(special => special === tag);
const draft = ref({
  name: '',
  tags: [] as string[],
  userData: [] as { key: string; value: string }[]
});
const saving = ref(false);
const editingName = ref(false);
const nameError = ref('');
const nameStatus = ref('');
const saveError = ref('');
const saveStatus = ref('');
const existingTags = ref<string[]>([]);
const loadingTags = ref(false);
const tagsError = ref('');
let tagsRequest = 0;

const loadTags = async () => {
  const request = ++tagsRequest;
  loadingTags.value = true;
  tagsError.value = '';
  try {
    const response = await fetch('/api/home-objects/tags');
    if (!response.ok) throw new Error(`Unable to load tags (HTTP ${response.status}).`);
    const tags: string[] = await response.json();
    if (request === tagsRequest) existingTags.value = tags.filter(tag => !isSpecialTag(tag));
  } catch (error) {
    if (request === tagsRequest) {
      tagsError.value = error instanceof Error ? error.message : 'Unable to load tags.';
    }
  } finally {
    if (request === tagsRequest) loadingTags.value = false;
  }
};

const addTag = () => {
  draft.value.tags.push('');
};
const normalizeSpecialTags = () => {
  for (const tag of draft.value.tags) {
    if (isSpecialTag(tag)) selectedSpecialTag.value = tag;
  }
  draft.value.tags = draft.value.tags.filter(tag => !isSpecialTag(tag));
};
watch(selectedObjectId, (id, previousId) => {
  if (id && id !== previousId) void loadTags();
});
const provisioningObject = ref<HomeObject | null>(null);
const towerObject = ref<HomeObject | null>(null);
const towerChanged = ref(false);
const towerRefreshError = ref('');
const provisioningStatus = ref('');
const deviceProvisioned = (device: Device) => {
  connectedDevices.value = [...connectedDevices.value.filter(item => item.id !== device.id), device];
  provisioningStatus.value = `Device ${device.name} connected.`;
  emit('device-provisioned', device);
};
const groups = ref<MapGroup[]>([]);
const selectedGroupId = ref<string | null>(null);
const selectedGroup = computed(() => groups.value.find(group => group.id === selectedGroupId.value));
const groupHomeObjects = computed(() => {
  const group = selectedGroup.value;
  return group ? homeObjects.value.filter(object => pointInPolygon(object.location, group.points)) : [];
});
const groupRootObjects = computed(() => {
  const childIds = new Set(groupHomeObjects.value.flatMap(object => object.child_home_objects ?? []));
  return groupHomeObjects.value.filter(object => !childIds.has(object.id));
});
const savingBoundary = ref(false);
const boundaryDrag = ref<{
  group: MapGroup; handleId: string; indices: number[];
  points: Vector3Dto[]; x: number; y: number;
} | null>(null);
const boundaryHandles = computed(() => {
  const points = selectedGroup.value?.points ?? [];
  return points.flatMap((point, index) => {
    const nextIndex = (index + 1) % points.length;
    const next = points[nextIndex]!;
    const x = (point.x + next.x) / 2;
    const y = (point.y + next.y) / 2;
    return [
      { id: `group-corner-${index}`, indices: [index], x: point.x, y: point.y, points: [] },
      { id: `group-edge-${index}`, indices: [index, nextIndex], x, y,
        points: [point.x - x, point.y - y, next.x - x, next.y - y] }
    ];
  });
});

const moveBoundary = (event: KonvaEventObject<DragEvent>) => {
  const drag = boundaryDrag.value;
  if (!drag || event.target.id() !== drag.handleId) return;
  const dx = event.target.x() - drag.x;
  const dy = event.target.y() - drag.y;
  drag.group.points = drag.points.map((point, index) =>
    drag.indices.includes(index) ? { ...point, x: point.x + dx, y: point.y + dy } : { ...point }
  );
};

const saveBoundary = async (event: KonvaEventObject<DragEvent>) => {
  const drag = boundaryDrag.value;
  if (!drag || event.target.id() !== drag.handleId) return;
  moveBoundary(event);
  boundaryDrag.value = null;
  if (!isSimplePolygon(drag.group.points)) {
    drag.group.points = drag.points;
    groupError.value = 'Group boundaries must not self-intersect or overlap.';
    return;
  }
  savingBoundary.value = true;
  try {
    const response = await fetch(`/api/groups/${drag.group.id}/update`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ points: drag.group.points })
    });
    if (!response.ok) throw new Error(`Unable to save group boundaries (HTTP ${response.status}).`);
  } catch (error) {
    drag.group.points = drag.points;
    groupError.value = error instanceof Error ? error.message : 'Unable to save group boundaries.';
  } finally {
    savingBoundary.value = false;
  }
};
const groupDialog = ref<HTMLDialogElement | null>(null);
const groupName = ref('');
const pendingGroup = ref<{ id: string; name: string; x: number; y: number } | null>(null);
const creatingGroup = ref(false);
const groupError = ref('');
const GROUP_SIZE = 10;
const GROUP_PREVIEW_ID = 'group-preview';
const mapContainer = ref<HTMLDivElement | null>(null);
const pointer = ref<{ x: number; y: number } | null>(null);

const updateGroupPosition = () => {
  if (!pendingGroup.value || creatingGroup.value || !pointer.value || !mapContainer.value) return;
  const bounds = mapContainer.value.getBoundingClientRect();
  pendingGroup.value.x = (pointer.value.x - bounds.left - view.value.x) / view.value.scale - GROUP_SIZE / 2;
  pendingGroup.value.y = (pointer.value.y - bounds.top - view.value.y) / view.value.scale - GROUP_SIZE / 2;
};

const handlePointermove = (event: PointerEvent) => {
  pointer.value = { x: event.clientX, y: event.clientY };
  updateGroupPosition();
};

watch(view, updateGroupPosition);

const openGroupDialog = () => {
  clearSelection();
  groupName.value = '';
  groupError.value = '';
  groupDialog.value?.showModal();
};

const startGroupPlacement = async () => {
  const name = groupName.value.trim();
  if (!name) {
    groupError.value = 'Enter a group name.';
    return;
  }
  pendingGroup.value = {
    id: crypto.randomUUID(),
    name,
    x: (center.x - view.value.x) / view.value.scale - GROUP_SIZE / 2,
    y: (center.y - view.value.y) / view.value.scale - GROUP_SIZE / 2
  };
  groupError.value = '';
  groupDialog.value?.close();
  await nextTick();
  updateGroupPosition();
};

const cancelGroupPlacement = () => {
  if (creatingGroup.value) return;
  pendingGroup.value = null;
  groupError.value = '';
};

const getGroups = async () => {
  try {
    const response = await fetch('/api/groups/');
    if (!response.ok) throw new Error(`Unable to load groups (HTTP ${response.status}).`);
    groups.value = await response.json();
  } catch (error) {
    groupError.value = error instanceof Error ? error.message : 'Unable to load groups.';
  }
};

const placeGroup = async () => {
  const preview = pendingGroup.value;
  if (!preview || creatingGroup.value) return;
  const { x, y } = preview;
  const payload: GroupCreationDto = {
    name: preview.name,
    points: [
      { x, y, z: 0 },
      { x: x + GROUP_SIZE, y, z: 0 },
      { x: x + GROUP_SIZE, y: y + GROUP_SIZE, z: 0 },
      { x, y: y + GROUP_SIZE, z: 0 }
    ]
  };
  creatingGroup.value = true;
  groupError.value = '';
  try {
    if (!isSimplePolygon(payload.points)) throw new Error('Group boundaries must not self-intersect or overlap.');
    const response = await fetch(`/api/groups/${preview.id}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!response.ok) throw new Error(`Unable to create group (HTTP ${response.status}).`);
    groups.value.push({ ...payload, id: preview.id, creation_date: new Date().toISOString() });
    pendingGroup.value = null;
  } catch (error) {
    groupError.value = error instanceof Error ? error.message : 'Unable to create group.';
  } finally {
    creatingGroup.value = false;
  }
};

watch(selectedObjectId, () => {
  activeTab.value = 'general';
  const object = selectedObject.value;
  selectedSpecialTag.value = object?.tags.find(isSpecialTag) ?? 'none';
  draft.value = {
    name: object?.name ?? '',
    tags: (object?.tags ?? []).filter(tag => !isSpecialTag(tag)),
    userData: Object.entries(object?.user_data ?? {}).map(([key, value]) => ({ key, value }))
  };
  saveError.value = '';
  saveStatus.value = '';
  editingName.value = false;
  nameError.value = '';
  nameStatus.value = '';
  provisioningStatus.value = '';
});

const clearSelection = () => {
  if (saving.value || deletingObject.value || provisioningObject.value || towerObject.value || associationObject.value || definitionsOpen.value || savingBoundary.value || boundaryDrag.value) return;
  selectedObjectId.value = null;
  selectedGroupId.value = null;
};

const handleOutsideClick = (event: MouseEvent) => {
  if (!selectedObject.value && !selectedGroup.value) return;
  const target = event.target;
  if (!(target instanceof Element)
    || event.composedPath().some(node =>
      node instanceof Element && node.matches('.object-details, dialog, .konvajs-content'))) return;
  clearSelection();
};

const handleStageClick = (event: KonvaEventObject<MouseEvent | TouchEvent>) => {
  if (pendingGroup.value) {
    if (!creatingGroup.value) {
      const position = event.target.getStage()?.getPointerPosition();
      if (position) {
        pendingGroup.value.x = (position.x - view.value.x) / view.value.scale - GROUP_SIZE / 2;
        pendingGroup.value.y = (position.y - view.value.y) / view.value.scale - GROUP_SIZE / 2;
      }
      void placeGroup();
    }
    return;
  }
  if (saving.value || deletingObject.value || provisioningObject.value || towerObject.value || associationObject.value || definitionsOpen.value || savingBoundary.value || boundaryDrag.value) return;
  if (event.target === event.target.getStage()) {
    clearSelection();
  } else {
    const group = groups.value.find(group => `map-group-${group.id}` === event.target.id());
    if (group) {
      selectedObjectId.value = null;
      selectedGroupId.value = group.id;
      groupError.value = '';
      return;
    }
    const objectId = event.target.getParent()?.id();
    if (visibleHomeObjects.value.some(object => object.id === objectId)) {
      selectedGroupId.value = null;
      selectedObjectId.value = objectId ?? null;
    }
  }
};

const handleKeydown = (event: KeyboardEvent) => {
  if (createObjectDialog.value?.open) return;
  if (deletingObject.value || provisioningObject.value || towerObject.value || associationObject.value || definitionsOpen.value) return;
  if (event.key === 'Escape') {
    cancelGroupPlacement();
    clearSelection();
  }
};

onMounted(() => {
  window.addEventListener('keydown', handleKeydown);
  window.addEventListener('pointermove', handlePointermove);
  window.addEventListener('click', handleOutsideClick);
});
onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown);
  window.removeEventListener('pointermove', handlePointermove);
  window.removeEventListener('click', handleOutsideClick);
});

const getHomeObjects = async () => {
  const response = await fetch(`/api/home-objects/`, {
    method: 'GET',
  });
  if (!response.ok) throw new Error(`Unable to load home objects (HTTP ${response.status}).`);
  const json: HomeObject[] = await response.json();
  homeObjects.value = json;
  if (selectedObjectId.value && !selectedObject.value) selectedObjectId.value = null;
}

const closeTower = async () => {
  towerObject.value = null;
  if (!towerChanged.value) return;
  towerChanged.value = false;
  towerRefreshError.value = '';
  try {
    await getHomeObjects();
  } catch (error) {
    towerRefreshError.value = error instanceof Error ? error.message : 'Unable to refresh home objects.';
  }
};

const updateHomeObject = async (id: string, update: Partial<HomeObjectCreationUpdateDto>) => {
  const response = await fetch(`/api/home-objects/${id}/update`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(update)
  });
  if (!response.ok) {
    throw new Error(`Unable to update home object (HTTP ${response.status}).`);
  }
}

const requestDelete = async () => {
  if (saving.value || !selectedObject.value) return;
  deletingObject.value = selectedObject.value;
  deleteError.value = '';
  await nextTick();
  deleteDialog.value?.showModal();
};
const cancelDelete = () => {
  if (saving.value) return;
  deleteDialog.value?.close();
  deletingObject.value = null;
};
const deleteObject = async () => {
  const object = deletingObject.value;
  if (!object || saving.value) return;
  saving.value = true;
  deleteError.value = '';
  try {
    const response = await fetch(`/api/home-objects/${object.id}`, { method: 'DELETE' });
    if (!response.ok) throw new Error(`Unable to delete home object (HTTP ${response.status}).`);
    const removed = new Set<string>();
    const pending = [object.id];
    while (pending.length) {
      const id = pending.pop()!;
      if (removed.has(id)) continue;
      removed.add(id);
      pending.push(...(homeObjects.value.find(item => item.id === id)?.child_home_objects ?? []));
    }
    homeObjects.value = homeObjects.value.filter(item => !removed.has(item.id));
    for (const item of homeObjects.value) {
      item.child_home_objects = item.child_home_objects?.filter(id => !removed.has(id));
    }
    selectedObjectId.value = null;
    deleteDialog.value?.close();
    deletingObject.value = null;
    emit('home-object-deleted', [...removed]);
  } catch (error) {
    deleteError.value = error instanceof Error ? error.message : 'Unable to delete home object.';
  } finally {
    saving.value = false;
  }
};

const saveObject = async () => {
  const object = selectedObject.value;
  if (!object || saving.value) return;
  saveError.value = '';
  saveStatus.value = '';
  const keys = draft.value.userData.map(entry => entry.key);
  if (keys.some(key => !key.trim())) {
    activeTab.value = 'user-data';
    saveError.value = 'User data keys must not be empty.';
    return;
  }
  if (new Set(keys).size !== keys.length) {
    activeTab.value = 'user-data';
    saveError.value = 'User data keys must be unique.';
    return;
  }
  normalizeSpecialTags();
  if (draft.value.tags.some(tag => !tag.trim())) {
    activeTab.value = 'general';
    saveError.value = 'Tags must not be empty.';
    return;
  }
  const update = {
    tags: [
      ...draft.value.tags.filter(tag => !isSpecialTag(tag)),
      ...(isSpecialTag(selectedSpecialTag.value) ? [selectedSpecialTag.value] : []),
    ],
    user_data: Object.fromEntries(draft.value.userData.map(({ key, value }) => [key, value]))
  };

  saving.value = true;
  try {
    await updateHomeObject(object.id, update);
    Object.assign(object, update);
    saveStatus.value = 'Saved.';
  } catch (error) {
    saveError.value = error instanceof Error ? error.message : 'Unable to save home object.';
  } finally {
    saving.value = false;
  }
};

const updateName = async () => {
  const object = selectedObject.value;
  if (!object || saving.value) return;
  nameError.value = '';
  nameStatus.value = '';
  const name = draft.value.name.trim();
  if (!name) {
    nameError.value = 'Name must not be empty.';
    return;
  }
  saving.value = true;
  try {
    await updateHomeObject(object.id, { name });
    object.name = name;
    draft.value.name = name;
    editingName.value = false;
    nameStatus.value = 'Name updated.';
  } catch (error) {
    nameError.value = error instanceof Error ? error.message : 'Unable to update name.';
  } finally {
    saving.value = false;
  }
};

const createObjectDialog = ref<HTMLDialogElement | null>(null);
const newObjectName = ref('');
const creatingObject = ref(false);
const createObjectError = ref('');
const openCreateObject = () => {
  newObjectName.value = '';
  createObjectError.value = '';
  createObjectDialog.value?.showModal();
};
const cancelCreateObject = () => {
  if (!creatingObject.value) createObjectDialog.value?.close();
};
const createHomeObjects = async () => {
  if (creatingObject.value) return;
  const name = newObjectName.value.trim();
  if (!name) {
    createObjectError.value = 'Enter a home object name.';
    return;
  }
  creatingObject.value = true;
  createObjectError.value = '';
  const id = crypto.randomUUID();
  const payload: HomeObjectCreationUpdateDto = {
    name, tags: [], user_data: {},
    location: { x: 0, y: 0, z: 0 },
    orientation: { x: 0, y: 0, z: 0, w: 1 }
  };
  try {
  const response = await fetch(`/api/home-objects/${id}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(payload)
  });
  if (!response.ok) {
    let detail = '';
    if (response.headers.get('content-type')?.includes('application/json')) {
      const body: { detail?: unknown } = await response.json();
      if (typeof body.detail === 'string') detail = ` ${body.detail}`;
    }
    throw new Error(`Unable to create home object (HTTP ${response.status}).${detail}`);
  }
  homeObjects.value.push({ ...payload, id, creation_date: new Date().toISOString() });
  createObjectDialog.value?.close();
  } catch (error) {
    createObjectError.value = error instanceof Error ? error.message : 'Unable to create home object.';
  } finally {
    creatingObject.value = false;
  }
}

const handleDragstart = (e: KonvaEventObject<DragEvent>) => {
  if (deletingObject.value || provisioningObject.value || towerObject.value || associationObject.value || definitionsOpen.value) return;
  if (e.target === e.target.getStage()) return;
  const handle = boundaryHandles.value.find(handle => handle.id === e.target.id());
  if (handle && selectedGroup.value && !savingBoundary.value) {
    boundaryDrag.value = {
      group: selectedGroup.value, handleId: handle.id, indices: handle.indices,
      points: selectedGroup.value.points.map(point => ({ ...point })),
      x: e.target.x(), y: e.target.y()
    };
    groupError.value = '';
    return;
  }
  selectedGroupId.value = null;
  // save drag element:
  dragItemId.value = e.target.id();
  selectedObjectId.value = dragItemId.value;
  console.log('Dragging started for item:', dragItemId.value, e);
  // move current element to the top:
  const item = homeObjects.value.find(i => i.id === dragItemId.value);
  if (!item) return;
  const index = homeObjects.value.indexOf(item);
  homeObjects.value.splice(index, 1);
  homeObjects.value.push(item);
};

const handleDragend = async (e: KonvaEventObject<DragEvent>) => {
  if (boundaryDrag.value) {
    await saveBoundary(e);
    return;
  }
  if (e.target === e.target.getStage()) {
    view.value = { ...view.value, x: e.target.x(), y: e.target.y() };
    return;
  }
  if (dragItemId.value) {
    console.log('Dragging ended for item with id:', dragItemId.value);
    const item = homeObjects.value.find(i => i.id === dragItemId.value);
    if (!item) return;
    // The group's position is already in map coordinates, independent of pan/zoom.
    const location = { x: e.target.x(), y: e.target.y(), z: item.location.z ?? 0 };
    item.location = location;
    try {
      await updateHomeObject(dragItemId.value, { location });
    } catch (error) {
      saveError.value = error instanceof Error ? error.message : 'Unable to save object location.';
    }
  }
  dragItemId.value = null;
};

getHomeObjects();
getGroups();
void loadDefinitions();
</script>

<template>
  <div class="map-toolbar">
    <BButton type="button" variant="primary" :disabled="saving || savingBoundary || !!boundaryDrag || !!pendingGroup" @click="openGroupDialog">Create group</BButton>
    <BButton type="button" variant="outline-primary" :disabled="creatingObject" @click="openCreateObject">Add Home Object</BButton>
    <BButton type="button" variant="outline-primary" @click="navigateDefinitions(true)">View definitions</BButton>
    <BButton type="button" variant="outline-secondary" aria-label="Zoom out" :disabled="view.scale <= MIN_ZOOM" @click="zoomOut">−</BButton>
    <span aria-live="polite">{{ Math.round(view.scale / DEFAULT_SCALE * 100) }}%</span>
    <span class="small">1 unit = 1 foot</span>
    <BButton type="button" variant="outline-secondary" aria-label="Zoom in" :disabled="view.scale >= MAX_ZOOM" @click="zoomIn">+</BButton>
    <BButton type="button" variant="outline-secondary" @click="resetView">Reset view</BButton>
  </div>
  <p v-if="definitionsError && !definitionsOpen" role="alert">{{ definitionsError }}</p>
  <p v-if="definitionsNavigationError" role="alert">{{ definitionsNavigationError }}</p>
  <HomeObjectDefinitionsDialog v-if="definitionsOpen" :definitions="definitions"
    :loading="loadingDefinitions" :load-error="definitionsError" :definition-id="editorDefinitionId"
    @close="navigateDefinitions(false)" @saved="saveDefinition" @reload="loadDefinitions"
    @deleted="definitions = definitions.filter(definition => definition.id !== $event)"
    @selected="navigateDefinitions(true, $event)" />
  <HomeObjectDefinitionPicker v-if="associationObject" :definitions="definitions"
    :definition-id="associationObject.definition_id" :loading="loadingDefinitions"
    :load-error="definitionsError" :saving="associatingDefinition" :error="associationError"
    @close="associationObject = null" @confirm="confirmDefinition" @reload="loadDefinitions" />
  <p v-if="pendingGroup" role="status">
    Move the cursor to position {{ pendingGroup.name }}, then click the map to create the group.
    <BButton type="button" variant="outline-secondary" size="sm" :disabled="creatingGroup" @click="cancelGroupPlacement">Cancel placement</BButton>
    <span v-if="creatingGroup">Creating...</span>
  </p>
  <div ref="mapContainer" class="map-container">
    <div class="map-notifications">
      <p v-if="groupError && !groupDialog?.open && !selectedGroup" role="alert">{{ groupError }}</p>
      <p v-for="error in visibleSymbolErrors" :key="error" role="alert">{{ error }}</p>
    </div>
    <v-stage ref="stageRef" :config="stageConfig" @dragstart="handleDragstart" @dragmove="handleDragmove" @dragend="handleDragend"
      @click="handleStageClick" @tap="handleStageClick" @wheel="handleWheel">
      <v-layer :config="{ listening: false }">
        <v-line v-for="line in gridLines" :key="line.key" :config="{
          points: line.points,
          stroke: line.major ? colors.gridMajor : colors.gridMinor,
          strokeWidth: line.major ? 1 : 0.5,
          strokeScaleEnabled: false
        }" />
        <v-circle :config="{ x: 0, y: 0, radius: 3 / view.scale, fill: colors.origin }" />
        <v-text :config="{
          text: '(0,0)',
          x: 4 / view.scale,
          y: 4 / view.scale,
          scaleX: 1 / view.scale,
          scaleY: 1 / view.scale,
          fontSize: 12,
          fontFamily: 'Arial, sans-serif',
          letterSpacing: 0,
          fill: colors.origin
        }" />
      </v-layer>
      <v-layer :config="{ listening: !pendingGroup && !savingBoundary }">
        <v-line v-for="group in groups" :key="group.id" :config="{
          id: `map-group-${group.id}`,
          points: group.points.flatMap(point => [point.x, point.y]),
          closed: true,
          stroke: colors.selection,
          strokeWidth: 1,
          strokeScaleEnabled: false,
          fill: 'rgba(0, 160, 100, 0.2)'
        }" />
      </v-layer>
      <v-layer :config="{ listening: !pendingGroup && !savingBoundary }">
        <template v-for="handle in boundaryHandles" :key="handle.id">
          <v-line v-if="handle.indices.length === 2" :config="{
            id: handle.id, x: handle.x, y: handle.y, points: handle.points,
            stroke: '#00a064', strokeWidth: 2, strokeScaleEnabled: false,
            hitStrokeWidth: 12 / view.scale, draggable: true
          }" />
        </template>
        <template v-for="handle in boundaryHandles" :key="handle.id">
          <v-circle v-if="handle.indices.length === 1" :config="{
            id: handle.id, x: handle.x, y: handle.y, radius: 5 / view.scale,
            fill: '#00a064', stroke: colors.selection, strokeWidth: 1,
            strokeScaleEnabled: false, draggable: true
          }" />
        </template>
      </v-layer>
      <v-layer ref="layer">
        <v-group v-for="device in visibleHomeObjects" :key="device.id" :config="{
          id: device.id,
          x: device.location.x,
          y: device.location.y,
          scaleX: dragItemId === device.id ? 1.2 : 1,
          scaleY: dragItemId === device.id ? 1.2 : 1,
          draggable: !saving && !pendingGroup && !savingBoundary && !boundaryDrag,
        }">
          <v-rect v-if="selectedObjectId === device.id" :config="{
            x: -0.7,
            y: -0.7,
            width: 1.4,
            height: 1.4,
            stroke: colors.selection,
            strokeWidth: 1,
            strokeScaleEnabled: false,
            listening: false
          }" />
          <v-text :config="{
            text: device.name,
            x: -120 / view.scale,
            y: -0.7 - 48 / view.scale,
            scaleX: 1 / view.scale,
            scaleY: 1 / view.scale,
            width: 240,
            height: 48,
            align: 'center',
            verticalAlign: 'bottom',
            fontSize: 14,
            fontFamily: 'Arial, sans-serif',
            letterSpacing: 0,
            fill: colors.label
          }" />
          <HomeObjectMapSymbol :symbol="objectSymbol(device)" :shadow="{
            shadowColor: 'black',
            shadowBlur: dragItemId === device.id ? 12 : 4,
            shadowOffsetX: dragItemId === device.id ? 0.2 : 0.05,
            shadowOffsetY: dragItemId === device.id ? 0.3 : 0.1,
            shadowOpacity: colors.shadowOpacity,
            shadowForStrokeEnabled: false
          }" @error="setSymbolError(device.id, $event)" />
        </v-group>
      </v-layer>
      <v-layer>
        <v-rect v-if="pendingGroup" :config="{
          id: GROUP_PREVIEW_ID,
          x: pendingGroup.x,
          y: pendingGroup.y,
          width: GROUP_SIZE,
          height: GROUP_SIZE,
          fill: 'rgba(0, 160, 100, 0.5)',
          stroke: colors.selection,
          strokeWidth: 1,
          strokeScaleEnabled: false,
          listening: false
        }" />
      </v-layer>
      <v-layer :config="{
        listening: false, x: -view.x / view.scale, y: -view.y / view.scale,
        scaleX: 1 / view.scale, scaleY: 1 / view.scale,
      }">
        <v-text v-for="label in axisLabels" :key="label.key" :config="{
          id: `axis-label-${label.key}`, text: label.text, x: label.x, y: label.y,
          width: 56, height: 14, fontSize: 11, fill: colors.label,
          fontFamily: 'Arial, sans-serif', letterSpacing: 0,
        }" />
      </v-layer>
    </v-stage>
    <aside v-if="selectedObject || selectedGroup" class="object-details" role="dialog"
      :aria-labelledby="selectedGroup ? 'object-details-title' : undefined"
      :aria-label="selectedObject ? selectedObject.name : undefined">
      <header class="object-details-header d-flex align-items-center justify-content-between gap-2">
        <h2 v-if="selectedGroup" id="object-details-title">Group details</h2>
        <form v-else-if="selectedObject" class="object-name-editor flex-grow-1" @submit.prevent="updateName">
          <div v-if="!editingName" class="d-flex align-items-center gap-2">
            <span id="object-name-label" class="h5 mb-0">{{ selectedObject.name }}</span>
            <BButton type="button" variant="outline-secondary" size="sm" :disabled="saving"
              aria-label="Edit name" @click="draft.name = selectedObject.name; nameError = ''; nameStatus = ''; editingName = true">Edit</BButton>
          </div>
          <div v-else class="d-flex align-items-center gap-2">
            <BFormInput id="object-name" v-model="draft.name" aria-label="Name" :disabled="saving" required />
            <BButton type="submit" variant="primary" size="sm" :disabled="saving">{{ saving ? 'Updating...' : 'Update' }}</BButton>
            <BButton type="button" variant="outline-secondary" size="sm" :disabled="saving"
              @click="draft.name = selectedObject.name; editingName = false; nameError = ''">Cancel</BButton>
          </div>
        </form>
        <BButton v-if="selectedObject" type="button" variant="outline-danger" size="sm"
          :disabled="saving" @click="requestDelete">Delete</BButton>
        <BButton type="button" variant="outline-secondary" size="sm" :aria-label="selectedGroup ? 'Close group details' : 'Close object details'"
          :disabled="saving || savingBoundary || !!boundaryDrag" @click="clearSelection">Close</BButton>
      </header>
      <template v-if="selectedGroup">
        <h3>Name</h3>
        <p>{{ selectedGroup.name }}</p>
        <p>Drag a corner or edge to change its boundaries.</p>
        <h3>Home objects</h3>
        <ul v-if="groupHomeObjects.length">
          <HomeObjectBranch v-for="object in groupRootObjects" :key="object.id"
            :object="object" :objects="groupHomeObjects" />
        </ul>
        <p v-else>No home objects in this group.</p>
        <p v-if="savingBoundary" role="status">Saving...</p>
        <p v-if="groupError" role="alert">{{ groupError }}</p>
      </template>
      <template v-else-if="selectedObject">
        <p v-if="nameError" role="alert" class="alert alert-danger mt-2">{{ nameError }}</p>
        <p v-if="nameStatus" role="status" class="alert alert-success mt-2">{{ nameStatus }}</p>
      <div class="nav nav-tabs mt-3" role="tablist" aria-label="Home object details">
        <button v-for="(tab, index) in detailTabs" :key="tab.id" type="button"
          :id="`object-tab-${tab.id}`" class="nav-link" :class="{ active: activeTab === tab.id }"
          role="tab" :aria-selected="activeTab === tab.id" :aria-controls="`object-panel-${tab.id}`"
          :tabindex="activeTab === tab.id ? 0 : -1" @click="activeTab = tab.id"
          @keydown="navigateTabs($event, index)">{{ tab.label }}</button>
      </div>
      <form class="object-data-editor" novalidate @submit.prevent="saveObject">
        <fieldset :disabled="saving">
      <section v-show="activeTab === 'general'" id="object-panel-general" role="tabpanel"
        aria-labelledby="object-tab-general">
      <div v-if="selectedDefinition" class="associated-definition mb-2">
        <p>
          {{ selectedDefinition.name }}
          <a :href="router.resolve({ path: router.currentRoute.value.path,
            query: { ...router.currentRoute.value.query, 'show-definitions': 'true', definition: selectedDefinition.id } }).href"
            @click.prevent="navigateDefinitions(true, selectedDefinition.id)">View/edit definition</a>
          <BButton type="button" variant="outline-primary" size="sm" class="ms-2" :disabled="saving"
            @click="associationError = ''; associationObject = selectedObject">Change Definition</BButton>
        </p>
        <img v-if="selectedDefinition.descriptive_image" :src="selectedDefinition.descriptive_image"
          alt="Home definition descriptive image" style="max-width: 100%; max-height: 200px; object-fit: contain" />
        <ul v-if="selectedDefinition.urls.length">
          <li v-for="url in selectedDefinition.urls" :key="url">
            <a :href="url" target="_blank" rel="noopener noreferrer" style="overflow-wrap: anywhere">{{ url }}</a>
          </li>
        </ul>
      </div>
      <div v-else-if="selectedObject.definition_id && !loadingDefinitions" class="mb-2">
        <p role="alert">Associated definition unavailable.</p>
        <BButton type="button" variant="outline-primary" :disabled="saving"
          @click="associationError = ''; associationObject = selectedObject">Change Definition</BButton>
      </div>
      <div class="detail-actions">
      <BButton v-if="!selectedObject.definition_id" type="button" variant="outline-primary" :disabled="saving"
        @click="associationError = ''; associationObject = selectedObject">Associate Definition</BButton>
      <BButton v-if="selectedObject.tags.includes('plant tower')" type="button" variant="outline-primary"
        :disabled="saving" @click="towerObject = selectedObject">
        View plant tower
      </BButton>
      </div>
      <p v-if="towerRefreshError" role="alert" class="alert alert-danger mt-3">
        {{ towerRefreshError }} Reload the map to refresh its home objects.
      </p>
          <h3>Tags</h3>
          <div class="d-flex flex-wrap gap-3 mb-3" role="radiogroup" aria-label="Special tag">
            <BFormRadio id="object-special-none" v-model="selectedSpecialTag" name="object-special-tag" value="none">None</BFormRadio>
            <BFormRadio v-for="tag in specialTags" :key="tag" v-model="selectedSpecialTag"
              :id="`object-special-${tag.split(' ').join('-')}`" name="object-special-tag" :value="tag">
              {{ tag === 'device' ? 'Device' : tag === 'plant tower' ? 'Plant tower' : 'Plant' }}
            </BFormRadio>
          </div>
          <div v-for="(_, index) in draft.tags" :key="index" class="editor-row tag-row">
            <label :for="`object-tag-${index}`" class="form-label">Tag {{ index + 1 }}</label>
            <BFormInput :id="`object-tag-${index}`" v-model="draft.tags[index]"
              list="existing-home-object-tags" required @change="normalizeSpecialTags" />
            <BButton type="button" variant="outline-danger" size="sm" :aria-label="`Remove tag ${index + 1}`" @click="draft.tags.splice(index, 1)">Remove</BButton>
          </div>
          <p v-if="!draft.tags.length">No tags.</p>
          <datalist id="existing-home-object-tags">
            <option v-for="tag in existingTags" :key="tag" :value="tag" />
          </datalist>
          <p>Select an existing tag or type a custom one.</p>
          <p v-if="loadingTags" role="status">Loading tags...</p>
          <p v-if="tagsError" role="alert">{{ tagsError }}</p>
          <BButton type="button" variant="outline-primary" size="sm" @click="addTag">Add tag</BButton>
      </section>
      <section v-show="activeTab === 'user-data'" id="object-panel-user-data" role="tabpanel"
        aria-labelledby="object-tab-user-data">
          <h3>User data</h3>
          <div v-for="(entry, index) in draft.userData" :key="index" class="editor-row user-data-row">
            <label :for="`object-key-${index}`" class="form-label">Key {{ index + 1 }}</label>
            <BFormInput :id="`object-key-${index}`" v-model="entry.key" required />
            <label :for="`object-value-${index}`" class="form-label">Value {{ index + 1 }}</label>
            <textarea :id="`object-value-${index}`" v-model="entry.value" class="form-control" rows="3"></textarea>
            <BButton type="button" variant="outline-danger" size="sm" :aria-label="`Remove user data ${index + 1}`" @click="draft.userData.splice(index, 1)">Remove</BButton>
          </div>
          <p v-if="!draft.userData.length">No user data.</p>
          <BButton type="button" variant="outline-primary" size="sm" @click="draft.userData.push({ key: '', value: '' })">Add user data</BButton>
      </section>
          <BButton v-show="activeTab !== 'device-data'" type="submit" variant="primary" class="save-button">{{ saving ? 'Saving...' : 'Save' }}</BButton>
        </fieldset>
        <p v-if="saveError" role="alert" class="alert alert-danger mt-3">{{ saveError }}</p>
        <p v-if="saveStatus" role="status" class="alert alert-success mt-3">{{ saveStatus }}</p>
      </form>
      <section v-if="selectedObject.tags.includes('device') && activeTab === 'device-data'"
        id="object-panel-device-data" role="tabpanel" aria-labelledby="object-tab-device-data">
        <p v-if="devicesLoading" role="status">Loading device status...</p>
        <p v-if="devicesError" role="alert" class="alert alert-danger">{{ devicesError }}</p>
        <BButton v-if="!selectedDevice && !devicesLoading && !devicesError" type="button" variant="outline-primary" :disabled="saving"
          @click="provisioningStatus = ''; provisioningObject = selectedObject">Connect device</BButton>
        <p v-if="provisioningStatus" role="status" class="alert alert-success mt-3">{{ provisioningStatus }}</p>
        <DeviceData v-if="selectedDevice" :key="selectedObject.id" :home-object="selectedObject" />
      </section>
      </template>
    </aside>
    <dialog v-if="deletingObject" ref="deleteDialog" class="group-dialog delete-object-dialog"
      aria-labelledby="delete-object-title" @cancel.prevent="cancelDelete">
      <form @submit.prevent="deleteObject">
        <h2 id="delete-object-title">Delete {{ deletingObject.name }}?</h2>
        <p>This permanently deletes this home object, all child home objects at every level,
          and their tower layouts, if any. Shared children are also deleted.
          Connected devices will be disconnected.</p>
        <p v-if="deleteError" role="alert" class="alert alert-danger">{{ deleteError }}</p>
        <div class="detail-actions">
          <BButton type="submit" variant="danger" :disabled="saving">{{ saving ? 'Deleting...' : 'Delete' }}</BButton>
          <BButton type="button" variant="outline-secondary" :disabled="saving" @click="cancelDelete">Cancel</BButton>
        </div>
      </form>
    </dialog>
    <ProvisionDeviceDialog v-if="provisioningObject" :home-object="provisioningObject"
      @close="provisioningObject = null" @provisioned="deviceProvisioned" />
    <PlantTowerViewer v-if="towerObject" :home-object="towerObject"
      @close="closeTower" @updated="towerChanged = true" />
    <dialog ref="groupDialog" class="group-dialog" aria-labelledby="group-dialog-title">
      <form @submit.prevent="startGroupPlacement">
        <h2 id="group-dialog-title">Name the group</h2>
        <label for="group-name" class="form-label">Group name</label>
        <BFormInput id="group-name" v-model="groupName" required autofocus />
        <p v-if="groupError" role="alert" class="alert alert-danger">{{ groupError }}</p>
        <BButton type="submit" variant="primary" class="me-2">Confirm</BButton>
        <BButton type="button" variant="outline-secondary" @click="groupDialog?.close()">Cancel</BButton>
      </form>
    </dialog>
    <dialog ref="createObjectDialog" class="group-dialog" aria-labelledby="create-object-title"
      @cancel.prevent="cancelCreateObject">
      <form @submit.prevent="createHomeObjects">
        <h2 id="create-object-title">New home object</h2>
        <label for="new-object-name" class="form-label">Name</label>
        <BFormInput id="new-object-name" v-model="newObjectName" required autofocus :disabled="creatingObject" />
        <p v-if="createObjectError" role="alert" class="alert alert-danger">{{ createObjectError }}</p>
        <div class="detail-actions">
          <BButton type="submit" variant="primary" :disabled="creatingObject || !newObjectName.trim()">
            {{ creatingObject ? 'Creating...' : 'Create home object' }}
          </BButton>
          <BButton type="button" variant="outline-secondary" :disabled="creatingObject" @click="cancelCreateObject">Cancel</BButton>
        </div>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.group-dialog {
  width: min(320px, calc(100vw - 2rem));
  margin: auto;
  padding: 1rem;
  background: var(--color-background);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: 8px;
}

.group-dialog::backdrop {
  background: rgb(0 0 0 / 40%);
}

.group-dialog input {
  margin-bottom: 1rem;
}

.map-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.map-container {
  position: relative;
  width: fit-content;
  max-width: 100%;
}
.map-container :deep(canvas) {
  letter-spacing: normal;
  word-spacing: normal;
}

.map-notifications {
  position: absolute;
  bottom: 1rem;
  left: 1rem;
  max-width: calc(100% - 2rem);
  z-index: 10;
  background: var(--color-background);
  color: var(--color-text);
}

.object-details {
  position: fixed;
  top: 1rem;
  right: 0.5rem;
  z-index: 10;
  width: 30vw;
  min-width: 420px;
  max-height: calc(100dvh - 2rem);
  overflow-y: auto;
  overflow-wrap: anywhere;
  box-sizing: border-box;
  padding: 1rem;
  background: var(--color-background, white);
  color: var(--color-text, black);
  border: 1px solid var(--color-border, black);
  border-radius: 8px;
  box-shadow: 0 4px 16px rgb(0 0 0 / 20%);
}

.object-details-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}
.object-name-editor { flex: 1; min-width: 0; }
.object-name-editor input { min-width: 0; }
.object-details-header button { flex-shrink: 0; }

h2 {
  margin: 0;
  font-size: 1.1rem;
}

h3 {
  margin-top: 1rem;
}

fieldset {
  border: 0;
  padding: 0;
  margin: 1rem 0 0;
  min-width: 0;
}

label,
input {
  display: block;
}

input {
  width: 100%;
  box-sizing: border-box;
}

.editor-row {
  display: grid;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.editor-row label { margin: 0; white-space: nowrap; }
.editor-row input, .editor-row textarea { min-width: 0; }
.tag-row { grid-template-columns: auto minmax(0, 1fr) auto; }
.user-data-row { grid-template-columns: auto minmax(0, 1fr) auto; }
.user-data-row label:nth-child(1) { grid-row: 1; grid-column: 1; }
.user-data-row input:nth-child(2) { grid-row: 1; grid-column: 2; }
.user-data-row label:nth-child(3) { grid-row: 2; grid-column: 1; }
.user-data-row textarea:nth-child(4) { grid-row: 2; grid-column: 2; }
.user-data-row button { grid-row: 1; grid-column: 3; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-top: 1rem; }

@media (max-width: 900px) {
  .object-details { width: min(540px, calc(100vw - 1rem)); }
}

.save-button {
  display: block;
  margin-top: 1rem;
}
</style>
