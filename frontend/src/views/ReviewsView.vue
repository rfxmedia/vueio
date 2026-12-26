<template>
  <div ref="root" :class="reviewId ? 'review-detail' : 'projects-list review-browser'">
    <template v-if="!reviewId">
      <ProjectBrowserHeader title="Reviews" :view-mode="viewMode" @set-view="setViewMode">
        <template #summary>
          <template v-if="count != null">
            <span>{{ count }} {{ count === 1 ? 'review' : 'reviews' }}</span>
            <span class="project-browser-summary__divider" aria-hidden="true"></span>
          </template>
          <span class="project-browser-summary__active">
            <svg class="icon" aria-hidden="true"><use href="#icon-lock" /></svg>
            Private to you
          </span>
        </template>
        <ReviewChoiceMenu v-model="sort" icon="#icon-sort" label="Sort reviews" :options="sortOptions" />
      </ProjectBrowserHeader>
      <div class="review-filters">
        <VTabs v-model="state" :tabs="states" aria-label="Review state" />
        <div class="review-search">
          <label class="v-search-shell">
            <svg class="icon" aria-hidden="true"><use href="#icon-search" /></svg>
            <input
              v-model="search"
              type="search"
              class="v-search-input"
              maxlength="160"
              autocomplete="off"
              aria-label="Search reviews by title or project"
              placeholder="Search…"
            >
          </label>
          <ReviewChoiceMenu
            v-if="projects.length || projectId"
            v-model="projectId"
            icon="#icon-project"
            label="Filter by project"
            :options="projectOptions"
            :filtered="!!projectId"
          />
        </div>
      </div>

      <div v-if="rows.length" :class="list ? 'v-projects-list-view' : 'project-groups'">
        <div v-if="list" class="v-column-header v-project-list-header">
          <span class="v-list-col-project">Review</span>
          <span class="v-list-col-shots">Files</span>
          <span class="v-list-col-status">Notes</span>
          <span class="v-list-col-due">Round</span>
          <span class="v-list-col-updated">Updated</span>
        </div>
        <div :class="list ? 'v-projects-list-body' : 'v-projects-grid'">
          <ProjectBrowserItem
            v-for="entry in rows"
            :key="entry.id"
            :item="entry"
            :label="'Open review ' + entry.title"
            :thumbnail="reviewCover(entry, getThumbnailUrl)"
            :model="entry.preview?.is_model"
            :list="list"
            :menu-open="menu === entry.id"
            @open="openReview(entry)"
            @toggle-menu="menu = menu === entry.id ? '' : entry.id"
            @close-menu="menu = ''"
          >
            <template #meta>
              <span class="v-project-meta-item">
                <svg class="icon" aria-hidden="true"><use href="#icon-files" /></svg>
                {{ fileCount(entry.item_count) }}
              </span>
              <span class="v-project-meta-sep" aria-hidden="true">·</span>
              <span>Round {{ entry.latest_round }}</span>
              <span class="v-project-meta-item is-updated" :title="absoluteTime(entry.updated_at)">
                <svg class="icon" aria-hidden="true"><use href="#icon-clock" /></svg>
                {{ relativeTime(entry.updated_at) }}
              </span>
            </template>
            <template #footer>
              <ReviewNoteButton :item="entry" @show="openReview(entry, true)" />
              <span v-if="entry.project_id" class="review-project v-truncate" :title="projectTitle(entry.project_id)">
                {{ projectTitle(entry.project_id) }}
              </span>
            </template>
            <template #subtitle>
              <div class="v-project-list-subtitle" :class="{ 'has-desktop-subtitle': entry.project_id }">
                <span v-if="entry.project_id" class="v-truncate review-subtitle-project">{{ projectTitle(entry.project_id) }}</span>
                <span class="v-project-list-meta-mobile">{{ fileCount(entry.item_count) }} · Round {{ entry.latest_round }}</span>
                <ReviewNoteButton class="mobile-notes" :item="entry" @show="openReview(entry, true)" />
              </div>
            </template>
            <template #columns>
              <span class="v-project-list-shots">{{ entry.item_count }}</span>
              <div class="v-project-list-status">
                <ReviewNoteButton :item="entry" @show="openReview(entry, true)" />
              </div>
              <span class="v-project-list-due">Round {{ entry.latest_round }}</span>
              <span class="v-project-list-updated" :title="absoluteTime(entry.updated_at)">{{ relativeTime(entry.updated_at) }}</span>
            </template>
            <template #menu>
              <VMenuActionList :actions="reviewActions(entry)" />
            </template>
          </ProjectBrowserItem>
        </div>
      </div>
      <div v-else-if="!busy && !error" class="v-empty-state" role="status">
        <svg class="icon v-empty-state-icon" aria-hidden="true"><use :href="filtered ? '#icon-search' : '#icon-video'" /></svg>
        <p class="v-empty-state-title">{{ filtered ? 'No matching reviews' : archived ? 'No archived reviews' : 'No active reviews' }}</p>
        <button v-if="filtered" class="v-btn v-btn-secondary v-btn-sm" @click="clearFilters">Clear filters</button>
        <p v-else class="v-empty-state-hint">
          {{ archived ? 'Reviews move here after 30 days without activity. Their links still work.' : 'Files your agent sends for private review will appear here.' }}
        </p>
      </div>
    </template>

    <ReviewDetail
      v-else-if="review"
      :key="review.id"
      :review="review"
      :round="round"
      :items="rows"
      :has-more="nextOffset != null"
      :busy="busy"
      :view-mode="viewMode"
      :project-title="projectTitle(review.project_id)"
      @set-view="setViewMode"
      @refresh="load()"
      @more="load(nextOffset)"
      @activity="onActivity"
    >
      <template #menu>
        <VMenuActionList :actions="reviewActions(review)" />
      </template>
    </ReviewDetail>

    <div v-if="error" class="v-empty-state" role="alert">
      <svg class="icon v-empty-state-icon" aria-hidden="true"><use href="#icon-alert" /></svg>
      <p class="v-empty-state-title">{{ reviewId ? 'Could not load review' : 'Could not load reviews' }}</p>
      <p class="v-empty-state-hint">{{ error }}</p>
      <div class="review-retry">
        <button class="v-btn v-btn-secondary v-btn-sm" @click="load(retryOffset)">Retry</button>
        <RouterLink v-if="round && !review" :to="'/reviews/' + reviewId" class="v-btn v-btn-secondary v-btn-sm">Latest versions</RouterLink>
      </div>
    </div>
    <div v-else-if="busy && !rows.length" role="status" class="v-empty-state">
      <p class="v-empty-state-copy">{{ reviewId ? 'Loading review…' : 'Loading reviews…' }}</p>
    </div>
    <div v-else-if="nextOffset != null && showFiles" class="v-load-more">
      <button class="v-btn v-btn-secondary" :disabled="busy" @click="load(nextOffset)">
        {{ busy ? 'Loading…' : 'Load more' }} ({{ count - rows.length }} remaining)
      </button>
    </div>

    <VModal :model-value="!!editing" title="Edit review" size="sm" :closeable="!saving" @update:model-value="editing = null">
      <form v-if="editing" id="edit-review" class="v-form-grid" @submit.prevent="saveReview">
        <VField label="Review name" :error="editError">
          <input v-model="editing.title" class="v-input" maxlength="160" required autofocus :disabled="saving">
        </VField>
        <VField v-if="projects.length || editing.project_id" label="Project" hint="Only you can see this review.">
          <select v-model="editing.project_id" class="v-input" :disabled="saving">
            <option :value="null">No project</option>
            <option v-if="editing.project_id && !titles.has(editing.project_id)" :value="editing.project_id">Unavailable project</option>
            <option v-for="project in projects" :key="project.id" :value="project.id">{{ project.title }}</option>
          </select>
        </VField>
      </form>
      <template #footer>
        <button type="button" class="v-btn v-btn-secondary" :disabled="saving" @click="editing = null">Cancel</button>
        <button type="submit" class="v-btn v-btn-primary" form="edit-review" :disabled="saving || !editing?.title.trim()">Save</button>
      </template>
    </VModal>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { getApiErrorMessage } from '../lib/api'
import { fileCount, reviewCover, reviewVersion } from '../lib/reviews'
import { useProjectWorkspaceStore } from '../ownership/projectWorkspace'
import { useViewerStore } from '../ownership/viewer'
import { formatActivityRelativeTimestamp as relativeTime, formatActivityAbsoluteTimestamp as absoluteTime } from '../utils/formatters'
import { readStoredString } from '../utils/storage'
import { notify } from '../utils/toasts'
import { VField, VMenuActionList, VModal, VTabs } from '../components/primitives'
import ProjectBrowserHeader from '../components/projects/ProjectBrowserHeader.vue'
import ProjectBrowserItem from '../components/projects/ProjectBrowserItem.vue'
import ReviewNoteButton from '../components/reviews/ReviewNoteButton.vue'
import ReviewChoiceMenu from '../components/reviews/ReviewChoiceMenu.vue'
import ReviewDetail from '../components/reviews/ReviewDetail.vue'

const route = useRoute()
const router = useRouter()
const { projects } = useProjectWorkspaceStore()
const { getThumbnailUrl } = useViewerStore().media.core
const reviewId = computed(() => route.params.reviewId || '')
const round = computed(() => route.params.round || '')
const showFiles = computed(() => !reviewId.value || route.query.tab !== 'notes')
const root = ref(null)
const states = [{ value: 'active', label: 'Active' }, { value: 'archived', label: 'Archived' }]
const state = ref('active')
const archived = computed(() => state.value === 'archived')
const sortOptions = [
  { value: 'updated', label: 'Last updated' },
  { value: 'title', label: 'Name' },
  { value: 'oldest', label: 'Oldest first' },
]
const sort = ref('updated')
const search = ref('')
const projectId = ref('')
const titles = computed(() => new Map(projects.value.map(p => [p.id, p.title])))
const projectTitle = id => id ? titles.value.get(id) || 'Unavailable project' : ''
const projectOptions = computed(() => [
  { value: '', label: 'All projects' },
  ...projects.value.map(p => ({ value: p.id, label: p.title })),
])
const filtered = computed(() => !!(search.value.trim() || projectId.value))
const menu = ref('')
const rows = ref([])
const review = ref(null)
const count = ref(null)
const nextOffset = ref(null)
const retryOffset = ref(0)
const busy = ref(false)
const error = ref('')
const editing = ref(null)
const editError = ref('')
const saving = ref(false)

const modeKey = 'vueio.reviews.viewMode'
const viewMode = ref(readStoredString(modeKey) === 'list' ? 'list' : 'grid')
const list = computed(() => viewMode.value === 'list')
function setViewMode(mode) {
  viewMode.value = mode
  try { localStorage.setItem(modeKey, mode) } catch {}
}

function clearFilters() {
  search.value = ''
  projectId.value = ''
}

watch([reviewId, round, showFiles], () => {
  if (root.value) root.value.parentElement.scrollTop = 0
})

let request
let timer
watch([() => search.value.trim(), reviewId, round, archived, projectId, sort], ([query], [previous]) => {
  clearTimeout(timer)
  request?.abort()
  menu.value = ''
  editing.value = null
  review.value = null
  rows.value = []
  error.value = ''
  count.value = null
  nextOffset.value = null
  if (route.name !== 'reviews') return
  if (query && query !== previous) {
    busy.value = true
    timer = setTimeout(load, 220)
  } else void load()
}, { immediate: true })

onBeforeUnmount(() => {
  clearTimeout(timer)
  request?.abort()
})

async function load(offset = 0) {
  request?.abort()
  const { signal } = request = new AbortController()
  busy.value = true
  error.value = ''
  const id = reviewId.value
  try {
    const params = id
      ? { round_number: round.value || undefined, offset }
      : { archived: archived.value, project_id: projectId.value || undefined, q: search.value.trim() || undefined, sort: sort.value, offset }
    const { data } = await api.get(id ? '/api/reviews/' + id : '/api/reviews', { params, signal })
    if (signal.aborted) return
    const page = id ? data.items.map(item => reviewVersion(id, item)) : data.reviews
    if (id && !offset) review.value = data
    rows.value = offset ? rows.value.concat(page) : page
    count.value = data.count
    nextOffset.value = data.next_offset
  } catch (e) {
    if (!signal.aborted) {
      retryOffset.value = offset
      error.value = getApiErrorMessage(e)
    }
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function openReview(entry, notes = false) {
  router.push({ path: '/reviews/' + entry.id, query: notes ? { tab: 'notes' } : {} })
}

function reviewActions(entry) {
  const detail = !!reviewId.value
  return [
    { label: 'Open review', icon: '#icon-video', show: !detail, run: () => openReview(entry) },
    { label: 'View notes', icon: '#icon-comment', show: !detail && entry.note_count, run: () => openReview(entry, true) },
    { label: 'Copy private link', icon: '#icon-copy', run: () => copyLink(entry) },
    { label: 'Edit review', icon: '#icon-edit', disabled: saving.value, run: () => {
      editing.value = { entry, title: entry.title, project_id: entry.project_id }
      editError.value = ''
    } },
    { label: 'Refresh availability', icon: '#icon-refresh', show: detail, disabled: busy.value, run: () => load() },
    { divider: true },
    { label: entry.archived ? 'Restore review' : 'Archive review', icon: entry.archived ? '#icon-undo' : '#icon-folder',
      disabled: saving.value, run: () => archive(entry) },
  ]
}

function changed() {
  window.dispatchEvent(new CustomEvent('vueio:reviews-changed'))
}

function onActivity() {
  if (!review.value) return
  review.value.archived = false
  review.value.updated_at = Date.now() / 1000
  changed()
}

async function saveReview() {
  const { entry, title, project_id } = editing.value
  if (saving.value || !title.trim()) return
  const changes = {}
  if (title.trim() !== entry.title) changes.title = title.trim()
  if (project_id !== entry.project_id) changes.project_id = project_id
  if (!Object.keys(changes).length) {
    editing.value = null
    return
  }
  saving.value = true
  try {
    const { data } = await api.put('/api/reviews/' + entry.id, changes)
    Object.assign(entry, { title: data.title, project_id: data.project_id })
    editing.value = null
    if (!reviewId.value && (filtered.value || sort.value === 'title')) void load()
    changed()
    notify('Review updated.')
  } catch (e) { editError.value = getApiErrorMessage(e) }
  finally { saving.value = false }
}

async function archive(entry) {
  saving.value = true
  try {
    const { data } = await api.post('/api/reviews/' + entry.id + '/archive', null, { params: { archived: !entry.archived } })
    entry.archived = data.archived
    if (!entry.archived) entry.updated_at = Date.now() / 1000
    if (!reviewId.value && (busy.value || !rows.value.includes(entry))) void load()
    else if (!reviewId.value) {
      rows.value = rows.value.filter(row => row.id !== entry.id)
      count.value--
      if (nextOffset.value != null) nextOffset.value = rows.value.length
      if (nextOffset.value === 0) void load()
    }
    changed()
    notify(data.archived ? 'Review archived.' : 'Review restored.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function copyLink(entry) {
  try {
    const url = reviewId.value ? location.href : entry.url || location.origin + '/reviews/' + entry.id
    await navigator.clipboard.writeText(url)
    notify('Private link copied.')
  } catch { notify('Copy the address from your browser.') }
}
</script>

<style scoped>
.review-detail { container-type: inline-size; }
.review-filters, .review-search, .review-retry {
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
}
.review-filters {
  justify-content: space-between;
  flex-wrap: wrap;
  margin: 18px 24px 0;
}
.review-filters .v-tabs { border: 0; padding: 0; }
.review-search { min-width: 0; }
.review-search .v-search-shell { flex: 1; min-width: 0; }
.review-search .v-search-shell:focus-within { border-color: var(--v-border-focus); }
.review-search .v-search-input { width: 175px; }
.review-browser .icon { width: 14px; height: 14px; }
.review-browser .v-empty-state-icon { width: 36px; height: 36px; }
.review-browser .v-empty-state { margin: 20px 24px; }
.v-project-meta-item.is-updated { margin-left: auto; }
.review-project {
  margin-left: auto;
  padding-left: 8px;
  font-size: var(--v-text-sm);
  color: var(--v-text-muted);
}
@media (min-width: 769px) {
  .review-browser .mobile-notes { display: none; }
}
@container (max-width: 700px) {
  .review-search { width: 100%; }
  .review-search .v-search-input { width: 100%; }
  .review-search :deep(.v-menu) { max-width: 50%; }
}
@media (max-width: 768px) {
  .review-filters { margin: 12px 14px 0; gap: 12px; }
  .review-browser .v-empty-state { margin: 16px 14px; }
  .review-browser :deep(.v-project-body) { padding-right: 10px; }
  .review-browser :deep(.v-project-footer) { flex-wrap: wrap; gap: 3px; }
  .review-project { font-size: var(--v-text-xs); padding: 0; margin: 0; }
  .review-browser .mobile-notes { min-height: 20px; }
  .review-browser .v-project-meta-item.is-updated { display: none; }
  .review-subtitle-project { width: 100%; color: var(--v-text-muted); }
  .review-browser :deep(.v-project-card .v-project-menu) { opacity: 1; }
  .review-browser :deep(.v-project-list-item .project-card-actions) { opacity: 1; }
  .review-browser :deep(.v-project-card .v-project-meta-sep) { display: inline; }
}
</style>
