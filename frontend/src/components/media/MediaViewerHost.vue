<template>
  <main
    v-if="currentMedia"
    class="player-view"
    :class="{
      'image-mode': isViewingImage,
      'pdf-mode': isViewingPdf,
      'model-mode': surfaceProps.isViewingModel,
      'compare-mode': versionCompareActive,
    }"
    :aria-label="hostAriaLabel"
  >
    <section class="player-stage" :class="{ 'has-image-preview': isViewingImage }">
      <MediaVersionCompareSurface
        v-if="versionCompareActive && versionComparePrimaryMedia && versionCompareSecondaryMedia"
        :mode="versionCompareMode"
        :primary-media="versionComparePrimaryMedia"
        :secondary-media="versionCompareSecondaryMedia"
        :primary-label="versionComparePrimaryLabel"
        :secondary-label="versionCompareSecondaryLabel"
        :version-options="versionCompareOptions"
        :primary-version-key="versionComparePrimaryKey"
        :secondary-version-key="versionCompareSecondaryKey"
        :overlay-available="versionCompareOverlayAvailable"
        :resolve-media-routes="resolveViewerMediaRoutes"
        :format-timecode="formatTimecode"
        :frame-rate="videoFrameRate"
        @update:mode="$emit('update:versionCompareMode', $event)"
        @update-primary-version="$emit('update-primary-version', $event)"
        @update-secondary-version="$emit('update-secondary-version', $event)"
        @exit="$emit('exit-version-compare')"
      />
      <MediaViewerSurface v-else v-bind="surfaceProps" />
      <div v-if="isViewingImage && !versionCompareActive && !surfaceProps.mediaUnavailable" class="image-color-preview-controls">
        <MediaColorPreviewMenu :key="currentMedia?.path" v-bind="colorPreviewProps" />
      </div>

      <Transition name="v-attachment-lightbox-fade">
        <div
          v-if="attachmentLightbox"
          class="v-attachment-lightbox"
          role="dialog"
          aria-modal="true"
          @pointerdown.self="$emit('close-attachment-lightbox')"
          @click="$emit('close-attachment-lightbox')"
        >
          <div class="v-attachment-lightbox-panel" @click.stop>
            <div class="v-attachment-lightbox-header">
              <div class="v-attachment-lightbox-title">
                <svg class="icon"><use :href="attachmentLightbox.kind === 'video' ? '#icon-video' : '#icon-image'"/></svg>
                <span class="v-truncate">{{ attachmentLightbox.name || 'Attachment' }}</span>
              </div>
              <a
                v-if="attachmentLightbox.downloadUrl"
                class="v-icon-action is-muted"
                :href="attachmentLightbox.downloadUrl"
                :download="attachmentLightbox.name || 'attachment'"
                title="Download attachment"
                @pointerdown.stop
                @click.stop
              >
                <svg class="icon"><use href="#icon-download"/></svg>
              </a>
              <button
                type="button"
                class="v-icon-action is-muted"
                title="Close attachment"
                @pointerdown.stop.prevent="$emit('close-attachment-lightbox')"
                @click.stop="$emit('close-attachment-lightbox')"
              >
                <svg class="icon"><use href="#icon-close"/></svg>
              </button>
            </div>

            <div class="v-attachment-lightbox-body">
              <img
                v-if="attachmentLightbox.kind === 'image'"
                :src="attachmentLightbox.url"
                :alt="attachmentLightbox.name || ''"
                class="v-attachment-lightbox-media"
              />
              <video
                v-else
                :src="attachmentLightbox.url"
                class="v-attachment-lightbox-media"
                controls
                autoplay
                playsinline
                webkit-playsinline
                preload="metadata"
              ></video>
            </div>
          </div>
        </div>
      </Transition>

      <MediaViewerToolbar
        v-if="showToolbar && !versionCompareActive"
        v-bind="toolbarProps"
      />
    </section>
    <aside v-if="!versionCompareActive" class="viewer-sidebar">
      <div class="sidebar-tabs">
        <VTabs
          :model-value="sidebarTab"
          :variant="sidebarTabVariant"
          :tabs="sidebarTabs"
          :full-width="true"
          @update:model-value="$emit('update:sidebarTab', $event)"
        />
      </div>

      <MediaViewerInfoPanel
        v-if="sidebarTab === 'info'"
        v-bind="infoPanelProps"
        :is-admin="isAdmin && !shareMode"
      />

      <MediaViewerBriefPanel
        v-else-if="sidebarTab === 'brief' && briefSource"
        :key="briefSource.query"
        :source="briefSource"
      />

      <MediaViewerExtrasPanel
        v-else-if="sidebarTab === 'extras' && extrasPanelProps"
        :shot="extrasPanelProps.shot"
        :version="extrasPanelProps.version"
      />

      <MediaViewerCommentsPanel
        v-else
        :new-comment="newComment"
        :user-name-input="userNameInput"
        :drawing-color="drawingColor"
        :current-user="currentUser"
        :can-delete-any-comment="canDeleteAnyComment"
        v-bind="commentsPanelProps"
        @update:new-comment="$emit('update:newComment', $event)"
        @update:user-name-input="$emit('update:userNameInput', $event)"
        @update:drawing-color="$emit('update:drawingColor', $event)"
      />
    </aside>
  </main>
</template>

<script setup>
import { computed, defineAsyncComponent } from 'vue'
import { VTabs } from '../primitives'
import MediaViewerToolbar from './MediaViewerToolbar.vue'
import MediaColorPreviewMenu from './MediaColorPreviewMenu.vue'
import MediaViewerSurface from './MediaViewerSurface.vue'
import MediaViewerBriefPanel from './MediaViewerBriefPanel.vue'
import MediaViewerInfoPanel from './MediaViewerInfoPanel.vue'
import MediaViewerCommentsPanel from './MediaViewerCommentsPanel.vue'
import { useProjectTrackerSelectionStore } from '../../ownership/projectTrackerSelection'
import { useSessionAuthStore } from '../../ownership/sessionAuth'
import { useShareAccessContext } from '../../ownership/shareAccessContext'

const MediaVersionCompareSurface = defineAsyncComponent(() => import('./MediaVersionCompareSurface.vue'))
const MediaViewerExtrasPanel = defineAsyncComponent(() => import('./MediaViewerExtrasPanel.vue'))

const props = defineProps({
  currentMedia: { type: Object, default: null },
  isViewingImage: { type: Boolean, default: false },
  isViewingPdf: { type: Boolean, default: false },
  versionCompareActive: { type: Boolean, default: false },
  versionCompareMode: { type: String, default: 'wipe' },
  versionComparePrimaryMedia: { type: Object, default: null },
  versionCompareSecondaryMedia: { type: Object, default: null },
  versionComparePrimaryLabel: { type: String, default: '' },
  versionCompareSecondaryLabel: { type: String, default: '' },
  versionCompareOptions: { type: Array, default: () => [] },
  versionComparePrimaryKey: { type: String, default: '' },
  versionCompareSecondaryKey: { type: String, default: '' },
  versionCompareOverlayAvailable: { type: Boolean, default: false },
  briefSource: { type: Object, default: null },
  extrasPanelProps: { type: Object, default: null },
  resolveViewerMediaRoutes: { type: Function, required: true },
  formatTimecode: { type: Function, required: true },
  videoFrameRate: { type: Number, default: 24 },
  attachmentLightbox: { type: Object, default: null },
  showToolbar: { type: Boolean, default: false },
  surfaceProps: { type: Object, required: true },
  toolbarProps: { type: Object, required: true },
  colorPreviewProps: { type: Object, default: () => ({}) },
  infoPanelProps: { type: Object, required: true },
  commentsPanelProps: { type: Object, required: true },
  sidebarTab: { type: String, default: 'comments' },
  sidebarTabs: { type: Array, default: () => [] },
  sidebarTabVariant: { type: String, default: 'rail' },
  newComment: { type: String, default: '' },
  userNameInput: { type: String, default: '' },
  drawingColor: { type: String, default: '#ff3b30' },
})

defineEmits([
  'update:versionCompareMode',
  'update-primary-version',
  'update-secondary-version',
  'exit-version-compare',
  'close-attachment-lightbox',
  'update:sidebarTab',
  'update:newComment',
  'update:userNameInput',
  'update:drawingColor',
])

const { currentProject, currentTracker } = useProjectTrackerSelectionStore()
const { currentUser, isAdmin, isRestrictedMember } = useSessionAuthStore()
const { shareMode } = useShareAccessContext()
// Mirrors the server: admins, and project owners who are not restricted members.
const canDeleteAnyComment = computed(() => !shareMode.value && (
  isAdmin.value || (!isRestrictedMember.value && currentProject.value?.access_role === 'owner')
))

const hostAriaLabel = computed(() => {
  if (shareMode.value) return 'Shared media viewer'
  return currentTracker.value?.name || currentProject.value?.title || props.currentMedia?.name || 'Media viewer'
})
</script>

<style scoped>
.has-image-preview { position: relative; }
.image-color-preview-controls {
  --viewer-control-size: var(--v-btn-height-lg);
  position: absolute;
  bottom: var(--v-space-3);
  right: var(--v-space-3);
  z-index: 5;
  padding: var(--v-space-1);
  border: 1px solid var(--v-surface-border-soft);
  border-radius: var(--v-radius-md);
  background: var(--v-surface-panel);
}
</style>
