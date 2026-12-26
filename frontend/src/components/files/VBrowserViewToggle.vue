<template>
  <div :class="compact ? 'v-view-toggle' : 'project-view-toggle'" role="group" :aria-label="label">
    <button
      v-for="option in modes"
      :key="option.value"
      type="button"
      :class="compact && ['v-view-toggle-btn', { active: viewMode === option.value }]"
      :aria-pressed="viewMode === option.value"
      :aria-label="option.label + ' view'"
      :title="option.label + ' view'"
      @click="$emit('set-view', option.value)"
    >
      <svg class="icon" aria-hidden="true"><use :href="'#icon-' + option.value" /></svg>
      <span v-if="!compact" class="project-view-toggle__label">{{ option.label }}</span>
    </button>
  </div>
</template>

<script setup>
defineProps({
  viewMode: { type: String, required: true },
  label: { type: String, default: 'File view' },
  compact: Boolean,
})
defineEmits(['set-view'])

const modes = [{ value: 'grid', label: 'Grid' }, { value: 'list', label: 'List' }]
</script>
