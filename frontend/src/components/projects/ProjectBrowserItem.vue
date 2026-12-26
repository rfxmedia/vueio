<template>
  <div
    :class="[
      list ? 'v-project-list-item' : 'v-card v-card-interactive v-project-card',
      { 'has-open-menu': menuOpen, 'is-opening': opening },
    ]"
    role="link"
    tabindex="0"
    :aria-label="label"
    @click="$emit('open')"
    @keydown.enter.self="$emit('open')"
    @keydown.space.self.prevent="$emit('open')"
  >
    <div :class="list ? 'v-project-list-thumb' : 'v-project-thumb'">
      <div class="v-project-thumb-blank" :class="{ 'v-project-thumb-blank-sm': list }" :style="identityColorStyle(item.id)">
        <span class="v-project-thumb-initials">{{ initials }}</span>
      </div>
      <VMediaThumbnail v-if="thumbnail" :src="thumbnail" :model="model" class="v-project-cover" />
      <slot v-if="!list" name="badge" />
    </div>
    <div :class="list ? 'v-project-list-main' : 'v-project-body'">
      <div :class="list ? 'v-project-list-title' : 'v-project-title'" :title="item.title">{{ item.title }}</div>
      <slot v-if="list" name="subtitle" />
      <template v-else>
        <div class="v-project-meta"><slot name="meta" /></div>
        <div class="v-project-footer"><slot name="footer" /></div>
      </template>
    </div>
    <slot v-if="list" name="columns" />
    <div
      :class="[list ? 'project-card-actions v-row-overflow' : 'v-card-overflow v-project-menu', { 'is-open': menuOpen }]"
      @click.stop
    >
      <VMenu
        v-if="hasMenu"
        :open="menuOpen"
        align="end"
        teleport
        class="project-menu"
        panel-class="project-card-menu-dropdown"
        @update:open="$emit('close-menu')"
      >
        <template #trigger="{ triggerProps }">
          <VOverflowButton
            floating
            v-bind="triggerProps"
            :label="'Actions for ' + item.title"
            :active="menuOpen"
            @click="$emit('toggle-menu')"
          />
        </template>
        <slot name="menu" />
      </VMenu>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import VMediaThumbnail from '../media/VMediaThumbnail.vue'
import { VMenu, VOverflowButton } from '../primitives'
import { identityColorStyle } from '../../utils/semanticColors'

const props = defineProps({
  item: { type: Object, required: true },
  label: { type: String, required: true },
  thumbnail: String,
  model: Boolean,
  list: Boolean,
  opening: Boolean,
  menuOpen: Boolean,
  hasMenu: { type: Boolean, default: true },
})
defineEmits(['open', 'toggle-menu', 'close-menu'])
const initials = computed(() => String(props.item.title || '').trim().split(/\s+/)
  .slice(0, 2).map(part => part.charAt(0)).join('').toUpperCase() || '?')
</script>
