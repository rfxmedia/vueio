<template>
  <article
    class="tracker-row-card v-card"
    :data-tracker-shot-id="shotRef"
    :data-tracker-shot-code="shot.shot_id || shot.shot_code"
    :class="[
      `status-${shot.status}`,
      {
        'drag-over': isDragOver,
        'is-reorderable': canReorderShots,
        'has-assignee': showShotAssignees,
        'has-utility': hasUtility,
        'has-open-picker': hasOpenPicker,
        'has-open-version-switcher': versionSwitcherOpen,
        'is-selected': isSelected,
        'selection-enabled': selectionEnabled,
        'is-mobile-card': isMobileCard,
        'is-grid-card': isGridCard,
        'is-action-busy': shotActionBusy,
        'is-version-drop-target': Boolean(drop),
        'is-version-drop-blocked': Boolean(drop) && drop.zone === 'main' && Boolean(dropBlockedReason),
      },
    ]"
    :draggable="canReorderShots"
    @dragstart="canReorderShots && onDragStart($event, index)"
    @dragover.prevent="canReorderShots && onDragOver($event, index)"
    @dragleave="onDragLeave"
    @drop="canReorderShots && onDrop($event, index)"
    @dragend="onDragEnd"
  >
    <div
      v-if="drop"
      class="v-drop-overlay tracker-version-drop"
      :class="{ 'is-blocked': drop.zone === 'main' && Boolean(dropBlockedReason) }"
      role="status"
      aria-live="polite"
    >
      <div class="v-drop-overlay-inner tracker-version-drop__inner" :class="{ 'is-idle': drop.zone !== 'main' }">
        <span class="tracker-version-drop__icon" aria-hidden="true">
          <svg class="icon"><use :href="dropBlockedReason ? '#icon-close' : drop.kind === 'files' ? '#icon-layers' : '#icon-upload'" /></svg>
        </span>
        <span class="tracker-version-drop__copy">
          <strong>{{ dropTitle }}</strong>
          <span>{{ dropDetail }}</span>
        </span>
      </div>
      <div v-if="extraDropTargets.length" class="tracker-extra-drop">
        <div
          v-for="target in extraDropTargets"
          :key="target.zone"
          class="tracker-extra-drop__target"
          :class="{ 'is-active': drop.zone === target.zone, 'is-needed': target.needed }"
          :data-drop-zone="target.zone"
        >
          <svg class="icon" aria-hidden="true"><use :href="target.needed ? '#icon-plus' : '#icon-layers'" /></svg>
          <span>{{ target.label }}</span>
          <span v-if="target.needed" class="tracker-extra-drop__state">Needed</span>
        </div>
      </div>
    </div>

    <div
      v-if="selectionEnabled"
      class="tracker-row-card__select"
    >
      <button
        class="tracker-row-select-btn"
        type="button"
        :aria-label="isSelected ? `Deselect ${shot.shot_id}` : `Select ${shot.shot_id}`"
        :aria-pressed="isSelected ? 'true' : 'false'"
        @click.stop="toggleShotSelected(shot)"
      >
        <span class="tracker-row-select-box v-checkbox-box" aria-hidden="true">
          <svg v-if="isSelected" class="icon"><use href="#icon-check" /></svg>
        </span>
      </button>
    </div>

    <div class="tracker-row-card__preview">
      <ShotVersionStack
        compact
        :shot="shot"
        :can-add-versions="canAddVersions"
        :can-delete-versions="canDeleteShots"
        :can-download-versions="showShotDownloads"
        :can-compare-versions="canCompareVersions"
        :compare-versions="startTrackerVersionCompare"
        :publication-controls-enabled="publicationControlsEnabled"
        :update-version-publication="updateTrackerVersionPublication"
        :share-mode="shareMode"
        :is-mobile="isMobile"
        :delete-shot-version="deleteShotVersion"
        :download-version="handleDownloadVersion"
        :copy-version-path="canCopyFilePaths ? copyVersionPath : null"
        :prefetch-version-path="prefetchVersionPath"
        :get-shot-versions="getShotVersions"
        :open-shot-video="openShotVideo"
        :play-shot-version="playShotVersion"
        :open-version-upload="openVersionUpload"
        :get-thumbnail-url="getThumbnailUrl"
        :get-scrub-preview-url="getScrubPreviewUrl"
        :get-shot-duration-label="getShotDurationLabel"
        :get-media-duration-label="getMediaDurationLabel"
        :fetch-batch-media-info="fetchBatchMediaInfo"
        :format-version-label="formatVersionLabel"
        :format-version-date-short="formatVersionDateShort"
        @open-change="versionSwitcherOpen = $event"
      />
    </div>

    <div class="tracker-row-card__body">
      <header class="trc-head">
        <div class="trc-ident">
          <TrackerRowMeta
            :shot="shot"
            :formatted-updated="formattedUpdated"
            :can-edit-shot-name="canEditShotName"
            :share-mode="shareMode"
            :save-shot="commitShotName"
          />
        </div>

        <div class="trc-controls" :class="{ 'has-assignee': showShotAssignees }">
          <div class="trc-control-cell is-status">
            <TrackerInlineSelect
              tone="status"
              :label="formatStatus(shot.status)"
              :accent="getTrackerStatusColor(shot.status)"
              :accent-text="getTrackerStatusTextColor(shot.status)"
              :open="statusPickerOpen"
              :flip-up="pickerFlipUp"
              @trigger="toggleShotStatusPicker($event, shot.shot_id)"
              @close="closeStatusPicker"
            >
              <template #leading>
                <span class="status-dot" :class="`dot-${shot.status}`"></span>
              </template>
              <template #menu>
                <div class="tracker-select-list">
                  <button
                    v-for="s in STATUS_ORDER"
                    :key="s"
                    class="status-option tracker-select-option v-dropdown-item"
                    :class="{ active: shot.status === s }"
                    type="button"
                    role="menuitemradio"
                    :aria-checked="shot.status === s ? 'true' : 'false'"
                    @click="selectStatus(shot, s)"
                  >
                    <span class="status-dot" :class="`dot-${s}`"></span>
                    <span class="tracker-select-option-label">{{ formatStatus(s) }}</span>
                    <svg v-if="shot.status === s" class="icon tracker-select-check"><use href="#icon-check" /></svg>
                  </button>
                </div>
              </template>
            </TrackerInlineSelect>
          </div>

          <TrackerTagSelect
            class="trc-control-cell is-category"
            :shot="shot"
            :open="categoryPickerOpen"
            :flip-up="pickerFlipUp"
          />

          <TrackerAssigneeSelect
            v-if="showShotAssignees"
            class="trc-control-cell is-assignee"
            :shot="shot"
            :open="assigneePickerOpen"
            :flip-up="pickerFlipUp"
          />
        </div>
      </header>

      <div class="trc-copy">
        <button
          v-if="showBriefPreview !== false"
          class="trc-brief"
          type="button"
          :class="{ 'is-empty': briefPreviewEmpty }"
          :aria-label="`Open brief for ${shot.shot_id || 'shot'}`"
          @click.stop="openBriefVideo(shot)"
        >
          <span class="trc-brief-lead" aria-hidden="true">
            <span class="trc-brief-icon">
              <svg class="icon"><use href="#icon-info" /></svg>
            </span>
          </span>
          <div class="trc-brief-main">
            <span class="trc-section-tag trc-brief-tag">Brief</span>
            <span class="trc-brief-body">{{ briefText }}</span>
          </div>
          <span class="trc-open-hint" aria-hidden="true">
            <svg viewBox="0 0 13 13" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M2.5 6.5H10.5M10.5 6.5L7 3M10.5 6.5L7 10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>

        <button
          class="trc-note"
          type="button"
          :class="{ 'is-empty': latestPreviewEmpty }"
          :aria-label="`Open latest notes for ${shot.shot_id || 'shot'}`"
          @click.stop="openShotVideo(shot)"
        >
          <span class="trc-note-lead" aria-hidden="true">
            <span class="trc-note-icon">
              <svg class="icon"><use href="#icon-comment" /></svg>
            </span>
            <span v-if="latestCommentCount > 0" class="trc-note-count">{{ latestCommentCount }}</span>
          </span>
          <div class="trc-note-main">
            <span class="trc-section-tag trc-note-tag">Latest notes</span>
            <span class="trc-note-body">{{ latestNoteText }}</span>
          </div>
          <span class="trc-open-hint" aria-hidden="true">
            <svg viewBox="0 0 13 13" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M2.5 6.5H10.5M10.5 6.5L7 3M10.5 6.5L7 10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>
        <TrackerShotExtras v-if="showExtrasRow" :shot="shot" :stacked="isMobileCard" />
      </div>
    </div>

    <div
      v-if="hasUtility"
      class="tracker-row-card__utility"
      :class="{ 'is-centered': centerUtilityAction }"
    >
      <div
        class="tracker-row-card__utility-actions"
        :class="{ 'is-centered': centerUtilityAction }"
      >
        <button
          v-if="showUtilityCopyPath"
          class="tracker-utility-btn v-icon-action"
          type="button"
          title="Copy the path of the latest version"
          aria-label="Copy the path of the latest version"
          @pointerenter="prefetchVersionPath(latestVersion)"
          @focus="prefetchVersionPath(latestVersion)"
          @click.stop="copyVersionPath(latestVersion)"
        >
          <svg class="icon"><use href="#icon-copy" /></svg>
        </button>
        <button
          v-if="showUtilityAddExtra"
          class="tracker-utility-btn v-icon-action"
          type="button"
          title="Add an extra, such as an alpha matte"
          aria-label="Add an extra"
          @click.stop="openAddExtras(shot)"
        >
          <svg class="icon"><use href="#icon-layers" /></svg>
        </button>
        <button
          v-if="showUtilityDownload"
          class="tracker-utility-btn v-icon-action"
          type="button"
          :title="downloadLatestLabel"
          :aria-label="downloadLatestLabel"
          @click.stop="downloadLatest"
        >
          <svg class="icon"><use href="#icon-download" /></svg>
        </button>
        <button
          v-if="showUtilityArchive"
          class="tracker-utility-btn v-icon-action"
          type="button"
          :disabled="shotActionBusy"
          :aria-busy="shotActionBusy ? 'true' : 'false'"
          title="Move shot to Archived"
          aria-label="Move shot to Archived"
          @click.stop="archiveShot(shot)"
        >
          <svg class="icon" :class="{ 'is-spinning': shotActionBusy }"><use :href="shotActionBusy ? '#icon-loader' : '#icon-inbox'" /></svg>
        </button>
        <button
          v-if="showUtilityRestore"
          class="tracker-utility-btn v-icon-action"
          type="button"
          :disabled="shotActionBusy"
          :aria-busy="shotActionBusy ? 'true' : 'false'"
          title="Restore shot"
          aria-label="Restore shot"
          @click.stop="restoreShot(shot)"
        >
          <svg class="icon" :class="{ 'is-spinning': shotActionBusy }"><use :href="shotActionBusy ? '#icon-loader' : '#icon-undo'" /></svg>
        </button>
        <button
          v-if="showUtilityDelete"
          class="tracker-utility-btn tracker-utility-btn-danger v-icon-action is-danger"
          type="button"
          :disabled="shotActionBusy"
          :aria-busy="shotActionBusy ? 'true' : 'false'"
          title="Delete shot permanently"
          aria-label="Delete shot permanently"
          @click.stop="deleteShot(shot)"
        >
          <svg class="icon" :class="{ 'is-spinning': shotActionBusy }"><use :href="shotActionBusy ? '#icon-loader' : '#icon-trash'" /></svg>
        </button>
      </div>
    </div>
  </article>
</template>

<script setup>
import { computed, ref } from 'vue'
import { buildVersionCommentBatchTarget } from '../../lib/commentTargets'
import { getTrackerStatusColor, getTrackerStatusTextColor } from '../../lib/trackerCatalogs'
import { useTrackerStore } from '../../ownership/tracker'
import ShotVersionStack from './ShotVersionStack.vue'
import TrackerAssigneeSelect from './TrackerAssigneeSelect.vue'
import TrackerInlineSelect from './TrackerInlineSelect.vue'
import TrackerRowMeta from './TrackerRowMeta.vue'
import TrackerShotExtras from './TrackerShotExtras.vue'
import TrackerTagSelect from './TrackerTagSelect.vue'

const props = defineProps({
  canReorderShots: Boolean,
  isDragOver: Boolean,
  index: {
    type: Number,
    required: true,
  },
  presentation: {
    type: String,
    default: 'list',
  },
  selectionEnabled: Boolean,
  selected: Boolean,
  statusPickerOpen: Boolean,
  categoryPickerOpen: Boolean,
  assigneePickerOpen: Boolean,
  pickerFlipUp: Boolean,
  shot: {
    type: Object,
    required: true,
  },
  toggleShotSelected: {
    type: Function,
    required: true,
  },
  // A drag over this card, from TrackerSurface: { kind, zone, fileCount, extras, blockedReason, itemName }.
  drop: {
    type: Object,
    default: null,
  },
})

const {
  STATUS_ORDER,
  archiveShot,
  canAddExtraFiles,
  canAddVersions,
  canArchiveShots,
  canCopyFilePaths,
  canDeleteShots,
  canCompareShotVersions,
  canEditShotName,
  commentCounts,
  copyVersionPath,
  deleteShot,
  deleteShotVersion,
  downloadShotFile,
  downloadShotVersion,
  downloadShotVersionPackage,
  fetchBatchMediaInfo,
  formatShotLatestAdded,
  formatStatus,
  formatVersionDateShort,
  formatVersionLabel,
  getBriefPreviewText,
  getExtraSlots,
  getLatestPreviewText,
  getLatestShotFile,
  getMediaDurationLabel,
  getShotDurationLabel,
  getShotVersions,
  getThumbnailUrl,
  getUploadsFor,
  getScrubPreviewUrl,
  hasExtraUploads,
  isBriefPreviewEmpty,
  isLatestPreviewEmpty,
  isShotActionBusy,
  isMobile,
  onDragEnd,
  onDragLeave,
  onDragOver,
  onDragStart,
  onDrop,
  openAddExtras,
  openBriefVideo,
  openShotVideo,
  openVersionUpload,
  playShotVersion,
  prefetchVersionPath,
  publicationControlsEnabled,
  restoreShot,
  saveShot,
  saveShotName,
  selectStatus,
  shareMode,
  showBriefPreview,
  showShotAssignees,
  showShotDownloads,
  showStatusPicker,
  startTrackerVersionCompare,
  toggleShotStatusPicker,
  updateTrackerVersionPublication,
} = useTrackerStore()

const versionSwitcherOpen = ref(false)
const showUtilityDownload = computed(() => (
  showShotDownloads.value && !!getLatestShotFile(props.shot)
))

const latestVersion = computed(() => props.shot?.versions?.at(-1) || null)
const formattedUpdated = computed(() => formatShotLatestAdded(props.shot))
const canCompareVersions = computed(() => canCompareShotVersions(props.shot))
const showExtrasRow = computed(() => Boolean(
  props.shot?.extras?.length
  || latestVersion.value?.extras?.length
  || hasExtraUploads?.value,
))

function handleDownloadVersion(version) {
  downloadShotVersion(props.shot, version)
}

const showUtilityCopyPath = computed(() => (
  canCopyFilePaths.value && latestVersion.value?.exists === true
))

const latestExtraCount = computed(() => getExtraSlots(props.shot, latestVersion.value).filter(slot => slot.file).length)

const downloadLatestLabel = computed(() => {
  const count = latestExtraCount.value
  if (!count) return 'Download latest version'
  return `Download ${formatVersionLabel(latestVersion.value)} with ${count} ${count === 1 ? 'extra' : 'extras'}`
})

function downloadLatest() {
  if (latestExtraCount.value) void downloadShotVersionPackage(props.shot, latestVersion.value)
  else downloadShotFile(props.shot)
}

// Shots with extras add more from their Extras row.
const showUtilityAddExtra = computed(() => (
  canAddExtraFiles.value && Boolean(latestVersion.value) && !(props.shot?.extras || []).length
))

const showUtilityDelete = computed(() => (
  canDeleteShots.value &&
  !shareMode.value &&
  !!props.shot?.archived_at
))

const showUtilityArchive = computed(() => (
  canArchiveShots.value &&
  !shareMode.value &&
  !props.shot?.archived_at &&
  typeof archiveShot === 'function'
))

const showUtilityRestore = computed(() => (
  canArchiveShots.value &&
  !shareMode.value &&
  !!props.shot?.archived_at &&
  typeof restoreShot === 'function'
))

const hasUtility = computed(() => showUtilityDownload.value || showUtilityCopyPath.value || showUtilityAddExtra.value || showUtilityArchive.value || showUtilityRestore.value || showUtilityDelete.value)

const centerUtilityAction = computed(() => (
  shareMode.value &&
  showUtilityDownload.value &&
  !showUtilityArchive.value &&
  !showUtilityRestore.value &&
  !showUtilityDelete.value
))

const hasOpenPicker = computed(() => (
  props.statusPickerOpen ||
  props.categoryPickerOpen ||
  props.assigneePickerOpen
))

function closeStatusPicker() {
  showStatusPicker.value = null
}

const isSelected = computed(() => props.selected)
const shotRef = computed(() => String(
  props.shot?.id || props.shot?._originalId || props.shot?.shot_id || props.shot?.shot_code || '',
))
const nextVersionLabel = computed(() => `V${(getShotVersions(props.shot) || []).length + 1}`)
const shotLabel = computed(() => props.shot?.shot_id || props.shot?.shot_code || 'this shot')
const dropBlockedReason = computed(() => {
  if (props.drop?.kind !== 'files') return props.drop?.blockedReason || ''
  return latestVersion.value ? '' : 'Add a version first. Extras go with a version.'
})
const dropTitle = computed(() => {
  if (props.drop?.kind === 'files') {
    return dropBlockedReason.value ? 'Cannot add extras yet' : `Drop to add extras to ${formatVersionLabel(latestVersion.value)}`
  }
  return dropBlockedReason.value ? 'Cannot add this version' : `Drop to add ${nextVersionLabel.value}`
})
const dropDetail = computed(() => {
  if (dropBlockedReason.value) return dropBlockedReason.value
  if (props.drop?.kind === 'files') return `You choose what each file is · ${shotLabel.value}`
  return props.drop?.itemName ? `${props.drop.itemName} → ${shotLabel.value}` : `Add to ${shotLabel.value}`
})
// Drop targets for extras: the latest version's needed extras take one file;
// a sidebar file can also become a new extra.
const extraDropTargets = computed(() => {
  const version = latestVersion.value
  if (!props.drop?.extras || !version) return []
  const needed = props.drop.fileCount === 1
    ? getExtraSlots(props.shot, version).filter(slot => !slot.file && !getUploadsFor(props.shot, version).some(upload => upload.extraId === slot.id))
    : []
  return [
    ...(props.drop.kind === 'project' ? [{ zone: 'extra', label: `Extra of ${formatVersionLabel(version)}` }] : []),
    ...needed.map(slot => ({ zone: `needed:${slot.id}`, label: slot.note ? `${slot.name} · ${slot.note}` : slot.name, needed: true })),
  ]
})
const shotActionBusy = computed(() => (
  typeof isShotActionBusy === 'function' && isShotActionBusy(props.shot)
))
const commitShotName = typeof saveShotName === 'function' ? saveShotName : saveShot

const isMobileCard = computed(() => isMobile.value || props.presentation === 'grid')
const isGridCard = computed(() => props.presentation === 'grid')

const LOADING_LABEL = 'Loading comments...'

const briefPreviewEmpty = computed(() => isBriefPreviewEmpty(props.shot))
const briefText = computed(() => {
  const raw = getBriefPreviewText(props.shot)
  if (briefPreviewEmpty.value) {
    if (raw === LOADING_LABEL) return raw
    return 'No brief written yet. Leave a comment on V1 to start one.'
  }
  return raw
})

const latestPreviewEmpty = computed(() => isLatestPreviewEmpty(props.shot))
const latestNoteText = computed(() => {
  const raw = getLatestPreviewText(props.shot)
  if (latestPreviewEmpty.value) {
    if (raw === LOADING_LABEL) return raw
    return 'No new notes yet'
  }
  return raw
})

const latestCommentCount = computed(() => {
  const versions = getShotVersions(props.shot) || []
  const latestVersion = versions[versions.length - 1]
  const target = buildVersionCommentBatchTarget(latestVersion)
  if (!target?.key) return 0
  return commentCounts.value[target.key] || 0
})
</script>

<style scoped>
/* ─── Card shell ─────────────────────────────────────────── */
.tracker-row-card {
  --tracker-row-thumb-width: 296px;
  /* Brief, Latest notes and Extras share one height on stacked cards. */
  --trc-mobile-row-height: 54px;
  --trc-mobile-copy-line-height: 16px;
  --tracker-row-status-border: var(--v-surface-border-strong);
  --tracker-row-status-border-hover: color-mix(in srgb, var(--tracker-row-status-surface) 88%, white);
  --tracker-row-status-surface: var(--v-surface-canvas);
  --tracker-row-status-surface-hover: color-mix(in srgb, var(--v-surface-canvas) 86%, var(--v-surface-inline));
  --tracker-row-shadow: 0 1px 0 rgba(255, 255, 255, 0.035) inset;
  --tracker-row-shadow-hover: 0 1px 0 rgba(255, 255, 255, 0.045) inset;
  position: relative;
  display: grid;
  grid-template-columns:
    var(--tracker-row-thumb-width)
    minmax(0, 1fr)
    var(--tracker-utility-width, 46px);
  grid-template-areas: 'preview body utility';
  align-items: stretch;
  gap: 0;
  border-radius: var(--v-radius-lg);
  background: var(--tracker-row-status-surface);
  border-color: var(--tracker-row-status-border);
  box-shadow: var(--tracker-row-shadow);
  transition:
    border-color var(--v-transition-fast),
    background var(--v-transition-fast),
    box-shadow var(--v-transition-fast);
  overflow: visible;
}

.tracker-row-card.is-reorderable {
  cursor: grab;
}

.tracker-row-card.is-reorderable:active {
  cursor: grabbing;
}

.tracker-row-card.is-version-drop-target {
  z-index: 13;
}

.tracker-version-drop {
  z-index: 10;
  padding: var(--v-space-4);
  border-color: color-mix(in srgb, var(--v-accent) 72%, var(--v-control-border));
  border-radius: inherit;
  background: color-mix(in srgb, var(--v-surface-canvas) 90%, transparent);
}

.tracker-version-drop__inner {
  max-width: min(100%, 440px);
  flex-direction: row;
  gap: var(--v-space-3);
  padding: var(--v-space-3) var(--v-space-4);
  border: 1px solid var(--v-control-border-hover);
  border-radius: var(--v-radius-md);
  background: var(--v-surface-raised);
  box-shadow: var(--v-surface-shadow-raised);
}

.tracker-version-drop__icon {
  width: 34px;
  height: 34px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid color-mix(in srgb, var(--v-accent) 28%, var(--v-control-border));
  border-radius: var(--v-radius-md);
  background: var(--v-accent-subtle);
  color: var(--v-accent);
}

.tracker-version-drop__icon .icon {
  width: 16px;
  height: 16px;
}

.tracker-version-drop__copy {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.tracker-version-drop__copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
}

.tracker-version-drop__copy strong {
  color: var(--v-text);
  font-size: var(--v-text-base);
  font-weight: 700;
  white-space: nowrap;
}

.tracker-version-drop__copy span {
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.tracker-version-drop {
  flex-direction: column;
  gap: var(--v-space-3);
}

.tracker-version-drop__inner.is-idle {
  box-shadow: none;
}

.tracker-version-drop__inner.is-idle > * {
  opacity: 0.5;
}

/* Extras targets take pointer events so the surface can tell which one is under the pointer. */
.tracker-extra-drop {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--v-space-2);
  max-width: 100%;
}

.tracker-extra-drop__target {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 260px;
  height: 34px;
  padding: 0 14px;
  border: 1px dashed var(--v-control-border-hover);
  border-radius: 999px;
  background: var(--v-surface-raised);
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  font-weight: 600;
  pointer-events: auto;
  transition: background 120ms ease, border-color 120ms ease, color 120ms ease;
}

.tracker-extra-drop__target > span:first-of-type {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tracker-extra-drop__target .icon {
  width: 13px;
  height: 13px;
  flex: none;
  pointer-events: none;
}

.tracker-extra-drop__target > span {
  pointer-events: none;
}

.tracker-extra-drop__target.is-needed {
  border-color: color-mix(in srgb, var(--v-warning) 50%, transparent);
}

.tracker-extra-drop__state {
  flex: none;
  color: color-mix(in srgb, var(--v-warning) 85%, var(--v-text));
  font-size: var(--v-text-xs);
}

.tracker-extra-drop__target.is-active {
  border-style: solid;
  border-color: var(--v-accent);
  background: var(--v-accent-subtle);
  color: var(--v-text);
}

.tracker-version-drop.is-blocked {
  border-color: var(--v-danger-border);
}

.tracker-version-drop.is-blocked .tracker-version-drop__icon {
  border-color: var(--v-danger-border);
  background: var(--v-danger-bg);
  color: var(--v-danger);
}

.tracker-row-card.selection-enabled {
  grid-template-columns:
    var(--tracker-selection-width, 28px)
    var(--tracker-row-thumb-width)
    minmax(0, 1fr)
    var(--tracker-utility-width, 46px);
  grid-template-areas: 'select preview body utility';
  background: transparent;
  border-color: transparent;
  box-shadow: none;
}

.tracker-row-card:hover {
  border-color: var(--tracker-row-status-border-hover);
  background: var(--tracker-row-status-surface-hover);
  box-shadow: var(--tracker-row-shadow-hover);
}

.tracker-row-card.selection-enabled:hover {
  border-color: transparent;
  background: transparent;
}

.tracker-row-card.selection-enabled::after {
  content: '';
  position: absolute;
  z-index: 0;
  inset: 0 0 0 calc(var(--tracker-selection-width, 28px) + var(--tracker-row-thumb-width));
  border: 1px solid var(--tracker-row-status-border);
  border-left: 0;
  border-radius: 0 var(--v-radius-lg) var(--v-radius-lg) 0;
  background: var(--tracker-row-status-surface);
  box-shadow: none;
  transition: border-color var(--v-transition-fast), background var(--v-transition-fast);
  pointer-events: none;
}

.tracker-row-card.selection-enabled .tracker-row-card__preview {
  --tracker-row-preview-border: var(--tracker-row-status-border);
}

.tracker-row-card.selection-enabled:hover::after {
  border-color: var(--tracker-row-status-border-hover);
  background: var(--tracker-row-status-surface-hover);
  box-shadow: var(--tracker-row-shadow-hover);
}

.tracker-row-card.selection-enabled:hover .tracker-row-card__preview {
  --tracker-row-preview-border: var(--tracker-row-status-border-hover);
}

.tracker-row-card.has-open-picker {
  z-index: calc(var(--v-z-dropdown) + 12);
}

.tracker-row-card.has-open-version-switcher {
  z-index: calc(var(--v-z-dropdown) + 8);
}

.tracker-row-card.drag-over,
.tracker-row-card.is-selected,
.tracker-row-card.is-activity-focus {
  background: color-mix(in srgb, var(--v-accent) 7%, var(--tracker-row-status-surface));
  border-color: color-mix(in srgb, var(--v-accent) 28%, var(--tracker-row-status-border));
}

.tracker-row-card.selection-enabled.drag-over,
.tracker-row-card.selection-enabled.is-selected,
.tracker-row-card.selection-enabled.is-activity-focus {
  background: transparent;
  border-color: transparent;
}

.tracker-row-card.selection-enabled.drag-over::after,
.tracker-row-card.selection-enabled.is-selected::after,
.tracker-row-card.selection-enabled.is-activity-focus::after {
  background: color-mix(in srgb, var(--v-accent) 7%, var(--tracker-row-status-surface));
  border-color: color-mix(in srgb, var(--v-accent) 28%, var(--tracker-row-status-border));
}

.tracker-row-card.selection-enabled.drag-over .tracker-row-card__preview,
.tracker-row-card.selection-enabled.is-selected .tracker-row-card__preview,
.tracker-row-card.selection-enabled.is-activity-focus .tracker-row-card__preview {
  --tracker-row-preview-border: color-mix(in srgb, var(--v-accent) 28%, var(--tracker-row-status-border));
  background: color-mix(in srgb, var(--v-accent) 7%, var(--tracker-row-status-surface));
}

.tracker-row-card.is-selected::before,
.tracker-row-card.is-activity-focus::before {
  content: '';
  position: absolute;
  inset: 10px auto 10px 0;
  width: 2px;
  border-radius: var(--v-radius-full);
  background: var(--v-accent);
}

.tracker-row-card.selection-enabled.is-selected::before {
  inset: 10px auto 10px var(--tracker-selection-width, 28px);
  z-index: 1;
}

/* ─── Select column ──────────────────────────────────────── */
.tracker-row-card__select {
  grid-area: select;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  padding: 0;
}

.tracker-row-select-btn {
  position: relative;
  z-index: 3;
  width: 22px;
  height: 22px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: var(--v-button-radius);
  background: transparent;
  color: var(--v-text);
  opacity: 1;
  cursor: pointer;
  box-shadow: none;
  /* Lines the 15px box up with the page gutter, not the 22px hit target. */
  transform: translateX(var(--tracker-checkbox-nudge, -4.5px));
  transition: opacity var(--v-transition-fast), background var(--v-transition-fast);
}

@media (hover: hover) and (pointer: fine) {
  .tracker-row-card:not(.is-mobile-card):not(.is-selected) .tracker-row-select-btn {
    opacity: 0;
  }

  .tracker-row-card:not(.is-mobile-card):hover .tracker-row-select-btn,
  .tracker-row-card:not(.is-mobile-card):focus-within .tracker-row-select-btn {
    opacity: 1;
  }
}

.tracker-row-select-btn:hover {
  background: var(--v-control-bg-hover);
}

.tracker-row-select-btn:focus-visible {
  outline: none;
  opacity: 1;
  box-shadow: 0 0 0 3px var(--v-accent-muted);
}

.tracker-row-select-box {
  width: 15px;
  height: 15px;
  margin-top: 0;
  flex: 0 0 auto;
  border-radius: var(--v-radius-sm);
  border-color: color-mix(in srgb, var(--v-control-border) 86%, white);
  background: var(--v-surface-inset);
  transition: border-color var(--v-transition-fast), background var(--v-transition-fast);
}

.tracker-row-card.is-selected .tracker-row-select-box {
  border-color: var(--v-accent);
  background: var(--v-accent);
  color: var(--v-bg-black);
}

.tracker-row-select-box .icon {
  width: 10px;
  height: 10px;
}

/* ─── Cell base ──────────────────────────────────────────── */
.tracker-row-card__preview,
.tracker-row-card__select,
.tracker-row-card__body,
.tracker-row-card__utility {
  min-width: 0;
  position: relative;
  z-index: 1;
}

/* ─── Preview ────────────────────────────────────────────── */
.tracker-row-card__preview {
  grid-area: preview;
  padding: 0;
  display: flex;
  align-items: stretch;
  border-radius: var(--v-radius-lg) 0 0 var(--v-radius-lg);
  overflow: hidden;
  background: var(--tracker-row-status-surface);
  box-shadow:
    inset 1px 0 0 var(--tracker-row-preview-border, var(--tracker-row-status-border)),
    inset 0 1px 0 var(--tracker-row-preview-border, var(--tracker-row-status-border)),
    inset 0 -1px 0 var(--tracker-row-preview-border, var(--tracker-row-status-border));
  transition: box-shadow var(--v-transition-fast), background var(--v-transition-fast);
}

.tracker-row-card__preview::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 4;
  border: 1px solid var(--tracker-row-preview-border, var(--tracker-row-status-border));
  border-right: 0;
  border-radius: var(--v-radius-lg) 0 0 var(--v-radius-lg);
  pointer-events: none;
  transition: border-color var(--v-transition-fast);
}

.tracker-row-card:hover .tracker-row-card__preview {
  background: var(--tracker-row-status-surface-hover);
  box-shadow:
    inset 1px 0 0 var(--tracker-row-preview-border, var(--tracker-row-status-border-hover)),
    inset 0 1px 0 var(--tracker-row-preview-border, var(--tracker-row-status-border-hover)),
    inset 0 -1px 0 var(--tracker-row-preview-border, var(--tracker-row-status-border-hover));
}

.tracker-row-card:hover .tracker-row-card__preview::after {
  border-color: var(--tracker-row-preview-border, var(--tracker-row-status-border-hover));
}

.tracker-row-card.has-open-version-switcher .tracker-row-card__preview {
  z-index: calc(var(--v-z-dropdown) + 9);
}

.tracker-row-card__preview :deep(.shot-version-stack),
.tracker-row-card__preview :deep(.version-wrapper) {
  width: 100%;
  min-height: 100%;
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview {
  padding: 8px;
}

/* A hairline ring keeps the frame from bleeding into the card on dark plates. */
.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.version-card)::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 3;
  border-radius: inherit;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
  pointer-events: none;
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.version-card:hover .v-media-thumb-image) {
  transform: scale(1.018);
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.shot-version-stack),
.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.version-wrapper) {
  height: auto;
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.version-card) {
  height: auto;
  min-height: 0;
  aspect-ratio: 16 / 9;
  border-radius: var(--v-radius-md);
  border: 0;
  box-shadow: none;
  overflow: hidden;
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.v-media-thumb),
.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.v-media-thumb-image) {
  border-radius: var(--v-radius-md);
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.shot-version-switcher) {
  top: 10px;
  left: 10px;
}

.tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.duration-badge.v-media-badge) {
  right: 10px;
  bottom: 10px;
}

/* ─── Body ───────────────────────────────────────────────── */
.tracker-row-card__body {
  container: trc-body / inline-size;
  grid-area: body;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 10px;
  padding: 12px 12px 12px 16px;
}

.tracker-row-card.has-open-picker .tracker-row-card__body {
  z-index: calc(var(--v-z-dropdown) + 13);
}

/* ─── Identity strip ─────────────────────────────────────── */
.trc-head {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.trc-ident {
  flex: 1 1 auto;
  min-width: 0;
}

.trc-controls {
  flex: 0 0 auto;
  display: grid;
  grid-template-columns: repeat(2, minmax(108px, 136px));
  gap: 6px;
  align-items: center;
}

.trc-controls.has-assignee {
  grid-template-columns: repeat(3, minmax(136px, 172px));
}

.trc-control-cell {
  display: flex;
  min-width: 0;
}

.trc-controls :deep(.tracker-inline-select),
.trc-controls :deep(.tracker-inline-select-trigger) {
  width: 100%;
  max-width: none;
}

.trc-controls :deep(.tracker-inline-select-trigger) {
  min-height: 32px;
  padding: 0 10px;
  border-radius: var(--v-button-radius);
  font-size: var(--v-text-sm);
}

.trc-controls :deep(.tracker-inline-select-label) {
  flex: 1 1 auto;
}

/* 144 chevrons on a full list is noise — keep them faint until you reach for one. */
.trc-controls :deep(.tracker-inline-select-chevron) {
  opacity: 0.4;
  transition: opacity var(--v-transition-fast);
}

.tracker-row-card:hover .trc-controls :deep(.tracker-inline-select-chevron),
.trc-controls :deep(.tracker-inline-select-trigger:hover .tracker-inline-select-chevron),
.trc-controls :deep(.tracker-inline-select.is-open .tracker-inline-select-chevron) {
  opacity: 0.85;
}

/* Status/tag/assignee tone treatment lives in TrackerInlineSelect, so the rows
   and the viewer topbar render the same value identically. */

/* ─── Combined Brief + Latest notes panel ────────────────── */
.trc-copy {
  --trc-lead-width: 36px;
  /* Fits the longest label ("Latest notes" measures about 66px at 11px/600)
     with a little air, so nothing silently clips. */
  --trc-label-width: 76px;
  display: flex;
  flex-direction: column;
  min-width: 0;
  border-radius: var(--v-radius-md);
  background: color-mix(in srgb, var(--v-surface-well) 78%, var(--v-surface-canvas));
  box-shadow: inset 0 0 0 1px var(--v-divider-subtle);
  overflow: hidden;
}

.trc-copy > :only-child {
  padding-top: 7px;
  padding-bottom: 7px;
}

.trc-brief + .trc-note::before {
  content: '';
  position: absolute;
  inset: 0 10px auto;
  height: 1px;
  background: rgba(255, 255, 255, 0.045);
  pointer-events: none;
}

.trc-brief {
  position: relative;
  display: grid;
  grid-template-columns: var(--trc-lead-width) minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 30px;
  padding: 7px 12px 6px 10px;
  border: 0;
  background: transparent;
  border-radius: 0;
  cursor: pointer;
  text-align: left;
  transition: background var(--v-transition-fast), color var(--v-transition-fast);
}

.trc-brief:hover,
.trc-brief:focus-visible {
  background: color-mix(in srgb, var(--v-bg-hover) 70%, transparent);
  outline: none;
}

.trc-brief:focus-visible {
  box-shadow: inset 0 0 0 2px var(--v-accent-muted);
}

.trc-brief-lead {
  display: inline-flex;
  align-items: center;
  width: var(--trc-lead-width);
  min-width: var(--trc-lead-width);
  flex-shrink: 0;
}

.trc-brief-icon {
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: color-mix(in srgb, var(--v-text-dim) 88%, transparent);
  transition: color var(--v-transition-fast);
}

.trc-brief.is-empty .trc-brief-icon {
  color: color-mix(in srgb, var(--v-text-dim) 78%, transparent);
}

.trc-brief-icon .icon {
  width: 15px;
  height: 15px;
}

/* Fixed label column so Brief and Notes copy starts on the same x. */
.trc-brief-main,
.trc-note-main {
  display: grid;
  grid-template-columns: var(--trc-label-width) minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.trc-section-tag {
  min-width: 0;
  color: var(--v-text-muted);
  font-family: var(--v-font);
  font-size: var(--v-text-xs);
  font-weight: 600;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: clip;
  transition: color var(--v-transition-fast);
}

.trc-brief-tag {
  color: color-mix(in srgb, var(--v-text-dim) 76%, transparent);
}

.trc-brief-body {
  flex: 1 1 auto;
  min-width: 0;
  font-size: var(--v-text-sm);
  line-height: 1.45;
  color: color-mix(in srgb, var(--v-text-muted) 94%, transparent);
  font-weight: 400;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  -webkit-mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 20px), transparent 100%);
          mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 20px), transparent 100%);
}

.trc-brief.is-empty .trc-brief-body {
  color: color-mix(in srgb, var(--v-text-dim) 90%, transparent);
  font-style: italic;
}

.trc-open-hint {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 13px;
  height: 13px;
  color: var(--v-text-muted);
  opacity: 0;
  transition: color var(--v-transition-fast), transform var(--v-transition-fast), opacity var(--v-transition-fast);
}

.trc-open-hint svg {
  width: 13px;
  height: 13px;
}

.trc-brief:hover .trc-open-hint,
.trc-brief:focus-visible .trc-open-hint,
.trc-note:hover .trc-open-hint,
.trc-note:focus-visible .trc-open-hint {
  color: var(--v-text-secondary);
  opacity: 1;
  transform: translateX(2px);
}

.trc-brief:hover .trc-brief-icon,
.trc-brief:focus-visible .trc-brief-icon {
  color: var(--v-text-muted);
}

.trc-brief:hover .trc-brief-tag,
.trc-brief:focus-visible .trc-brief-tag {
  color: var(--v-text-muted);
}

.trc-brief:hover .trc-brief-body,
.trc-brief:focus-visible .trc-brief-body {
  color: var(--v-text-secondary);
}

/* ─── Latest note row (same quiet system as Brief) ───────── */
.trc-note {
  position: relative;
  display: grid;
  grid-template-columns: var(--trc-lead-width) minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 30px;
  padding: 6px 12px 7px 10px;
  border: 0;
  background: transparent;
  box-shadow: none;
  border-radius: 0;
  cursor: pointer;
  text-align: left;
  transition: background var(--v-transition-fast);
}

/* Same luminance as the gray panel wash, just hue-shifted when notes exist */
.trc-note:not(.is-empty) {
  background: color-mix(
    in srgb,
    var(--v-accent) 9%,
    color-mix(in srgb, var(--v-bg-hover) 40%, transparent)
  );
}

/* A live-notes row earns a thin accent edge you can catch at a glance. */
.trc-note:not(.is-empty)::after {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: 2px;
  background: color-mix(in srgb, var(--v-accent) 70%, transparent);
  pointer-events: none;
}

.trc-note:hover,
.trc-note:focus-visible {
  background: color-mix(in srgb, var(--v-bg-hover) 70%, transparent);
  outline: none;
}

.trc-note:not(.is-empty):hover,
.trc-note:not(.is-empty):focus-visible {
  background: color-mix(
    in srgb,
    var(--v-accent) 13%,
    color-mix(in srgb, var(--v-bg-hover) 48%, transparent)
  );
}

.trc-note:focus-visible {
  box-shadow: inset 0 0 0 2px var(--v-accent-muted);
}

.trc-note-lead {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  width: var(--trc-lead-width);
  min-width: var(--trc-lead-width);
  flex-shrink: 0;
}

.trc-note-icon {
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: color-mix(in srgb, var(--v-text-dim) 88%, transparent);
  transition: color var(--v-transition-fast);
}

.trc-note:not(.is-empty) .trc-note-icon {
  color: color-mix(in srgb, var(--v-accent) 85%, var(--v-text));
}

.trc-note.is-empty:hover .trc-note-icon,
.trc-note.is-empty:focus-visible .trc-note-icon {
  color: var(--v-text-muted);
}

.trc-note-icon .icon {
  width: 15px;
  height: 15px;
}

.trc-note-count {
  min-width: 14px;
  font-family: var(--v-font);
  font-size: var(--v-text-xs);
  font-weight: 700;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0;
  text-align: left;
  color: color-mix(in srgb, var(--v-accent) 82%, var(--v-text-secondary));
}

.trc-note.is-empty .trc-note-count {
  color: var(--v-text-muted);
}

.trc-note-tag {
  color: color-mix(in srgb, var(--v-accent) 72%, var(--v-text-muted));
}

.trc-note.is-empty .trc-note-tag {
  color: color-mix(in srgb, var(--v-text-dim) 76%, transparent);
}

.trc-note-body {
  flex: 1 1 auto;
  min-width: 0;
  font-size: var(--v-text-sm);
  line-height: 1.45;
  color: var(--v-text-secondary);
  font-weight: 450;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  -webkit-mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 20px), transparent 100%);
          mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 20px), transparent 100%);
}

.trc-note.is-empty .trc-note-body {
  color: color-mix(in srgb, var(--v-text-dim) 90%, transparent);
  font-style: italic;
  font-weight: 400;
}

.trc-note:not(.is-empty):hover .trc-note-body,
.trc-note:not(.is-empty):focus-visible .trc-note-body {
  color: var(--v-text);
}

/* ─── Utility column ─────────────────────────────────────── */
.tracker-row-card__utility {
  grid-area: utility;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 0 7px 0 0;
}

.tracker-row-card__utility.is-centered {
  justify-content: center;
}

.tracker-row-card__utility-actions {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--tracker-utility-gap, 2px);
  opacity: 0;
  transform: translateX(4px);
  transition:
    opacity var(--v-transition-fast),
    transform var(--v-transition-fast);
}

.tracker-row-card:hover .tracker-row-card__utility-actions,
.tracker-row-card:focus-within .tracker-row-card__utility-actions {
  opacity: 1;
  transform: none;
}

.tracker-row-card__utility-actions.is-centered {
  justify-content: center;
}

.tracker-utility-btn {
  position: relative;
  width: 30px;
  min-width: 30px;
  height: 30px;
  min-height: 30px;
  z-index: 0;
  background: transparent;
  border-color: transparent;
  color: var(--v-text-muted);
}

.tracker-utility-btn:hover:not(:disabled) {
  background: var(--v-control-bg-hover);
  border-color: var(--v-control-border);
  color: var(--v-text);
}

.tracker-utility-btn .icon {
  width: 13px;
  height: 13px;
}

.tracker-utility-btn .icon.is-spinning {
  animation: v-spin 0.85s linear infinite;
}

/* ─── Status / category dots ─────────────────────────────── */
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: var(--v-radius-full);
  flex-shrink: 0;
}

.dot-not_started { background: var(--v-status-draft); }
.dot-in_progress { background: var(--v-status-active); }
.dot-waiting_review { background: var(--v-status-review); }
.dot-edits_requested { background: var(--v-status-hold); }
.dot-done { background: var(--v-status-done); }

/* The card body, not the window, decides the layout: the navigator and the
   details panel both take width from it. Controls share the title row only
   when every label fits; then they stack under the title, then wrap to two. */
@container trc-body (max-width: 759px) {
  .trc-head {
    flex-direction: column;
    align-items: stretch;
    gap: var(--v-space-2);
  }

  .trc-controls {
    width: 100%;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .trc-controls.has-assignee {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 1200px) {
  .tracker-row-card {
    --tracker-row-thumb-width: clamp(220px, 27vw, 300px);
  }
}

@container trc-body (max-width: 479px) {
  .trc-controls,
  .trc-controls.has-assignee {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }

  .trc-controls.has-assignee .trc-control-cell.is-status {
    grid-column: 1 / -1;
  }
}

/* ─── Responsive: mobile ─────────────────────────────────── */
.tracker-row-card.is-mobile-card {
    --trc-card-inset: 14px;
    --trc-thumb-overlay-inset: 10px;
    border-radius: var(--v-radius-lg);
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'preview'
      'title'
      'controls'
      'copy';
    align-items: start;
    row-gap: 0;
    padding: 0;
    overflow: visible;
    background: var(--tracker-row-status-surface);
    border: 1px solid var(--tracker-row-status-border);
    box-shadow: none;
}

.tracker-row-card.is-mobile-card:hover {
    background: var(--tracker-row-status-surface-hover);
    border-color: var(--tracker-row-status-border-hover);
}

.tracker-row-card.is-mobile-card.selection-enabled,
.tracker-row-card.is-mobile-card.selection-enabled:hover {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'preview'
      'title'
      'controls'
      'copy';
    background: var(--tracker-row-status-surface);
    border-color: var(--tracker-row-status-border);
}

.tracker-row-card.is-mobile-card.selection-enabled::after {
    content: none;
}

.tracker-row-card.is-mobile-card.selection-enabled.is-selected,
.tracker-row-card.is-mobile-card.is-selected {
    background: color-mix(in srgb, var(--v-accent) 8%, var(--v-surface-raised));
    border-color: color-mix(in srgb, var(--v-accent) 28%, var(--v-surface-border-soft));
}

.tracker-row-card.is-mobile-card.selection-enabled.is-selected::before {
    inset: 10px auto 10px 0;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview {
    grid-area: preview;
    position: relative;
    padding: var(--trc-card-inset) var(--trc-card-inset) 0;
    width: 100%;
    border-radius: var(--v-radius-lg) var(--v-radius-lg) 0 0;
    overflow: hidden;
    aspect-ratio: auto;
    background: var(--tracker-row-status-surface);
    box-shadow: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview::after {
    content: none;
}

.tracker-row-card.is-mobile-card:hover .tracker-row-card__preview {
    box-shadow: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.version-card),
.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.version-wrapper),
.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.shot-version-stack) {
    border-radius: var(--v-radius-md);
    overflow: hidden;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.duration-badge.v-media-badge) {
    left: var(--trc-thumb-overlay-inset);
    right: auto;
    bottom: var(--trc-thumb-overlay-inset);
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.shot-version-stack),
.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.version-wrapper),
.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.version-card) {
    width: 100%;
    height: auto;
    aspect-ratio: 16 / 9;
    border: 0;
    border-radius: var(--v-radius-md);
    box-shadow: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.version-hover) {
    display: none;
}

.tracker-row-card.is-grid-card .tracker-row-card__preview :deep(.version-hover) {
    display: flex;
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.v-media-thumb) {
    height: 100%;
    border-radius: var(--v-radius-md);
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.v-media-thumb-image) {
    border-radius: var(--v-radius-md);
}

.tracker-row-card.is-mobile-card .tracker-row-card__preview :deep(.shot-version-switcher) {
    top: var(--trc-thumb-overlay-inset);
    left: var(--trc-thumb-overlay-inset);
}

.tracker-row-card.is-mobile-card .tracker-row-card__body {
    display: contents;
}

.tracker-row-card.is-mobile-card .trc-head {
    display: contents;
}

.tracker-row-card.is-mobile-card .trc-ident {
    grid-area: title;
    display: flex;
    align-items: center;
    min-height: 0;
    /* Bare text reads wider than pill/box surfaces; nudge in slightly */
    padding: 12px calc(var(--trc-card-inset) + 4px) 0;
}

.tracker-row-card.is-mobile-card .trc-ident :deep(.tracker-row-meta) {
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    flex-wrap: nowrap;
    gap: var(--v-space-3);
    line-height: 1.2;
}

.tracker-row-card.is-mobile-card .trc-ident :deep(.tracker-row-id-input),
.tracker-row-card.is-mobile-card .trc-ident :deep(.tracker-row-id-text) {
    flex: 1 1 auto;
    min-width: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.tracker-row-card.is-mobile-card .trc-ident :deep(.tracker-row-updated) {
    flex: 0 0 auto;
    margin-left: auto;
    color: color-mix(in srgb, var(--v-text-dim) 72%, var(--v-bg-base));
    white-space: nowrap;
    text-align: right;
}

.tracker-row-card.is-mobile-card .trc-controls {
    grid-area: controls;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
    padding: 10px var(--trc-card-inset) 0;
}

.tracker-row-card.is-mobile-card .trc-controls.has-assignee {
    grid-area: controls;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, 1fr);
    gap: 6px;
    padding: 10px var(--trc-card-inset) 0;
}

.tracker-row-card.is-mobile-card .trc-controls.has-assignee .trc-control-cell.is-status {
    grid-column: auto;
}

.tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select-trigger) {
    min-height: 32px;
    padding: 0 10px;
    border-radius: var(--v-button-radius);
    border-color: var(--v-control-border);
    background: var(--v-control-bg);
    box-shadow: var(--v-surface-shadow-inset);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
    font-size: var(--v-text-sm);
}

.tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select-label) {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select-trigger:hover),
.tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select.is-open .tracker-inline-select-trigger) {
    border-color: var(--v-control-border-hover);
    background: var(--v-control-bg-hover);
}

.tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select-chevron) {
    display: block;
    width: 11px;
    height: 11px;
    flex: 0 0 auto;
    color: var(--v-text-dim);
}

.tracker-row-card.is-mobile-card .trc-copy {
    grid-area: copy;
    margin: 10px var(--trc-card-inset) 12px;
}

.tracker-row-card.is-mobile-card .trc-brief {
    grid-template-columns: var(--trc-lead-width) minmax(0, 1fr);
    align-items: stretch;
    margin: 0;
    width: auto;
    padding: 6px 12px 4px 8px;
    gap: 8px;
    height: var(--trc-mobile-row-height);
    min-height: var(--trc-mobile-row-height);
    max-height: var(--trc-mobile-row-height);
    border: 0;
    border-radius: 0;
    overflow: hidden;
}

.tracker-row-card.is-mobile-card .trc-brief.is-empty {
    border-color: transparent;
}

.tracker-row-card.is-mobile-card .trc-brief:hover,
.tracker-row-card.is-mobile-card .trc-brief:focus-visible {
    background: color-mix(in srgb, var(--v-control-bg-hover) 55%, transparent);
    border-color: transparent;
}

.tracker-row-card.is-mobile-card .trc-brief-main {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-content: center;
    gap: 5px;
    height: 100%;
    min-height: 0;
}

.tracker-row-card.is-mobile-card .trc-brief-body {
    flex-basis: 100%;
    -webkit-mask-image: none;
            mask-image: none;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 1;
    white-space: normal;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: var(--v-text-sm);
    line-height: var(--trc-mobile-copy-line-height);
    max-height: var(--trc-mobile-copy-line-height);
}

.tracker-row-card.is-mobile-card .trc-brief .trc-open-hint {
    display: none;
}

.tracker-row-card.is-mobile-card .trc-note {
    grid-template-columns: var(--trc-lead-width) minmax(0, 1fr);
    align-items: stretch;
    margin: 0;
    width: auto;
    padding: 4px 12px 6px 8px;
    height: var(--trc-mobile-row-height);
    min-height: var(--trc-mobile-row-height);
    max-height: var(--trc-mobile-row-height);
    border: 0;
    border-radius: 0;
    box-shadow: none;
    overflow: hidden;
}

.tracker-row-card.is-mobile-card .trc-note:hover,
.tracker-row-card.is-mobile-card .trc-note:focus-visible {
    background: color-mix(in srgb, var(--v-bg-hover) 55%, transparent);
}

.tracker-row-card.is-mobile-card .trc-note:not(.is-empty):hover,
.tracker-row-card.is-mobile-card .trc-note:not(.is-empty):focus-visible {
    background: color-mix(
      in srgb,
      var(--v-accent) 12%,
      color-mix(in srgb, var(--v-bg-hover) 48%, transparent)
    );
}

.tracker-row-card.is-mobile-card .trc-note-main {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-content: center;
    gap: 5px;
    height: 100%;
    min-height: 0;
}

.tracker-row-card.is-mobile-card .trc-note-body {
    flex-basis: 100%;
    -webkit-mask-image: none;
            mask-image: none;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 1;
    white-space: normal;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: var(--v-text-sm);
    line-height: var(--trc-mobile-copy-line-height);
    max-height: var(--trc-mobile-copy-line-height);
}

.tracker-row-card.is-mobile-card .trc-note .trc-open-hint {
    display: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__select {
    position: static;
    grid-area: preview;
    align-self: start;
    justify-self: end;
    z-index: 5;
    margin: var(--trc-card-inset) var(--trc-card-inset) 0 0;
    padding: 0;
    pointer-events: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__select .tracker-row-select-btn {
    width: 44px;
    height: 44px;
    opacity: 1;
    background: transparent;
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
    pointer-events: auto;
    transform: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__select .tracker-row-select-box {
    width: 18px;
    height: 18px;
}

/* The box sits on the thumbnail, so it needs its own contrast. */
.tracker-row-card.is-mobile-card:not(.is-selected) .tracker-row-select-box {
    border-color: color-mix(in srgb, white 72%, transparent);
    background: color-mix(in srgb, var(--v-bg-black) 48%, transparent);
}

.tracker-row-card.is-mobile-card .tracker-row-card__utility {
    position: static;
    grid-area: preview;
    align-self: end;
    justify-self: end;
    z-index: 5;
    margin: 0
      calc(var(--trc-card-inset) + var(--trc-thumb-overlay-inset))
      var(--trc-thumb-overlay-inset);
    padding: 0;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    pointer-events: none;
}

.tracker-row-card.is-mobile-card .tracker-row-card__utility-actions {
    flex-direction: row;
    gap: 1px;
    opacity: 1;
    transform: none;
    pointer-events: auto;
    padding: 2px;
    border-radius: var(--v-button-radius);
    background: color-mix(in srgb, var(--v-bg-black) 86%, var(--v-surface-panel));
    border: 1px solid var(--v-overlay-pill-border);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
}

.tracker-row-card.is-mobile-card .tracker-utility-btn {
    width: 40px;
    min-width: 40px;
    height: 40px;
    min-height: 40px;
    border-radius: var(--v-button-radius);
    border: 0;
    background: transparent;
    color: var(--v-overlay-pill-text);
    opacity: 0.72;
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
    box-shadow: none;
    transition: background var(--v-transition-fast), color var(--v-transition-fast), opacity var(--v-transition-fast);
}

.tracker-row-card.is-mobile-card .tracker-utility-btn:hover,
.tracker-row-card.is-mobile-card .tracker-utility-btn:active {
    background: color-mix(in srgb, white 10%, transparent);
    border-color: transparent;
    color: var(--v-text);
    opacity: 1;
}

.tracker-row-card.is-mobile-card .tracker-utility-btn-danger:hover,
.tracker-row-card.is-mobile-card .tracker-utility-btn-danger:active {
    background: color-mix(in srgb, var(--v-danger) 22%, transparent);
    border-color: transparent;
    color: var(--v-danger-text);
    opacity: 1;
}

.tracker-row-card.is-mobile-card .tracker-inline-select-trigger .status-dot,
.tracker-row-card.is-mobile-card :deep(.tracker-inline-select-trigger .category-color-indicator) {
    width: 7px;
    height: 7px;
}

@media (hover: hover) and (pointer: fine) {
  .tracker-row-card.is-grid-card .tracker-row-card__utility-actions {
    opacity: 0;
    transform: translateY(4px);
  }

  .tracker-row-card.is-grid-card:hover .tracker-row-card__utility-actions,
  .tracker-row-card.is-grid-card:focus-within .tracker-row-card__utility-actions {
    opacity: 1;
    transform: none;
  }
}

@media (max-width: 768px) {
  .tracker-row-card.is-mobile-card .trc-controls :deep(.tracker-inline-select-trigger) {
    min-height: 44px;
  }

  .tracker-row-card.is-mobile-card .tracker-utility-btn {
    width: 44px;
    min-width: 44px;
    height: 44px;
    min-height: 44px;
  }
}

@media (max-width: 430px) {
  .tracker-row-card.is-mobile-card .trc-controls.has-assignee {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .tracker-row-card.is-mobile-card .trc-controls.has-assignee .trc-control-cell.is-status {
    grid-column: 1 / -1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .tracker-row-card__utility-actions {
    transition-duration: 1ms;
  }

  .tracker-row-card:not(.is-mobile-card) .tracker-row-card__preview :deep(.v-media-thumb-image) {
    transform: none;
    transition-duration: 1ms;
  }
}
</style>
