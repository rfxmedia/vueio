<template>
  <section aria-label="Review notes" class="review-notes">
    <div class="notes-controls">
      <button v-if="file" class="v-btn v-btn-secondary v-btn-sm" title="Show notes for all files" @click="$emit('clear')">
        <span class="v-truncate">{{ file.name }} · V{{ file.number }}</span>
        <svg class="icon" aria-hidden="true"><use href="#icon-close" /></svg>
      </button>
      <VCheckbox v-model="unresolved" label="Open notes only" />
    </div>
    <ol v-if="notes.length">
      <li v-for="note in notes" :key="note.id">
        <span class="note-avatar" :style="getCommentAvatarStyle(note.user_name)" aria-hidden="true">{{ getCommentInitials(note.user_name) }}</span>
        <div class="note-body">
          <div class="note-heading">
            <strong>{{ note.user_name }}</strong>
            <span v-if="note.parent_comment_id">Reply</span>
            <span :title="absoluteTime(note.created_at)">{{ relativeTime(note.created_at) }}</span>
            <span v-if="note.edited_at">Edited</span>
            <span class="note-state" :class="{ open: !note.resolved }">{{ note.resolved ? 'Resolved' : 'Open' }}</span>
          </div>
          <button class="note-source" :disabled="file && !previewable(file)" @click="$emit('open', note)">
            <svg class="icon" aria-hidden="true"><use href="#icon-video" /></svg>
            <span class="v-truncate">{{ note.name }}</span>
            <span>V{{ note.number }} · Round {{ note.round_number }}</span>
            <span v-if="getPdfAnnotationTarget(note)">Page {{ getPdfAnnotationTarget(note).page }}</span>
            <span v-else-if="note.timestamp">{{ formatDurationHMS(note.timestamp) }}</span>
          </button>
          <p v-if="note.text">{{ note.text }}</p>
          <a v-if="note.annotation_url" :href="note.annotation_url" target="_blank" rel="noopener">View drawing</a>
          <template v-for="attachment in note.attachments_data" :key="attachment.id">
            <CommentVoiceNote v-if="attachment.kind === 'audio'" :attachment="attachment" :url="attachmentUrl(note, attachment)" />
            <a :href="attachmentUrl(note, attachment) + '?download=true'" download>
              <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>{{ attachment.name }}
            </a>
          </template>
        </div>
      </li>
    </ol>
    <div v-if="error" class="v-empty-state v-empty-state-compact" role="alert">
      <p class="v-empty-state-copy">{{ error }}</p>
      <button class="v-btn v-btn-secondary v-btn-sm" @click="load(notes.length)">Retry</button>
    </div>
    <div v-else-if="!notes.length" class="v-empty-state" role="status">
      <svg class="icon v-empty-state-icon" aria-hidden="true"><use href="#icon-comment" /></svg>
      <p class="v-empty-state-title">{{ busy ? 'Loading notes…' : unresolved ? 'No open notes' : 'No notes yet' }}</p>
      <p v-if="!busy && !unresolved" class="v-empty-state-hint">Open a file in the viewer to leave a note.</p>
    </div>
    <div v-else-if="nextOffset != null" class="v-load-more">
      <button class="v-btn v-btn-secondary" :disabled="busy" @click="load(nextOffset)">Load more notes</button>
    </div>
  </section>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import api, { getApiErrorMessage } from '../../lib/api'
import { getPdfAnnotationTarget } from '../../lib/annotations'
import { previewable } from '../../lib/reviews'
import { getCommentAvatarStyle, getCommentInitials } from '../../utils/commentDisplay'
import { formatActivityAbsoluteTimestamp as absoluteTime, formatActivityRelativeTimestamp as relativeTime, formatDurationHMS } from '../../utils/formatters'
import CommentVoiceNote from '../media/CommentVoiceNote.vue'
import { VCheckbox } from '../primitives'

const props = defineProps({ base: String, round: String, file: Object, revision: Number })
defineEmits(['clear', 'open'])
const notes = ref([])
const nextOffset = ref(null)
const busy = ref(false)
const error = ref('')
const unresolved = ref(false)
let request

function attachmentUrl(note, attachment) {
  return `${props.base}/versions/${note.version_id}/notes/${note.id}/attachments/${attachment.id}`
}

async function load(offset = 0) {
  request?.abort()
  const { signal } = request = new AbortController()
  busy.value = true
  error.value = ''
  if (!offset) notes.value = []
  try {
    const file = props.file
    if (file) {
      const { data } = await api.get(file._reviewBase + '/notes', { signal })
      if (signal.aborted) return
      notes.value = data.filter(n => !unresolved.value || !n.resolved)
        .map(n => ({ ...n, item_id: file.item_id, name: file.name, number: file.number, round_number: file.round_number }))
      nextOffset.value = null
    } else {
      const params = { offset, round_number: props.round || undefined, unresolved: unresolved.value }
      const { data } = await api.get(props.base + '/feedback', { params, signal })
      if (signal.aborted) return
      notes.value = notes.value.concat(data.notes)
      nextOffset.value = data.next_offset
    }
  } catch (e) {
    if (!signal.aborted) error.value = getApiErrorMessage(e)
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
watch([unresolved, () => props.file, () => props.revision], () => load(), { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<style scoped>
.review-notes { max-width: 950px; margin: 0 auto; }
.notes-controls, .note-heading, .note-source, a {
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
  flex-wrap: wrap;
}
.notes-controls { justify-content: space-between; margin-bottom: var(--v-space-3); }
.notes-controls button { max-width: 100%; }
ol { padding: 0; margin: 0; }
li {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr);
  gap: var(--v-space-3);
  padding: var(--v-space-4) 0;
  border-bottom: 1px solid var(--v-divider);
}
.note-avatar {
  display: grid;
  place-items: center;
  height: 28px;
  border-radius: var(--v-radius-full);
  font: 700 var(--v-text-2xs)/1 var(--v-font);
}
.note-body { display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; overflow-wrap: anywhere; }
.note-heading { font-size: var(--v-text-xs); color: var(--v-text-muted); }
.note-heading strong { color: var(--v-text); font-size: var(--v-text-sm); }
.note-state { margin-left: auto; }
.note-state.open { color: var(--v-status-review-text); }
.note-source, a {
  color: var(--v-accent);
  font: 600 var(--v-text-sm)/1.5 var(--v-font);
  background: none;
  border: 0;
  padding: 0;
  text-align: left;
  cursor: pointer;
  width: fit-content;
  max-width: 100%;
}
.note-source:disabled { color: var(--v-text-muted); cursor: default; }
.note-source:hover:enabled, a:hover { text-decoration: underline; }
.note-source .icon, a .icon { width: 14px; height: 14px; }
p { white-space: pre-wrap; margin: 0; line-height: 1.5; }
</style>
