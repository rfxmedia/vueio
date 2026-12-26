<template>
  <header class="v-page-header v-page-header-compact project-browser-header">
    <div class="project-browser-heading">
      <h1 class="v-page-title">{{ title }}</h1>
      <p class="project-browser-summary"><slot name="summary" /></p>
    </div>
    <div class="v-page-actions project-browser-actions">
      <VBrowserViewToggle :label="title + ' view'" :view-mode="viewMode" @set-view="$emit('set-view', $event)" />
      <slot />
    </div>
  </header>
</template>

<script setup>
import VBrowserViewToggle from '../files/VBrowserViewToggle.vue'
import '../../assets/project-browser.css'

defineProps({
  title: { type: String, required: true },
  viewMode: { type: String, required: true },
})
defineEmits(['set-view'])
</script>
