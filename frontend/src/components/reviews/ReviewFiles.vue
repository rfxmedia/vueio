<template>
  <div :class="{ 'single-review': single }">
    <div v-if="list" class="v-column-header v-file-list-header">
      <span>File</span>
      <span>Size</span>
      <span>Round</span>
      <span>Notes</span>
    </div>
    <div :class="list ? 'file-list' : 'file-grid'">
      <VFileBrowserItem
        v-for="item in items"
        :key="item.id"
        :item="item"
        :view-mode="list ? 'list' : 'grid'"
        :thumbnail-url="previewable(item) ? getThumbnailUrl(item) : ''"
        :class="{ 'has-open-menu': menu === item.id }"
        :disabled="!item.exists && !item.comment_count"
        :label="(previewable(item) ? 'Open ' : item.exists ? 'Download ' : 'Offline, ') + item.name"
        :aria-busy="openingId === item.id"
        @activate="activate"
      >
        <template #badge>
          <span v-if="!list" class="duration-badge v-media-badge">V{{ item.number }}</span>
        </template>
        <template #meta>
          <div class="v-text-muted file-meta v-file-meta-parts">
            <span v-if="list">V{{ item.number }}</span>
            <span v-if="!item.exists" class="offline-label">Offline</span>
            <span v-else-if="!previewable(item)">Download only</span>
            <span v-else-if="!list && !single">Round {{ item.round_number }}</span>
            <span v-if="list" class="compact-meta">Round {{ item.round_number }}</span>
            <span v-if="list && item.comment_count" class="compact-meta">{{ noteCount(item) }}</span>
            <span v-if="item.extension" class="file-ext">{{ item.extension.toUpperCase() }}</span>
            <span v-if="!list && item.size != null" :class="{ 'grid-size': !single }">{{ formatSizeBytes(item.size) }}</span>
          </div>
        </template>
        <template #columns>
          <span class="v-file-list-cell">{{ item.size == null ? '—' : formatSizeBytes(item.size) }}</span>
          <span class="v-file-list-cell">Round {{ item.round_number }}</span>
          <div class="v-file-list-cell">
            <ReviewNoteButton v-if="item.comment_count" :item="item" @show="$emit('notes', item)" />
            <span v-else class="v-text-muted">No notes</span>
          </div>
        </template>
        <template #actions>
          <ReviewNoteButton v-if="!list && item.comment_count" :item="item" badge @show="$emit('notes', item)" />
          <div
            v-if="!single && (item.exists || item.comment_count)"
            class="file-menu"
            :class="{ 'v-row-overflow': list, 'v-card-overflow': !list, 'is-open': menu === item.id }"
          >
            <VMenu :open="menu === item.id" teleport :min-width="190" @update:open="menu = ''">
              <template #trigger="{ triggerProps }">
                <VOverflowButton
                  floating
                  :label="'Actions for ' + item.name"
                  :active="menu === item.id"
                  v-bind="triggerProps"
                  @click="menu = menu === item.id ? '' : item.id"
                />
              </template>
              <VMenuActionList :actions="actions(item)" />
            </VMenu>
          </div>
        </template>
      </VFileBrowserItem>
    </div>
    <section v-if="single" class="review-info">
      <h3 class="v-section-label v-section-label--ruled">File details</h3>
      <dl>
        <dt>Version</dt><dd>V{{ first.number }} of {{ first.version_count }}</dd>
        <dt>Round</dt><dd>{{ first.round_number }}</dd>
        <dt>Added</dt><dd>{{ fileTimestampLabel(first) }}</dd>
        <template v-if="first.path">
          <dt>Source</dt><dd>{{ first.path }}</dd>
        </template>
      </dl>
      <div class="review-info-actions">
        <button v-if="comparable(first)" class="v-btn v-btn-secondary v-btn-sm" @click="$emit('compare', first)">
          <svg class="icon" aria-hidden="true"><use href="#icon-compare" /></svg>Compare versions
        </button>
        <button v-if="first.exists" class="v-btn v-btn-secondary v-btn-sm" @click="downloadFile(first)">
          <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>Download
        </button>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import ReviewNoteButton from './ReviewNoteButton.vue'
import VFileBrowserItem from '../files/VFileBrowserItem.vue'
import { VMenu, VMenuActionList, VOverflowButton } from '../primitives'
import { useFileBrowserStore } from '../../ownership/fileBrowser'
import { useViewerStore } from '../../ownership/viewer'
import { previewable } from '../../lib/reviews'
import { fileTimestampLabel, formatSizeBytes } from '../../utils/formatters'

const props = defineProps({
  items: { type: Array, required: true },
  viewMode: String,
  single: Boolean,
  openingId: String,
})
const emit = defineEmits(['open', 'compare', 'notes'])
const { getThumbnailUrl } = useViewerStore().media.core
const { downloadFile } = useFileBrowserStore().downloads
const menu = ref('')
const list = computed(() => !props.single && props.viewMode === 'list')
const first = computed(() => props.items[0])
const comparable = item => item.exists && item.version_count > 1 && (item.is_video || item.is_image)
const noteCount = item => item.open_note_count ? item.open_note_count + ' open' : 'Resolved'
function activate(item) {
  if (previewable(item)) emit('open', item)
  else if (item.exists) downloadFile(item)
  else if (item.comment_count) emit('notes', item)
}

function actions(item) {
  return [
    { label: 'Open viewer', icon: '#icon-play', show: previewable(item), run: () => emit('open', item) },
    { label: 'Compare versions', icon: '#icon-compare', show: comparable(item), run: () => emit('compare', item) },
    { label: 'Download', icon: '#icon-download', show: item.exists, run: () => downloadFile(item) },
    { label: 'View notes', icon: '#icon-comment', show: item.comment_count, run: () => emit('notes', item) },
  ]
}
</script>

<style scoped>
.single-review {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(260px, 1fr);
  gap: var(--v-space-6);
  max-width: 1160px;
  align-items: start;
}
.single-review .file-grid { grid-template-columns: minmax(0, 1fr); }
.single-review :deep(.thumb img) { object-fit: contain; }
.review-info { min-width: 0; }
.review-info dl {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--v-space-3) var(--v-space-5);
  margin: var(--v-space-4) 0;
  font-size: var(--v-text-sm);
}
.review-info dt { color: var(--v-text-muted); }
.review-info dd { margin: 0; overflow-wrap: anywhere; }
.review-info-actions { display: flex; flex-wrap: wrap; gap: var(--v-space-2); }
.file-grid :deep(.file-info) { width: 100%; }
.file-grid :deep(.v-file-activation:disabled), .file-list :deep(.v-file-activation:disabled) { cursor: default; }
.file-grid :deep(.file-card[aria-busy="true"]), .file-list :deep(.file-card[aria-busy="true"]) { opacity: 0.65; }
.offline-label { color: var(--v-warning); }
.v-file-list-header > :first-child { padding-left: 66px; }
.compact-meta { display: none; }
@container (max-width: 760px) {
  .single-review { grid-template-columns: minmax(0, 1fr); }
  .v-file-list-header, .v-file-list-cell { display: none; }
  .file-list :deep(.file-card) { grid-template-columns: minmax(0, 1fr) 44px; }
  .compact-meta { display: inline; }
}
@media (max-width: 768px) {
  .file-grid .v-media-badge { padding: 0 7px; }
  .file-grid .duration-badge { right: 6px; bottom: 6px; }
  .file-grid .grid-size { display: none; }
  .file-grid .file-meta { font-size: var(--v-text-2xs); }
  .file-grid .file-meta:has(.grid-size) .file-ext { display: none; }
  .file-grid .file-menu { opacity: 1; }
  .single-review .file-grid :deep(.file-card .thumb) { aspect-ratio: 16 / 9; }
}
</style>
