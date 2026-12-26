<template>
  <ProjectMasthead class="review-heading" :title="review.title" :thumbnail="cover ? getThumbnailUrl(cover) : ''" :model="cover?.is_model">
    <template #badge>
      <span v-if="review.archived" class="project-storage-badge">Archived</span>
    </template>
    <div class="project-meta-row v-text-muted">
      <svg class="icon" aria-hidden="true"><use href="#icon-lock" /></svg>
      <span>Private</span>
      <template v-if="projectTitle">
        <span class="project-browser-summary__divider"></span>
        <span class="v-truncate" :title="projectTitle">{{ projectTitle }}</span>
      </template>
      <span class="project-browser-summary__divider"></span>
      <span :title="absoluteTime(review.updated_at)">{{ relativeTime(review.updated_at) }}</span>
    </div>
    <template #actions>
      <button
        v-if="sequence.length"
        class="v-btn v-btn-primary v-btn-sm"
        :disabled="!!openingId"
        @click="open(sequence[0])"
      >
        <svg class="icon" aria-hidden="true"><use href="#icon-play" /></svg>
        {{ sequence.length === 1 && !hasMore ? 'Open viewer' : 'Start review' }}
      </button>
      <VMenu v-model:open="menuOpen" teleport :min-width="205">
        <template #trigger="{ triggerProps }">
          <VOverflowButton label="Review actions" :active="menuOpen" v-bind="triggerProps" @click="menuOpen = !menuOpen" />
        </template>
        <a
          v-if="review.count > 1 && !offline"
          class="v-dropdown-item"
          :href="base + '/download' + (round ? '?round_number=' + round : '')"
          download
        >
          <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>
          {{ round ? 'Download round' : 'Download latest versions' }}
        </a>
        <slot name="menu" />
      </VMenu>
    </template>
    <template v-if="offline" #notices>
      <div class="project-header-notices" role="status">
        <div class="project-header-notice is-offline">
          <span class="project-header-notice__icon"><svg class="icon" aria-hidden="true"><use href="#icon-alert" /></svg></span>
          <p class="project-header-notice__copy">
            <strong>{{ fileCount(offline) }} offline</strong>
            <span>You can still read the notes.</span>
          </p>
          <button class="v-btn v-btn-quiet v-btn-sm" :disabled="busy" @click="$emit('refresh')">Check again</button>
        </div>
      </div>
    </template>
  </ProjectMasthead>

  <div class="project-contents review-content">
    <div class="browser-file-toolbar v-toolbar">
      <VTabs
        :tabs="tabs"
        :model-value="tab"
        aria-label="Review contents"
        @update:model-value="selectTab"
      />
      <div class="browser-file-toolbar-right">
        <ReviewChoiceMenu
          v-if="review.latest_round > 1 || round"
          :model-value="round"
          :options="roundOptions"
          icon="#icon-layers"
          label="Review rounds"
          @update:model-value="selectRound"
        />
        <div v-if="tab === 'files' && review.count > 1" class="v-file-browser-controls">
          <VBrowserViewToggle compact :view-mode="viewMode" @set-view="$emit('set-view', $event)" />
        </div>
      </div>
    </div>
    <ReviewNotes
      v-if="tab === 'notes'"
      :base="base"
      :round="round"
      :file="notesFile"
      :revision="revision"
      @clear="notesFile = null"
      @open="openNote"
    />
    <ReviewFiles
      v-else-if="items.length"
      :items="items"
      :single="review.count === 1"
      :view-mode="viewMode"
      :opening-id="openingId"
      @open="open"
      @compare="open($event, { compare: true })"
      @notes="showNotes"
    />
    <div v-else class="v-empty-state" role="status">
      <svg class="icon v-empty-state-icon" aria-hidden="true"><use href="#icon-file" /></svg>
      <p class="v-empty-state-title">No files in this round</p>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import '../../assets/file-browser.css'
import { VMenu, VOverflowButton, VTabs } from '../primitives'
import VBrowserViewToggle from '../files/VBrowserViewToggle.vue'
import ProjectMasthead from '../projects/ProjectMasthead.vue'
import ReviewChoiceMenu from './ReviewChoiceMenu.vue'
import ReviewFiles from './ReviewFiles.vue'
import ReviewNotes from './ReviewNotes.vue'
import api, { getApiErrorMessage } from '../../lib/api'
import { fileCount, reviewVersion, previewable } from '../../lib/reviews'
import { useTrackerStore } from '../../ownership/tracker'
import { useViewerStore } from '../../ownership/viewer'
import { formatActivityRelativeTimestamp as relativeTime, formatActivityAbsoluteTimestamp as absoluteTime } from '../../utils/formatters'
import { notify } from '../../utils/toasts'

const props = defineProps({
  review: { type: Object, required: true },
  items: { type: Array, required: true },
  projectTitle: String,
  round: String,
  viewMode: String,
  busy: Boolean,
  hasMore: Boolean,
})
const emit = defineEmits(['set-view', 'refresh', 'more', 'activity'])
const router = useRouter()
const route = useRoute()
const { openTrackerViewerVersion, startTrackerVersionCompare, canCompareShotVersions } = useTrackerStore()
const { media } = useViewerStore()
const { getThumbnailUrl } = media.core
const menuOpen = ref(false)
const notesFile = ref(null)
const revision = ref(0)
const openingId = ref('')
const base = computed(() => '/api/reviews/' + props.review.id)
const sequence = computed(() => props.items.filter(previewable))
const cover = computed(() => sequence.value.find(item => !item.is_pdf))
const offline = computed(() => props.items.filter(item => !item.exists).length)
const tab = computed(() => route.query.tab === 'notes' ? 'notes' : 'files')
const tabs = computed(() => [
  { value: 'files', label: 'Files', count: props.review.count },
  { value: 'notes', label: 'Notes', icon: '#icon-comment' },
])
const roundOptions = computed(() => [
  { value: '', label: tab.value === 'files' ? 'Latest versions' : 'All rounds' },
  ...props.review.rounds.map(r => ({ value: String(r.round_number), label: 'Round ' + r.round_number + ' · ' + fileCount(r.count) })),
])

function selectRound(value) {
  const path = '/reviews/' + props.review.id + (value ? '/' + value : '')
  router.push({ path, query: route.query })
}

function selectTab(value) {
  if (value === tab.value) return
  router.replace({ path: route.path, query: value === 'notes' ? { tab: 'notes' } : {} })
}

function showNotes(item) {
  notesFile.value = item
  selectTab('notes')
}

function openNote(note) {
  void open({ id: note.version_id, item_id: note.item_id }, { noteId: note.id })
}

let opening
let notesChanged = false
onBeforeUnmount(() => opening?.abort())
watch(tab, () => {
  opening?.abort()
  if (tab.value === 'files') notesFile.value = null
})
watch(media.state.currentMedia, current => {
  if (current) return
  opening?.abort()
  if (notesChanged) {
    revision.value++
    notesChanged = false
  }
})

async function open(item, { compare = false, noteId = null } = {}) {
  opening?.abort()
  const { signal } = opening = new AbortController()
  openingId.value = item.id
  try {
    const versions = []
    let offset = 0
    do {
      const params = { item_id: item.item_id, limit: 100, offset }
      const { data } = await api.get(base.value, { params, signal })
      if (signal.aborted) return
      versions.push(...data.items.map(v => reviewVersion(props.review.id, v)))
      offset = data.next_offset
    } while (offset != null)

    const selected = versions.find(v => v.id === item.id)
    if (!selected?.exists) {
      const row = props.items.find(v => v.id === item.id)
      if (row) row.exists = false
      return notify('This file is offline. You can still read its notes.')
    }
    if (!previewable(selected)) return notify('No preview is available for this version.')
    if (props.hasMore && !props.busy && sequence.value.slice(-2).some(v => v.id === item.id)) emit('more')

    const shot = {
      _review: true,
      shot_id: item.item_id,
      versions: versions.reverse(),
      get sequence() { return sequence.value },
      get hasMore() { return props.hasMore },
      open,
      onActivity() {
        notesChanged = true
        emit('activity')
      },
      updateNotes(id, notes) {
        const row = props.items.find(v => v.id === id)
        if (row) {
          row.comment_count = notes.length
          row.open_note_count = notes.filter(n => !n.resolved).length
        }
      },
    }
    openTrackerViewerVersion(shot, selected)
    await nextTick()
    if (signal.aborted) return
    if (noteId) await media.actions.focusMediaComment(noteId)
    if (compare) {
      if (!canCompareShotVersions(shot, selected)) return notify('No other compatible version is online.')
      await startTrackerVersionCompare(shot)
    }
  } catch (e) {
    if (!signal.aborted) notify(getApiErrorMessage(e))
  } finally {
    if (opening?.signal === signal) openingId.value = ''
  }
}
</script>

<style scoped>
.project-meta-row { white-space: nowrap; font-size: var(--v-text-sm); }
.project-meta-row .icon { width: 13px; height: 13px; flex-shrink: 0; }
.project-meta-row .project-browser-summary__divider { flex-shrink: 0; }
.review-content .v-tabs { padding: 0; border: 0; }
.browser-file-toolbar-right:empty { display: none; }
@container (max-width: 580px) {
  .browser-file-toolbar { flex-wrap: wrap; }
  .browser-file-toolbar-right { flex-wrap: wrap; }
  .review-heading :deep(.project-title-readonly) {
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .project-meta-row { font-size: var(--v-text-xs); }
  .project-meta-row > :last-child, .project-meta-row > :nth-last-child(2) { display: none; }
}
</style>
