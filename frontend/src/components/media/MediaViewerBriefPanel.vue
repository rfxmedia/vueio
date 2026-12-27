<template>
  <section
    id="viewer-brief"
    class="viewer-brief"
    role="tabpanel"
    aria-label="Brief"
    tabindex="0"
    @keydown.up.stop
    @keydown.down.stop
  >
    <h3 class="brief-heading">
      {{ shareMode ? 'Shot brief' : 'Original brief' }}
      <span class="brief-version v-truncate" :title="label">{{ label }}</span>
    </h3>

    <p v-if="loading" role="status" class="brief-status">Loading brief…</p>
    <div v-else-if="failed" class="v-empty-state v-empty-state-compact">
      <p role="alert" class="v-empty-state-title">Could not load the brief</p>
      <button type="button" class="v-btn v-btn-secondary v-btn-sm" @click="load">Try again</button>
    </div>
    <div v-else-if="!entries.length" class="v-empty-state v-empty-state-compact">
      <svg class="icon v-empty-state-icon" aria-hidden="true"><use href="#icon-file"/></svg>
      <p class="v-empty-state-title">No brief yet</p>
      <p v-if="!shareMode" class="v-empty-state-copy">Add a comment on {{ label }} to start the brief.</p>
    </div>
    <article v-for="entry in entries" :key="entry.id" class="brief-entry">
      <header class="brief-byline">
        <span class="comment-avatar" :style="getCommentAvatarStyle(entry.user_name)" aria-hidden="true">{{ getCommentInitials(entry.user_name) }}</span>
        <span class="author" :title="entry.user_name">{{ entry.user_name }}</span>
        <time
          v-if="entry.created_at"
          :datetime="formatIsoTimestamp(entry.created_at)"
          :title="formatActivityAbsoluteTimestamp(entry.created_at)"
        >{{ formatActivityRelativeTimestamp(entry.created_at) }}</time>
        <span v-if="entry.edited_at" :title="formatActivityAbsoluteTimestamp(entry.edited_at)">edited</span>
      </header>
      <CommentContent
        :comment="entry"
        :get-comment-attachment-url="comments.getCommentAttachmentUrl"
        :on-open-attachment-lightbox="comments.openAttachmentLightbox"
      />
    </article>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { useShareAccessContext } from '../../ownership/shareAccessContext'
import { useViewerStore } from '../../ownership/viewer'
import { commentWithSegments, getCommentAvatarStyle, getCommentInitials } from '../../utils/commentDisplay'
import { formatActivityAbsoluteTimestamp, formatActivityRelativeTimestamp, formatIsoTimestamp } from '../../utils/formatters'
import { formatVersionLabel } from '../../utils/versionLabels'
import CommentContent from './CommentContent.vue'

const props = defineProps({ source: { type: Object, required: true } })
const { shareMode } = useShareAccessContext()
const { comments } = useViewerStore().sidebar
const label = computed(() => formatVersionLabel(props.source.version, 1))
const entries = shallowRef([])
const loading = ref(false)
const failed = ref(false)
const controller = new AbortController()

async function load() {
  loading.value = true
  failed.value = false
  try {
    const rows = await comments.loadBrief(props.source.query, controller.signal)
    entries.value = rows.map(commentWithSegments)
  } catch {
    if (!controller.signal.aborted) failed.value = true
  } finally {
    loading.value = false
  }
}

onBeforeUnmount(() => controller.abort())
void load()
</script>

<style scoped>
.viewer-brief {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: var(--v-space-5);
  overflow-wrap: anywhere;
  user-select: text;
}

.brief-heading {
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
  margin: 0 0 var(--v-space-3);
  color: var(--v-text);
  font-size: var(--v-text-xl);
  font-weight: 650;
  letter-spacing: -0.02em;
}

.brief-version {
  max-width: 50%;
  padding: 2px 7px;
  border-radius: var(--v-radius-sm);
  background: var(--v-accent-subtle);
  color: var(--v-accent);
  font-size: var(--v-text-sm);
  letter-spacing: normal;
}

.brief-entry + .brief-entry {
  margin-top: var(--v-space-5);
  padding-top: var(--v-space-4);
  border-top: 1px solid var(--v-divider);
}

.brief-status, .brief-byline {
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
}

.brief-byline {
  --comment-avatar-size: 22px;
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
  margin-bottom: var(--v-space-3);
  white-space: nowrap;
}

.brief-byline .author { font-weight: 550; }
.brief-entry :deep(.comment-text) { font-size: var(--v-text-md); line-height: 1.65; }
.brief-entry :deep(.comment-attachments) { margin-top: var(--v-space-3); }

@media (max-width: 768px) {
  .viewer-brief { padding: var(--v-space-4); }
}
</style>
