<template>
  <div class="projects-list review-list">
    <header class="v-page-header v-page-header-compact">
      <div class="review-heading">
        <RouterLink v-if="reviewId" to="/reviews" class="review-back">
          <svg class="icon"><use href="#icon-back" /></svg> Reviews
        </RouterLink>
        <h1 class="v-page-title">{{ reviewId ? review?.title || 'Review' : 'Reviews' }}</h1>
        <p class="review-subtitle">
          <svg class="icon"><use href="#icon-lock" /></svg>
          Private
          <span v-if="review"> · {{ review.count }} {{ review.count === 1 ? 'file' : 'files' }}</span>
        </p>
      </div>
      <div v-if="!reviewId" class="v-page-actions">
        <button
          v-for="tab in ['Active', 'Archived']" :key="tab" class="v-btn"
          :class="archived === (tab === 'Archived') ? 'v-btn-primary' : 'v-btn-secondary'"
          :aria-pressed="archived === (tab === 'Archived')" @click="archived = tab === 'Archived'">{{ tab }}</button>
      </div>
      <div v-else-if="review" class="v-page-actions review-actions">
        <select
          v-if="projects.length || review.project_id" aria-label="Associated project" :value="review.project_id || ''"
          :disabled="saving" @change="associate($event.target)">
          <option value="">No project</option>
          <option v-if="review.project_id && !projectTitle(review.project_id)" :value="review.project_id">Unavailable project</option>
          <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.title }}</option>
        </select>
        <select :value="round" aria-label="Review round" @change="chooseRound($event.target.value)">
          <option value="">All latest</option>
          <option v-for="n in review.latest_round" :key="n" :value="String(n)">Round {{ n }}</option>
        </select>
        <button class="v-btn v-btn-secondary" :disabled="saving" @click="archive">{{ review.archived ? 'Restore' : 'Archive' }}</button>
        <button class="v-btn v-btn-secondary" @click="copyLink">Copy link</button>
        <a v-if="!rows.some(item => !item.exists)" class="v-btn v-btn-primary" :href="base + '/download' + (round ? '?round_number=' + round : '')" download>Download all</a>
        <span v-else class="review-subtitle">Some files are offline. Download available files individually.</span>
      </div>
    </header>

    <p v-if="error" class="review-message" role="alert">{{ error }} <button class="v-btn v-btn-secondary" @click="load()">Retry</button></p>
    <div v-else-if="!rows.length" class="v-empty-state" role="status">
      <p class="v-empty-state-title">{{ busy ? 'Loading reviews…' : archived ? 'No archived reviews' : 'No active reviews' }}</p>
      <p v-if="!busy && !archived" class="v-empty-state-hint">Ask your agent to send files for review. You can review them here without a project.</p>
    </div>

    <div v-if="!reviewId" class="review-index">
      <RouterLink v-for="entry in rows" :key="entry.id" class="review-row" :to="'/reviews/' + entry.id">
        <svg class="icon"><use href="#icon-video" /></svg>
        <span class="review-title">{{ entry.title }}</span>
        <span>{{ projectTitle(entry.project_id) || (entry.project_id ? 'Unavailable project' : 'No project') }}</span>
        <span>{{ entry.latest_round }} {{ entry.latest_round === 1 ? 'round' : 'rounds' }}</span>
        <time :datetime="new Date(entry.updated_at * 1000).toISOString()">{{ new Date(entry.updated_at * 1000).toLocaleDateString() }}</time>
      </RouterLink>
    </div>
    <div v-else class="review-grid">
      <article v-for="item in rows" :key="item.id" class="review-card">
        <button type="button" class="review-file" :aria-label="'Review ' + item.name" :disabled="!previewable(item)" @click="open(item)">
          <div class="review-poster">
            <VMediaThumbnail v-if="previewable(item)" :src="thumbnail(item)" :model="item.is_model" />
            <svg v-else class="icon"><use href="#icon-file" /></svg>
            <span class="review-version">V{{ item.number }}</span>
          </div>
          <span class="review-title">{{ item.name }}</span>
        </button>
        <div class="review-foot">
          <span>{{ !item.exists ? 'Offline' : !previewable(item) ? 'Download only' : 'Round ' + item.round_number }}</span>
          <button
            v-if="item.comment_count" type="button" class="v-btn v-btn-quiet" :aria-expanded="!!item.notes"
            :disabled="item.loadingNotes" @click="toggleNotes(item)">
            {{ item.comment_count }} {{ item.comment_count === 1 ? 'note' : 'notes' }}
          </button>
          <a v-if="item.exists" class="v-btn v-btn-quiet v-btn-icon" :href="item._reviewBase + '/download'" :aria-label="'Download ' + item.name" download>
            <svg class="icon"><use href="#icon-download" /></svg>
          </a>
        </div>
        <ol v-if="item.notes" class="review-notes">
          <li v-for="note in item.notes" :key="note.id">
            <small>{{ formatDurationHMS(note.timestamp) }}{{ note.resolved ? ' · Resolved' : '' }}</small>
            <p v-if="note.text">{{ note.text }}</p>
            <a v-if="note.annotation_url" :href="note.annotation_url" target="_blank" rel="noopener">View drawing</a>
            <template v-for="attachment in note.attachments_data" :key="attachment.id">
              <p v-if="attachment.transcription">{{ attachment.transcription }}</p>
              <a :href="item._reviewBase + '/notes/' + note.id + '/attachments/' + attachment.id" download>{{ attachment.name }}</a>
            </template>
          </li>
        </ol>
      </article>
    </div>
    <button v-if="nextOffset != null" class="v-btn v-btn-secondary review-more" :disabled="busy" @click="load(nextOffset)">Load more</button>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { getApiErrorMessage } from '../lib/api'
import { formatDurationHMS } from '../utils/formatters'
import { notify } from '../utils/toasts'
import VMediaThumbnail from '../components/media/VMediaThumbnail.vue'

const props = defineProps({
  projects: { type: Array, required: true },
  thumbnail: { type: Function, required: true },
  openVersion: { type: Function, required: true },
  viewerOpen: Boolean,
})
const route = useRoute()
const router = useRouter()
const archived = ref(false)
const busy = ref(false)
const saving = ref(false)
const error = ref('')
const rows = ref([])
const review = ref(null)
const nextOffset = ref(null)
const reviewId = computed(() => route.params.reviewId || '')
const round = computed(() => route.params.round || '')
const base = computed(() => '/api/reviews' + (reviewId.value ? '/' + reviewId.value : ''))
const projectTitle = id => props.projects.find(p => p.id === id)?.title
const previewable = item => item.exists && (item.is_video || item.is_image || item.is_pdf || item.is_model)
const sequence = computed(() => rows.value.filter(previewable))
let request, opening

function version(item) {
  return {
    ...item, label: String(item.number), shot_id: item.item_id,
    _reviewBase: base.value + '/versions/' + item.id,
    _projectId: item.source_project_id, _projectFile: !!item.source_project_id, _commentProjectId: null,
  }
}

async function load(offset = 0) {
  request?.abort()
  const { signal } = request = new AbortController()
  error.value = ''
  busy.value = true
  try {
    const params = reviewId.value ? { round_number: round.value || undefined, offset } : { archived: archived.value, offset }
    const { data } = await api.get(base.value, { params, signal })
    if (signal.aborted) return
    if (reviewId.value) review.value = data
    const page = reviewId.value ? data.items.map(version) : data.reviews
    rows.value = offset ? rows.value.slice(0, offset).concat(page) : page
    nextOffset.value = data.next_offset
  } catch (e) {
    if (!signal.aborted) error.value = getApiErrorMessage(e)
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function reset() {
  opening?.abort()
  review.value = null
  rows.value = []
  nextOffset.value = null
  if (route.name === 'reviews') void load()
}
watch([reviewId, round, archived], reset, { immediate: true })
onBeforeUnmount(() => { request?.abort(); opening?.abort() })
watch(() => props.viewerOpen, visible => {
  if (!visible) opening?.abort()
})

async function toggleNotes(item) {
  if (item.notes) {
    item.notes = null
    return
  }
  item.loadingNotes = true
  try {
    const { data } = await api.get(item._reviewBase + '/notes')
    item.notes = data
    item.comment_count = data.length
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { item.loadingNotes = false }
}

async function open(item) {
  opening?.abort()
  const { signal } = opening = new AbortController()
  try {
    // Only fetch the history for the file the reviewer opens.
    const versions = []
    let offset = 0
    do {
      const { data } = await api.get(base.value, { params: { item_id: item.item_id, limit: 100, offset }, signal })
      if (signal.aborted) return
      versions.push(...data.items.map(version))
      offset = data.next_offset
    } while (offset != null)
    const selected = versions.find(v => v.id === item.id)
    if (!selected?.exists) {
      item.exists = false
      return notify('This version is offline.')
    }
    if (nextOffset.value != null && !busy.value && sequence.value.slice(-2).includes(item)) {
      void load(nextOffset.value)
    }
    props.openVersion({
      _review: true, shot_id: item.item_id, versions: versions.reverse(),
      get sequence() { return sequence.value },
      get hasMore() { return nextOffset.value != null },
      open,
      onActivity() { if (review.value) review.value.archived = false },
      updateNotes(id, notes) {
        if (item.id !== id) return
        item.comment_count = notes.length
        if (item.notes) item.notes = notes
      },
    }, selected)
  } catch (e) {
    if (!signal.aborted) notify(getApiErrorMessage(e))
  }
}

function chooseRound(number) {
  router.push('/reviews/' + reviewId.value + (number ? '/' + number : ''))
}

async function associate(select) {
  const current = review.value
  saving.value = true
  try {
    const { data } = await api.put(base.value + '/project', { project_id: select.value || null })
    current.project_id = data.project_id
  } catch (e) {
    select.value = current.project_id || ''
    notify(getApiErrorMessage(e))
  } finally { saving.value = false }
}

async function archive() {
  const current = review.value
  saving.value = true
  try {
    const { data } = await api.post(base.value + '/archive', null, { params: { archived: !current.archived } })
    current.archived = data.archived
    notify(current.archived ? 'Review archived.' : 'Review restored.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function copyLink() {
  try {
    await navigator.clipboard.writeText(location.href)
    notify('Private link copied.')
  } catch { notify('Copy the address from your browser.') }
}
</script>

<style scoped>
.review-list { padding-bottom: 48px; }
.review-grid, .review-index, .review-message { margin-inline: 20px; }
.review-heading { min-width: 0; }
.review-heading h1, .review-title { overflow-wrap: anywhere; color: var(--v-text); }
.review-back, .review-subtitle, .review-foot, .review-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.review-back { text-decoration: none; color: var(--v-accent); margin-bottom: 12px; }
.review-actions select { background: var(--v-surface-panel); color: var(--v-text); border: 1px solid var(--v-divider); border-radius: var(--v-radius-md); padding: 8px; max-width: min(100%, 200px); }
.review-subtitle, .review-row, .review-foot { color: var(--v-text-dim); font-size: 13px; }
.review-subtitle { margin: 6px 0 0; gap: 4px; }
.review-subtitle .icon { width: 14px; height: 14px; }
.review-row { display: grid; gap: 16px; align-items: center; grid-template-columns: auto minmax(0, 2fr) minmax(0, 1fr) auto auto; text-decoration: none; padding: 18px 12px; border-bottom: 1px solid var(--v-divider); }
.review-title { font-size: 15px; font-weight: 600; }
.review-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 254px), 1fr)); align-items: start; gap: 18px; }
.review-notes { padding: 0 14px 10px; list-style: none; margin: 0; overflow-wrap: anywhere; }
.review-notes li { border-top: 1px solid var(--v-divider); padding: 10px 0; }
.review-notes small { color: var(--v-text-dim); }
.review-notes p { margin: 4px 0; white-space: pre-wrap; }
.review-notes a { color: var(--v-accent); display: block; }
.review-card { border-radius: var(--v-radius-md); border: 1px solid var(--v-divider); background: var(--v-surface-panel); }
.review-file { display: grid; width: 100%; padding: 0; gap: 12px; border: none; background: transparent; text-align: left; }
.review-file:enabled { cursor: pointer; }
.review-file:enabled:hover .review-title, .review-row:hover .review-title { color: var(--v-accent); }
.review-file .review-title { padding: 0 14px; }
.review-poster { aspect-ratio: 16/9; position: relative; background: var(--v-bg-base); display: grid; place-items: center; overflow: hidden; border-radius: var(--v-radius-md) var(--v-radius-md) 0 0; }
.review-version { position: absolute; bottom: 10px; left: 10px; padding: 3px 7px; background: var(--v-bg-base); color: var(--v-text); font-size: 12px; border-radius: var(--v-radius-md); }
.review-foot { padding: 4px 10px 8px 14px; min-height: 44px; }
.review-foot a { margin-left: auto; }
.review-more { display: flex; margin: 20px auto; }
@media (max-width: 767px) {
  .review-list .v-page-header { align-items: flex-start; flex-direction: column; gap: 12px; }
  .review-row { grid-template-columns: auto 1fr auto; gap: 8px; }
  .review-grid, .review-index, .review-message { margin-inline: 12px; }
  .review-row .review-title { grid-column: span 2; }
  .review-actions { justify-content: flex-start; }
}
</style>
