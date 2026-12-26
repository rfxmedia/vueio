<template>
  <button
    type="button"
    :class="[badge ? 'comment-badge v-media-badge' : 'review-status', { 'has-notes': item.open_note_count }]"
    :aria-label="'View notes for ' + (item.title || item.name) + ', ' + label"
    @click.stop="$emit('show')"
  >
    <svg class="icon" aria-hidden="true"><use :href="resolved ? '#icon-check' : '#icon-comment'" /></svg>
    {{ label }}
  </button>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ item: { type: Object, required: true }, badge: Boolean })
defineEmits(['show'])

const resolved = computed(() => !props.item.open_note_count && (props.item.note_count || props.item.comment_count))
const label = computed(() => {
  if (props.item.open_note_count) return props.item.open_note_count + ' open'
  return resolved.value ? 'Resolved' : 'No notes'
})
</script>

<style scoped>
button { cursor: pointer; }
.review-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
  min-height: 26px;
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  white-space: nowrap;
}
.review-status .icon { width: 14px; height: 14px; }
.review-status.has-notes { color: var(--v-status-review-text); font-weight: 600; }
.review-status:hover { text-decoration: underline; }
.comment-badge { top: var(--v-space-2); bottom: auto; left: var(--v-space-2); }
.comment-badge:hover, .comment-badge:focus-visible { outline: 2px solid var(--v-border-focus); }
.comment-badge.has-notes { color: var(--v-on-accent); background: var(--v-accent); }
@media (max-width: 768px) {
  .review-status { font-size: var(--v-text-xs); }
  .comment-badge { top: 6px; left: 6px; padding: 0 7px; }
}
</style>
