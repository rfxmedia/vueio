<template>
  <div class="tracker-list-region">
    <div v-if="!hasAnyTrackerShots" class="v-empty-state v-empty-state-compact empty-shots">
      <svg class="icon v-empty-state-icon"><use href="#icon-project" /></svg>
      <p class="v-empty-state-title">No shots yet</p>
      <p class="v-empty-state-hint">Click “Import” to begin.</p>
    </div>

    <template v-else>
      <div v-if="trackerShotsForDisplay.length === 0" class="v-empty-state v-empty-state-compact empty-shots">
        <svg class="icon v-empty-state-icon"><use :href="hasTrackerFilters ? '#icon-search' : '#icon-inbox'" /></svg>
        <p class="v-empty-state-title">{{ activeEmptyTitle }}</p>
        <p class="v-empty-state-hint">{{ activeEmptyHint }}</p>
        <button v-if="hasTrackerFilters" class="v-btn v-btn-secondary v-btn-sm tracker-empty-action" @click="clearTrackerFilters">
          Clear filters
        </button>
      </div>

      <div
        v-else
        class="tracker-row-list"
        :class="{
          'is-grid-view': trackerDisplayMode === 'grid',
          'is-virtualized': activeVirtualized,
        }"
      >
        <div
          v-if="selectionEnabled"
          class="tracker-list-selectall"
        >
          <button
            class="tracker-header-select-btn"
            type="button"
            :aria-pressed="allVisibleSelected ? 'true' : 'false'"
            :aria-label="allVisibleSelected ? 'Deselect visible shots' : 'Select visible shots'"
            @click="toggleSelectAllVisible"
          >
            <span class="tracker-header-select-box v-checkbox-box" aria-hidden="true">
              <svg v-if="allVisibleSelected" class="icon"><use href="#icon-check" /></svg>
            </span>
            <span class="tracker-list-selectall-label">
              {{ allVisibleSelected ? 'Deselect all' : 'Select all' }}
            </span>
          </button>
        </div>

        <div
          v-if="activeVirtualized"
          ref="activeGroupsContainerRef"
          class="tracker-virtual-groups"
        >
          <div
            v-for="vGroup in activeVirtualGroups"
            :key="vGroup.group.key"
            class="tracker-shot-group"
          >
            <div
              v-if="showActiveGroups"
              :ref="el => bindActiveHeading(vGroup.group.key, vGroup.groupIndex, el)"
              class="tracker-shot-group-heading v-section-label v-section-label--ruled"
              :class="{ 'has-actions': canReorderTagGroup(vGroup.group) }"
            >
              <svg v-if="vGroup.group.icon" class="icon tracker-shot-group-icon"><use :href="vGroup.group.icon" /></svg>
              <span v-else class="tracker-shot-group-dot" :style="{ backgroundColor: vGroup.group.color }"></span>
              <span class="tracker-shot-group-name">{{ vGroup.group.label }}</span>
              <span class="tracker-shot-group-count v-section-count">{{ vGroup.group.items.length }}</span>
              <span v-if="canReorderTagGroup(vGroup.group)" class="tracker-shot-group-actions">
                <button
                  class="tracker-tag-reorder-btn"
                  type="button"
                  :disabled="!canMoveTagGroup(vGroup.group, -1)"
                  :aria-label="`Move ${vGroup.group.label} tag up`"
                  title="Move tag up"
                  @click.stop="moveTagGroup(vGroup.group, -1)"
                >
                  <svg class="icon"><use href="#icon-chevron-up" /></svg>
                </button>
                <button
                  class="tracker-tag-reorder-btn"
                  type="button"
                  :disabled="!canMoveTagGroup(vGroup.group, 1)"
                  :aria-label="`Move ${vGroup.group.label} tag down`"
                  title="Move tag down"
                  @click.stop="moveTagGroup(vGroup.group, 1)"
                >
                  <svg class="icon"><use href="#icon-chevron-down" /></svg>
                </button>
              </span>
            </div>

            <div
              class="tracker-virtual-rows"
              :class="{ 'is-grid-view': trackerDisplayMode === 'grid' && !isMobile }"
              :style="[
                vGroup.bodyStyle,
                trackerDisplayMode === 'grid' && !isMobile ? { '--tracker-grid-cols': activeGridColumns } : null,
              ]"
            >
              <TrackerRowCard
                v-for="entry in vGroup.renderedEntries"
                :key="getActiveItemKey(entry.item)"
                :ref="el => bindActiveCard(entry.item, el)"
                :class="{ 'is-virtual-pinned-offscreen': entry.pinnedOffscreen }"
                :can-reorder-shots="canReorderShots"
                :is-drag-over="dragOverIndex === entry.item.index"
                :index="entry.item.index"
                :presentation="trackerDisplayMode === 'grid' ? 'grid' : 'list'"
                :selection-enabled="selectionEnabled"
                :selected="isShotSelected(entry.item.shot)"
                :status-picker-open="showStatusPicker === entry.item.shot.shot_id"
                :category-picker-open="showCategoryPicker === entry.item.shot.shot_id"
                :assignee-picker-open="showAssigneePicker === entry.item.shot.shot_id"
                :picker-flip-up="isRowPickerFlipUp(entry.item.shot.shot_id)"
                :toggle-shot-selected="toggleActiveShotSelected || toggleShotSelected"
                :shot="entry.item.shot"
                :drop="cardDrop?.shotRef === getShotRef(entry.item.shot) ? cardDrop : null"
              />
            </div>
          </div>
        </div>

        <template v-else>
          <template
            v-for="group in activeShotGroups"
            :key="group.key"
          >
            <div
              v-if="showActiveGroups"
              class="tracker-shot-group-heading v-section-label v-section-label--ruled"
              :class="{ 'has-actions': canReorderTagGroup(group) }"
            >
              <svg v-if="group.icon" class="icon tracker-shot-group-icon"><use :href="group.icon" /></svg>
              <span v-else class="tracker-shot-group-dot" :style="{ backgroundColor: group.color }"></span>
              <span class="tracker-shot-group-name">{{ group.label }}</span>
              <span class="tracker-shot-group-count v-section-count">{{ group.items.length }}</span>
              <span v-if="canReorderTagGroup(group)" class="tracker-shot-group-actions">
                <button
                  class="tracker-tag-reorder-btn"
                  type="button"
                  :disabled="!canMoveTagGroup(group, -1)"
                  :aria-label="`Move ${group.label} tag up`"
                  title="Move tag up"
                  @click.stop="moveTagGroup(group, -1)"
                >
                  <svg class="icon"><use href="#icon-chevron-up" /></svg>
                </button>
                <button
                  class="tracker-tag-reorder-btn"
                  type="button"
                  :disabled="!canMoveTagGroup(group, 1)"
                  :aria-label="`Move ${group.label} tag down`"
                  title="Move tag down"
                  @click.stop="moveTagGroup(group, 1)"
                >
                  <svg class="icon"><use href="#icon-chevron-down" /></svg>
                </button>
              </span>
            </div>

            <TrackerRowCard
              v-for="item in group.items"
              :key="getActiveItemKey(item)"
              :can-reorder-shots="canReorderShots"
              :is-drag-over="dragOverIndex === item.index"
              :index="item.index"
              :presentation="trackerDisplayMode === 'grid' ? 'grid' : 'list'"
              :selection-enabled="selectionEnabled"
              :selected="isShotSelected(item.shot)"
              :status-picker-open="showStatusPicker === item.shot.shot_id"
              :category-picker-open="showCategoryPicker === item.shot.shot_id"
              :assignee-picker-open="showAssigneePicker === item.shot.shot_id"
              :picker-flip-up="isRowPickerFlipUp(item.shot.shot_id)"
              :toggle-shot-selected="toggleActiveShotSelected || toggleShotSelected"
              :shot="item.shot"
              :drop="cardDrop?.shotRef === getShotRef(item.shot) ? cardDrop : null"
            />
          </template>
        </template>
      </div>

      <section v-if="hasArchivedShots" class="tracker-archive-shelf" :class="{ 'is-open': archivedExpanded }">
        <button
          class="tracker-archive-toggle"
          type="button"
          :aria-expanded="archivedExpanded ? 'true' : 'false'"
          @click="archivedExpanded = !archivedExpanded"
        >
          <span class="tracker-archive-toggle__lead">
            <svg class="icon"><use href="#icon-inbox" /></svg>
            <span>Archived</span>
          </span>
          <span class="tracker-archive-toggle__count">{{ archivedShots.length }}</span>
          <svg class="icon tracker-archive-toggle__chevron"><use href="#icon-chevron-down" /></svg>
        </button>

        <div
          v-if="archivedExpanded"
          class="tracker-archive-list"
          :class="{
            'is-grid-view': trackerDisplayMode === 'grid',
            'is-virtualized': archivedVirtualized,
          }"
        >
          <div
            v-if="archivedSelectionEnabled"
            class="tracker-list-selectall tracker-list-selectall-archive"
          >
            <button
              class="tracker-header-select-btn"
              type="button"
              :aria-pressed="allArchivedSelected ? 'true' : 'false'"
              :aria-label="allArchivedSelected ? 'Deselect archived shots' : 'Select archived shots'"
              @click="toggleSelectAllArchived"
            >
              <span class="tracker-header-select-box v-checkbox-box" aria-hidden="true">
                <svg v-if="allArchivedSelected" class="icon"><use href="#icon-check" /></svg>
              </span>
              <span class="tracker-list-selectall-label">
                {{ allArchivedSelected ? 'Deselect archived' : 'Select archived' }}
              </span>
            </button>
          </div>

          <div
            v-if="archivedVirtualized"
            ref="archivedGroupsContainerRef"
            class="tracker-virtual-groups"
          >
            <div
              v-for="vGroup in archivedVirtualGroups"
              :key="vGroup.group.key"
              class="tracker-shot-group"
            >
              <div
                v-if="showArchivedGroups"
                :ref="el => bindArchivedHeading(vGroup.group.key, vGroup.groupIndex, el)"
                class="tracker-shot-group-heading v-section-label v-section-label--ruled"
                :class="{ 'has-actions': canReorderTagGroup(vGroup.group) }"
              >
                <svg v-if="vGroup.group.icon" class="icon tracker-shot-group-icon"><use :href="vGroup.group.icon" /></svg>
                <span v-else class="tracker-shot-group-dot" :style="{ backgroundColor: vGroup.group.color }"></span>
                <span class="tracker-shot-group-name">{{ vGroup.group.label }}</span>
                <span class="tracker-shot-group-count v-section-count">{{ vGroup.group.items.length }}</span>
                <span v-if="canReorderTagGroup(vGroup.group)" class="tracker-shot-group-actions">
                  <button
                    class="tracker-tag-reorder-btn"
                    type="button"
                    :disabled="!canMoveTagGroup(vGroup.group, -1)"
                    :aria-label="`Move ${vGroup.group.label} tag up`"
                    title="Move tag up"
                    @click.stop="moveTagGroup(vGroup.group, -1)"
                  >
                    <svg class="icon"><use href="#icon-chevron-up" /></svg>
                  </button>
                  <button
                    class="tracker-tag-reorder-btn"
                    type="button"
                    :disabled="!canMoveTagGroup(vGroup.group, 1)"
                    :aria-label="`Move ${vGroup.group.label} tag down`"
                    title="Move tag down"
                    @click.stop="moveTagGroup(vGroup.group, 1)"
                  >
                    <svg class="icon"><use href="#icon-chevron-down" /></svg>
                  </button>
                </span>
              </div>

              <div
                class="tracker-virtual-rows"
                :class="{ 'is-grid-view': trackerDisplayMode === 'grid' && !isMobile }"
                :style="[
                  vGroup.bodyStyle,
                  trackerDisplayMode === 'grid' && !isMobile ? { '--tracker-grid-cols': archivedGridColumns } : null,
                ]"
              >
                <TrackerRowCard
                  v-for="entry in vGroup.renderedEntries"
                  :key="getArchivedItemKey(entry.item)"
                  :ref="el => bindArchivedCard(entry.item, el)"
                  :can-reorder-shots="false"
                  :is-drag-over="false"
                  :index="entry.item.index"
                  :presentation="trackerDisplayMode === 'grid' ? 'grid' : 'list'"
                  :selection-enabled="archivedSelectionEnabled"
                  :selected="isShotSelected(entry.item.shot)"
                  :status-picker-open="showStatusPicker === entry.item.shot.shot_id"
                  :category-picker-open="showCategoryPicker === entry.item.shot.shot_id"
                  :assignee-picker-open="showAssigneePicker === entry.item.shot.shot_id"
                  :picker-flip-up="isRowPickerFlipUp(entry.item.shot.shot_id)"
                  :toggle-shot-selected="toggleArchivedShotSelected || toggleShotSelected"
                  :shot="entry.item.shot"
                  :drop="cardDrop?.shotRef === getShotRef(entry.item.shot) ? cardDrop : null"
                />
              </div>
            </div>
          </div>

          <template v-else>
            <template
              v-for="group in archivedShotGroups"
              :key="group.key"
            >
              <div
                v-if="showArchivedGroups"
                class="tracker-shot-group-heading v-section-label v-section-label--ruled"
                :class="{ 'has-actions': canReorderTagGroup(group) }"
              >
                <svg v-if="group.icon" class="icon tracker-shot-group-icon"><use :href="group.icon" /></svg>
                <span v-else class="tracker-shot-group-dot" :style="{ backgroundColor: group.color }"></span>
                <span class="tracker-shot-group-name">{{ group.label }}</span>
                <span class="tracker-shot-group-count v-section-count">{{ group.items.length }}</span>
                <span v-if="canReorderTagGroup(group)" class="tracker-shot-group-actions">
                  <button
                    class="tracker-tag-reorder-btn"
                    type="button"
                    :disabled="!canMoveTagGroup(group, -1)"
                    :aria-label="`Move ${group.label} tag up`"
                    title="Move tag up"
                    @click.stop="moveTagGroup(group, -1)"
                  >
                    <svg class="icon"><use href="#icon-chevron-up" /></svg>
                  </button>
                  <button
                    class="tracker-tag-reorder-btn"
                    type="button"
                    :disabled="!canMoveTagGroup(group, 1)"
                    :aria-label="`Move ${group.label} tag down`"
                    title="Move tag down"
                    @click.stop="moveTagGroup(group, 1)"
                  >
                    <svg class="icon"><use href="#icon-chevron-down" /></svg>
                  </button>
                </span>
              </div>

              <TrackerRowCard
                v-for="item in group.items"
                :key="getArchivedItemKey(item)"
                :can-reorder-shots="false"
                :is-drag-over="false"
                :index="item.index"
                :presentation="trackerDisplayMode === 'grid' ? 'grid' : 'list'"
                :selection-enabled="archivedSelectionEnabled"
                :selected="isShotSelected(item.shot)"
                :status-picker-open="showStatusPicker === item.shot.shot_id"
                :category-picker-open="showCategoryPicker === item.shot.shot_id"
                :assignee-picker-open="showAssigneePicker === item.shot.shot_id"
                :picker-flip-up="isRowPickerFlipUp(item.shot.shot_id)"
                :toggle-shot-selected="toggleArchivedShotSelected || toggleShotSelected"
                :shot="item.shot"
                :drop="cardDrop?.shotRef === getShotRef(item.shot) ? cardDrop : null"
              />
            </template>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useTrackerVirtualList } from '../../composables/useTrackerVirtualList'
import { useTrackerStore } from '../../ownership/tracker'
import TrackerRowCard from './TrackerRowCard.vue'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  trackerDisplayMode: {
    type: String,
    default: 'list',
  },
  // The drag over a card: { shotRef, kind, zone, fileCount, extras, blockedReason, itemName }.
  cardDrop: {
    type: Object,
    default: null,
  },
})

const {
  allArchivedSelected,
  allVisibleSelected,
  archivedTrackerShots,
  canArchiveShots,
  canBulkUpdateAssignee,
  canBulkUpdateCategory,
  canBulkUpdateStatus,
  canCategorizeShots,
  canReorderShots,
  clearTrackerFilters,
  currentTracker,
  draggedShotIndex,
  dragOverIndex,
  dropdownFlipUp,
  formatStatus,
  getCategoryColor,
  getShotAssigneeIds,
  getShotAssigneeLabel,
  hasTrackerFilters,
  isMobile,
  moveTrackerTag,
  registerShotScroller,
  selectionEnabled,
  shareMode,
  showAssigneePicker,
  showBriefPreview,
  showCategoryPicker,
  showShotAssignees,
  showStatusPicker,
  toggleActiveShotSelected,
  toggleArchivedShotSelected,
  toggleSelectAllArchived,
  toggleSelectAllVisible,
  toggleShotSelected,
  isShotSelected,
  trackerCategories,
  trackerGroupKey,
  trackerShotsForDisplay,
  trackerStatusOptions,
} = useTrackerStore()

const archivedExpanded = ref(false)
const activeGroupsContainerRef = ref(null)
const archivedGroupsContainerRef = ref(null)
const archivedShots = computed(() => archivedTrackerShots.value || [])
const hasArchivedShots = computed(() => archivedShots.value.length > 0)
const hasAnyTrackerShots = computed(() => (currentTracker.value?.shots || []).length > 0)
const archivedSelectionEnabled = computed(() => (
  canArchiveShots.value ||
  canBulkUpdateStatus.value ||
  canBulkUpdateCategory.value ||
  canBulkUpdateAssignee.value
))
const activeEmptyTitle = computed(() => hasTrackerFilters.value ? 'No shots match these filters' : 'No active shots')
const activeEmptyHint = computed(() => (
  hasTrackerFilters.value
    ? 'Try adjusting the filter menu or clear everything to see all active shots.'
    : 'Archived shots are kept below and can be restored when needed.'
))

const activeShotGroups = computed(() => buildShotGroups(trackerShotsForDisplay.value || []))
const archivedShotGroups = computed(() => buildShotGroups(archivedShots.value))
const showActiveGroups = computed(() => Boolean(trackerGroupKey.value && activeShotGroups.value.length))
const showArchivedGroups = computed(() => Boolean(trackerGroupKey.value && archivedShotGroups.value.length))
const displayModeRef = computed(() => props.trackerDisplayMode)
const layoutSignature = computed(() => [
  currentTracker.value?.id || '',
  props.trackerDisplayMode,
  isMobile.value ? 'm' : 'd',
  showBriefPreview.value === false ? '0' : '1',
  showShotAssignees.value ? '1' : '0',
  selectionEnabled.value ? '1' : '0',
].join('|'))

function getActiveItemKey(item) {
  return String(item.shot._originalId || item.shot.shot_id || item.shot.id || item.index)
}

function getArchivedItemKey(item) {
  return String(item.shot.id || item.shot._originalId || item.shot.shot_id || item.index)
}

function shotHasExtras(shot) {
  return Boolean(shot?.extras?.length || shot?.versions?.at(-1)?.extras?.length)
}

function isRowPickerFlipUp(shotId) {
  return dropdownFlipUp.value && (
    showStatusPicker.value === shotId
    || showCategoryPicker.value === shotId
    || showAssigneePicker.value === shotId
  )
}

const {
  isVirtualized: activeVirtualized,
  gridColumns: activeGridColumns,
  virtualGroups: activeVirtualGroups,
  bindCardElement: bindActiveCard,
  bindHeadingElement: bindActiveHeading,
  scrollToItem: scrollToActiveItem,
} = useTrackerVirtualList({
  containerRef: activeGroupsContainerRef,
  groups: activeShotGroups,
  showGroups: showActiveGroups,
  displayMode: displayModeRef,
  isMobile,
  getItemKey: getActiveItemKey,
  hasShotExtras: shotHasExtras,
  layoutSignature,
  pinnedItemIndex: draggedShotIndex,
})

const {
  isVirtualized: archivedVirtualized,
  gridColumns: archivedGridColumns,
  virtualGroups: archivedVirtualGroups,
  bindCardElement: bindArchivedCard,
  bindHeadingElement: bindArchivedHeading,
  scrollToItem: scrollToArchivedItem,
} = useTrackerVirtualList({
  containerRef: archivedGroupsContainerRef,
  groups: archivedShotGroups,
  showGroups: showArchivedGroups,
  displayMode: displayModeRef,
  isMobile,
  enabled: archivedExpanded,
  getItemKey: getArchivedItemKey,
  hasShotExtras: shotHasExtras,
  layoutSignature,
  isArchive: true,
})

let unregisterShotScroller = null

onMounted(() => {
  if (typeof registerShotScroller !== 'function') return
  unregisterShotScroller = registerShotScroller(async (shot) => {
    const targetId = String(shot?.id || '').trim()
    const targetCode = String(shot?.shot_id || shot?.shot_code || '').trim()
    const matches = (item) => {
      const candidate = item?.shot
      if (!candidate) return false
      const dbId = String(candidate.id || '').trim()
      const code = String(candidate.shot_id || candidate.shot_code || '').trim()
      return (targetId && (dbId === targetId || code === targetId))
        || (targetCode && code === targetCode)
    }
    if (shot?.archived_at) {
      if (!archivedExpanded.value) {
        archivedExpanded.value = true
        await nextTick()
      }
      if (archivedVirtualized.value) return scrollToArchivedItem(matches)
      return false
    }
    if (activeVirtualized.value) return scrollToActiveItem(matches)
    return false
  })
})

onBeforeUnmount(() => {
  unregisterShotScroller?.()
})

function getShotRef(shot) {
  return String(shot?.id || shot?._originalId || shot?.shot_id || shot?.shot_code || '')
}

const orderedTagKeys = computed(() => {
  const keys = []
  const seen = new Set()
  for (const category of trackerCategories.value || []) {
    const label = normalizeTagLabel(category)
    if (!label || label === 'Untagged') continue
    const key = label.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    keys.push(key)
  }
  return keys
})
const tagOrderLookup = computed(() => new Map(orderedTagKeys.value.map((key, index) => [key, index])))
const statusOptionLookup = computed(() => new Map(
  (trackerStatusOptions.value || []).map((option, index) => [option.value, { ...option, index }]),
))
const canReorderTagGroups = computed(() => (
  trackerGroupKey.value === 'category' &&
  !shareMode.value &&
  !hasTrackerFilters.value &&
  canCategorizeShots.value &&
  typeof moveTrackerTag === 'function' &&
  orderedTagKeys.value.length > 1
))

function getShotTagLabel(shot) {
  return normalizeTagLabel(shot?.tag ?? shot?.category) || 'Untagged'
}

function normalizeTagLabel(value) {
  const raw = String(value || '').trim()
  if (!raw || raw === 'Uncategorized') return ''
  return raw
}

function getTagOrderIndex(label) {
  if (label === 'Untagged') return Number.MAX_SAFE_INTEGER
  const key = String(label || '').toLowerCase()
  return tagOrderLookup.value.get(key) ?? Number.MAX_SAFE_INTEGER - 1
}

function canReorderTagGroup(group) {
  return canReorderTagGroups.value && group && !group.isUntagged
}

function canMoveTagGroup(group, direction) {
  if (!canReorderTagGroup(group)) return false
  const index = tagOrderLookup.value.get(String(group.label || '').toLowerCase())
  if (index === undefined) return false
  return direction < 0 ? index > 0 : index < orderedTagKeys.value.length - 1
}

function moveTagGroup(group, direction) {
  if (!canMoveTagGroup(group, direction)) return
  moveTrackerTag(group.label, direction)
}

function getShotGroup(shot) {
  if (trackerGroupKey.value === 'status') {
    const value = shot?.status || 'not_started'
    const option = statusOptionLookup.value.get(value)
    return {
      key: `status:${value}`,
      value,
      label: option?.label || formatStatus?.(value) || value,
      color: option?.color || 'var(--v-text-muted)',
    }
  }

  if (trackerGroupKey.value === 'assignee') {
    const assigneeIds = getShotAssigneeIds?.(shot) || []
    return {
      key: assigneeIds.length ? `assignee:${[...assigneeIds].sort().join(',')}` : 'assignee:unassigned',
      label: getShotAssigneeLabel?.(shot) || 'Unassigned',
      icon: '#icon-user',
    }
  }

  const label = getShotTagLabel(shot)
  return {
    key: `category:${label.toLowerCase()}`,
    label,
    color: getCategoryColor?.(label) || 'var(--v-text-muted)',
    isUntagged: label === 'Untagged',
  }
}

function compareShotGroups(left, right) {
  if (trackerGroupKey.value === 'status') {
    const leftRank = statusOptionLookup.value.get(left.value)?.index ?? Number.MAX_SAFE_INTEGER
    const rightRank = statusOptionLookup.value.get(right.value)?.index ?? Number.MAX_SAFE_INTEGER
    if (leftRank !== rightRank) return leftRank - rightRank
  } else if (trackerGroupKey.value === 'category') {
    const rank = getTagOrderIndex(left.label) - getTagOrderIndex(right.label)
    if (rank !== 0) return rank
  }
  return left.label.localeCompare(right.label, undefined, { numeric: true, sensitivity: 'base' })
}

function buildShotGroups(shots) {
  if (!trackerGroupKey.value) {
    return [{
      key: 'all',
      label: '',
      items: (shots || []).map((shot, index) => ({ shot, index })),
    }]
  }

  const groups = []
  const groupMap = new Map()

  ;(shots || []).forEach((shot, index) => {
    const descriptor = getShotGroup(shot)
    let group = groupMap.get(descriptor.key)
    if (!group) {
      group = {
        ...descriptor,
        items: [],
      }
      groupMap.set(descriptor.key, group)
      groups.push(group)
    }
    group.items.push({ shot, index })
  })

  return groups.sort(compareShotGroups)
}
</script>

<style>
.tracker-list-region {
  --tracker-list-pad-x: var(--tracker-page-gutter, 18px);
  /* Pulls the 22px hit target back so its 15px box — not the target, and not the
     1px card/button border around it — lands exactly on the page gutter. */
  --tracker-checkbox-nudge: -4.5px;
  min-width: 0;
  padding: 14px var(--tracker-list-pad-x) 40px;
}

.shot-tracker.has-bulk-bar .tracker-list-region {
  padding-bottom: 112px;
}

.tracker-row-list {
  --tracker-selection-width: 28px;
  --tracker-utility-width: 56px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.tracker-row-list.is-grid-view:not(.is-virtualized) {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr));
  align-items: start;
  gap: var(--v-space-5);
}

.tracker-row-list.is-grid-view.is-virtualized {
  gap: var(--v-space-5);
}

.tracker-row-list.is-grid-view .tracker-list-selectall {
  grid-column: 1 / -1;
}

.tracker-row-list.is-virtualized,
.tracker-archive-list.is-virtualized,
.tracker-virtual-groups,
.tracker-virtual-rows {
  overflow-anchor: none;
}

.tracker-virtual-groups,
.tracker-shot-group {
  display: flex;
  flex-direction: column;
  gap: inherit;
  min-width: 0;
}

.tracker-virtual-rows {
  display: flex;
  flex-direction: column;
  gap: inherit;
  min-width: 0;
}

.tracker-virtual-rows.is-grid-view {
  display: grid;
  grid-template-columns: repeat(var(--tracker-grid-cols, 1), minmax(0, 1fr));
  align-items: start;
  gap: inherit;
}

.tracker-row-card.is-virtual-pinned-offscreen {
  position: fixed;
  top: -9999px;
  left: -9999px;
  visibility: hidden;
  pointer-events: none;
}

/* Same heading language as the Projects page groups: dot, plain label,
   count pill. Sticky, so the group name parks under the pinned toolbar. */
.tracker-shot-group-heading {
  position: sticky;
  top: calc(var(--tracker-toolbar-height, 56px) - 1px);
  z-index: 12;
  max-width: 100%;
  min-height: 34px;
  margin: 16px 0 0;
  gap: var(--v-space-2);
  font-size: var(--v-text-base);
  font-weight: 650;
  letter-spacing: 0;
  text-transform: none;
}

.tracker-shot-group-count {
  min-width: 20px;
  background: color-mix(in srgb, var(--v-text) 6%, transparent);
  box-shadow: none;
  font-size: var(--v-text-xs);
  font-weight: 500;
}

.tracker-shot-group-heading::before {
  content: '';
  position: absolute;
  inset: -4px calc(var(--tracker-list-pad-x, 18px) * -1);
  z-index: -1;
  background: var(--v-bg-base);
  -webkit-mask-image: linear-gradient(180deg, #000 0%, #000 74%, transparent 100%);
          mask-image: linear-gradient(180deg, #000 0%, #000 74%, transparent 100%);
  pointer-events: none;
}

.tracker-row-list > .tracker-shot-group-heading:first-child,
.tracker-archive-list > .tracker-shot-group-heading:first-child,
.tracker-list-selectall + .tracker-shot-group-heading,
.tracker-virtual-groups > .tracker-shot-group:first-child > .tracker-shot-group-heading {
  margin-top: 2px;
}

.tracker-row-list.is-grid-view .tracker-shot-group-heading,
.tracker-archive-list.is-grid-view .tracker-shot-group-heading {
  grid-column: 1 / -1;
}

.tracker-shot-group-dot {
  width: 7px;
  height: 7px;
  flex: 0 0 auto;
  border-radius: var(--v-radius-full);
  margin-right: 2px;
}

.tracker-shot-group-icon {
  width: 13px;
  height: 13px;
  flex: 0 0 auto;
  color: var(--v-text-muted);
}

.tracker-shot-group-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--v-text-secondary);
}

.tracker-shot-group-actions {
  order: 91;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex: 0 0 auto;
  opacity: 0;
  pointer-events: none;
  transform: translateX(-2px);
  transition:
    opacity var(--v-transition-fast),
    transform var(--v-transition-fast);
}

.tracker-shot-group-heading:hover .tracker-shot-group-actions,
.tracker-shot-group-heading:focus-within .tracker-shot-group-actions {
  opacity: 1;
  pointer-events: auto;
  transform: translateX(0);
}

.tracker-tag-reorder-btn {
  width: 22px;
  height: 22px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid transparent;
  border-radius: var(--v-button-radius);
  background: transparent;
  color: var(--v-text-muted);
  cursor: pointer;
  transition:
    background var(--v-transition-fast),
    border-color var(--v-transition-fast),
    color var(--v-transition-fast),
    opacity var(--v-transition-fast);
}

.tracker-tag-reorder-btn:hover:not(:disabled) {
  border-color: var(--v-control-border);
  background: color-mix(in srgb, var(--v-surface-inset) 74%, transparent);
  color: var(--v-text-secondary);
}

.tracker-tag-reorder-btn:focus-visible {
  outline: none;
  border-color: color-mix(in srgb, var(--v-accent) 42%, var(--v-control-border));
  box-shadow: 0 0 0 3px var(--v-accent-muted);
}

.tracker-tag-reorder-btn:disabled {
  cursor: default;
  opacity: 0.28;
}

.tracker-tag-reorder-btn .icon {
  width: 13px;
  height: 13px;
}

.empty-shots {
  min-height: 220px;
}

.tracker-empty-action {
  margin-top: var(--v-space-3);
}

.tracker-archive-shelf {
  margin-top: 24px;
  padding-top: 12px;
  border-top: 1px solid var(--v-divider);
}

.tracker-archive-toggle {
  width: 100%;
  min-height: 40px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 10px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--v-radius-md);
  background: transparent;
  color: var(--v-text-muted);
  font-family: var(--v-font);
  font-size: var(--v-text-sm);
  font-weight: 650;
  letter-spacing: 0;
  cursor: pointer;
  transition:
    background var(--v-transition-fast),
    border-color var(--v-transition-fast),
    color var(--v-transition-fast);
}

.tracker-archive-toggle:hover {
  border-color: var(--v-control-border);
  background: color-mix(in srgb, var(--v-surface-inset) 70%, transparent);
  color: var(--v-text);
}

.tracker-archive-shelf.is-open .tracker-archive-toggle {
  color: var(--v-text-secondary);
}

.tracker-archive-toggle:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--v-accent-muted);
}

.tracker-archive-toggle__lead {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  gap: 9px;
}

.tracker-archive-toggle__lead .icon,
.tracker-archive-toggle__chevron {
  width: 14px;
  height: 14px;
}

.tracker-archive-toggle__count {
  min-width: 20px;
  height: 18px;
  padding: 0 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--v-radius-full);
  background: color-mix(in srgb, var(--v-text) 6%, transparent);
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.tracker-archive-toggle__chevron {
  transition: transform var(--v-transition-fast);
}

.tracker-archive-shelf.is-open .tracker-archive-toggle__chevron {
  transform: rotate(180deg);
}

.tracker-archive-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 0 0;
}

.tracker-archive-list.is-grid-view:not(.is-virtualized) {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr));
  align-items: start;
  gap: 18px;
}

.tracker-archive-list.is-grid-view.is-virtualized {
  gap: 18px;
}

.tracker-archive-list.is-grid-view .tracker-list-selectall {
  grid-column: 1 / -1;
}

/* ─── Select-all (checkbox box aligns to the page gutter) ───── */
.tracker-list-selectall {
  display: flex;
  align-items: center;
  margin: 0 0 12px;
  padding: 0;
  border-bottom: 0;
  background: transparent;
}

.tracker-list-selectall-archive {
  margin: 0 0 2px;
  padding: 0;
  border-bottom: 0;
  background: transparent;
}

.tracker-list-selectall-archive .tracker-header-select-btn {
  min-height: 34px;
}

.tracker-header-select-btn {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  min-height: 28px;
  padding: 0 10px 0 0;
  border: 1px solid transparent;
  border-radius: var(--v-button-radius);
  background: transparent;
  color: var(--v-text-muted);
  font-family: var(--v-font);
  font-size: var(--v-text-xs);
  font-weight: 600;
  letter-spacing: 0;
  text-transform: none;
  cursor: pointer;
  margin-left: var(--tracker-checkbox-nudge, -4.5px);
  transition:
    background var(--v-transition-fast),
    border-color var(--v-transition-fast),
    color var(--v-transition-fast),
    box-shadow var(--v-transition-fast);
}

.tracker-header-select-btn:hover {
  color: var(--v-text);
}

.tracker-header-select-btn:hover .tracker-header-select-box {
  border-color: var(--v-control-border-hover);
  background: var(--v-surface-inset-hover);
}

.tracker-header-select-btn:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--v-accent-muted);
}

.tracker-header-select-box {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
  border-radius: var(--v-radius-sm);
  margin: 0 calc((22px - 15px) / 2);
  background: color-mix(in srgb, var(--v-bg-base) 52%, var(--v-surface-panel));
  transition: border-color var(--v-transition-fast), background var(--v-transition-fast);
}

.tracker-header-select-btn[aria-pressed='true'] {
  color: var(--v-text);
}

.tracker-header-select-btn[aria-pressed='true'] .tracker-header-select-box {
  border-color: var(--v-accent);
  background: var(--v-accent);
  color: var(--v-bg-black);
}

.tracker-header-select-box .icon {
  width: 10px;
  height: 10px;
}

.tracker-list-selectall-label {
  flex: 1;
}

@media (max-width: 768px) {
  .tracker-list-region {
    --tracker-checkbox-nudge: 0px;
    padding: 8px var(--tracker-list-pad-x) var(--v-space-5);
  }

  .shot-tracker.has-bulk-bar .tracker-list-region {
    padding-bottom: 280px;
  }

  .tracker-row-list {
    gap: 10px;
  }

  .tracker-archive-list {
    gap: 14px;
  }

  .tracker-shot-group-heading {
    width: 100%;
    min-height: 32px;
    margin: 12px 0 2px;
    padding: 0;
    gap: 8px;
  }

  .tracker-shot-group-heading.has-actions {
    min-height: 40px;
  }

  .tracker-shot-group-dot {
    width: 6px;
    height: 6px;
  }

  .tracker-shot-group-actions {
    opacity: 1;
    pointer-events: auto;
    transform: none;
    gap: var(--v-space-1);
  }

  .tracker-tag-reorder-btn {
    width: 40px;
    height: 40px;
    border-radius: var(--v-button-radius);
    border-color: color-mix(in srgb, var(--v-control-border) 76%, transparent);
    background: color-mix(in srgb, var(--v-surface-inset) 62%, transparent);
  }

  .tracker-tag-reorder-btn .icon {
    width: 13px;
    height: 13px;
  }

  .tracker-list-selectall {
    margin: 0;
    padding: 0;
  }

  .tracker-header-select-btn {
    min-height: 44px;
    padding: 0 8px 0 0;
    font-size: var(--v-text-xs);
    font-weight: 650;
  }

  .tracker-header-select-box {
    width: 16px;
    height: 16px;
    margin: 0;
  }

  .tracker-list-selectall-archive {
    margin: 0 0 2px;
    padding: 0;
  }

  .tracker-archive-shelf {
    margin-top: var(--v-space-4);
  }

  .tracker-archive-toggle {
    min-height: 48px;
    padding: 0 12px;
  }

}
</style>
