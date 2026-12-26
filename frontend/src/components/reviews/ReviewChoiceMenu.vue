<template>
  <VMenu v-model:open="open" teleport :min-width="220" panel-class="projects-sort-dropdown">
    <template #trigger="{ triggerProps }">
      <button
        type="button"
        class="v-btn v-btn-secondary project-sort-trigger"
        :class="{ 'is-filtered': filtered }"
        :aria-label="label + ', ' + selected"
        v-bind="triggerProps"
        @click="open = !open"
      >
        <svg class="icon project-sort-icon" aria-hidden="true"><use :href="icon" /></svg>
        <span class="v-truncate" :title="selected">{{ selected }}</span>
        <span v-if="filtered" class="project-sort-filter-dot" aria-hidden="true"></span>
        <svg class="icon project-sort-chevron" aria-hidden="true"><use href="#icon-chevron-down" /></svg>
      </button>
    </template>
    <div class="v-section-label v-dropdown-label">{{ label }}</div>
    <button
      v-for="option in options"
      :key="option.value"
      class="v-dropdown-item project-sort-option"
      type="button"
      role="menuitemradio"
      :aria-checked="option.value === modelValue"
      @click="$emit('update:modelValue', option.value)"
    >
      <span>{{ option.label }}</span>
      <svg v-if="option.value === modelValue" class="icon project-sort-check" aria-hidden="true"><use href="#icon-check" /></svg>
    </button>
  </VMenu>
</template>

<script setup>
import { computed, ref } from 'vue'
import { VMenu } from '../primitives'

const props = defineProps({
  modelValue: String,
  icon: String,
  label: String,
  options: { type: Array, required: true },
  filtered: Boolean,
})
defineEmits(['update:modelValue'])
const open = ref(false)
const selected = computed(() => props.options.find(o => o.value === props.modelValue)?.label || props.label)
</script>

<style scoped>
.project-sort-trigger { max-width: 200px; }
.v-menu, .project-sort-trigger { min-width: 0; }
.v-menu .project-sort-trigger { width: 100%; }
</style>
