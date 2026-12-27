<template>
  <p v-if="!editing" class="comment-text">
    <span v-if="comment.text" class="comment-message">
      <template v-for="(segment, segmentIndex) in comment.textSegments" :key="`${comment.id}-${segmentIndex}`">
        <a
          v-if="segment.type === 'link'"
          class="comment-text-link"
          :href="segment.href"
          target="_blank"
          rel="noopener noreferrer"
          @click.stop
        >{{ segment.text }}</a>
        <button
          v-else-if="segment.type === 'mention'"
          type="button"
          class="comment-mention-chip"
          :title="`Open ${segment.reference.name || segment.text}`"
          @click.stop="onOpenAttachmentLightbox(comment, segment.reference)"
        >
          <svg class="icon"><use :href="commentAttachmentIcon(segment.reference)"/></svg>
          <span>{{ segment.text }}</span>
        </button>
        <template v-else>{{ segment.text }}</template>
      </template>
    </span>
    <span v-else-if="comment.annotation_data" class="comment-text-placeholder">Drawing annotation</span>
  </p>

  <div v-if="comment.attachments && comment.attachments.length" class="comment-attachments">
    <template v-for="attachment in comment.attachments" :key="attachment.id">
      <CommentVoiceNote
        v-if="attachment.kind === 'audio'"
        :attachment="attachment"
        :url="getCommentAttachmentUrl(comment, attachment)"
      />
      <CommentAttachmentCard
        v-else
        :attachment="attachment"
        :url="attachment.attachment_type === 'reference' ? '' : getCommentAttachmentUrl(comment, attachment)"
        @open="onOpenAttachmentLightbox(comment, attachment)"
      />
    </template>
  </div>
</template>

<script setup>
import { commentAttachmentIcon } from '../../utils/commentDisplay'
import CommentAttachmentCard from './CommentAttachmentCard.vue'
import CommentVoiceNote from './CommentVoiceNote.vue'

defineProps({
  comment: { type: Object, required: true },
  editing: { type: Boolean, default: false },
  getCommentAttachmentUrl: { type: Function, required: true },
  onOpenAttachmentLightbox: { type: Function, required: true },
})
</script>
