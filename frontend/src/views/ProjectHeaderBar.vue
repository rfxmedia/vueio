<template>
  <ProjectMasthead
    :class="{ 'is-tracker': currentTracker, 'is-page': currentPage }"
    :title="currentProject.title"
    :thumbnail="currentProjectHeaderThumbnailUrl"
  >
    <template #badge>
      <span
        v-if="currentProject.storage_read_only && !storageUnavailable"
        class="project-storage-badge"
        title="Project files are on read-only storage. Change its permissions or relocate the project to make changes."
      >
        <svg class="icon"><use href="#icon-lock" /></svg>
        Read-only
        <svg class="icon project-storage-badge__info"><use href="#icon-info" /></svg>
      </span>
    </template>
    <div class="project-meta-row">
      <div v-if="currentTracker" class="tracker-header-context">
        <dl class="tracker-stats-tag" aria-label="Tracker summary">
          <div class="tracker-header-stat">
            <dd>{{ currentTracker.shots?.length || 0 }}</dd>
            <dt>Shots</dt>
          </div>
          <template v-if="canViewTrackerDetails !== false">
            <div class="tracker-header-stat">
              <dd>{{ trackerTotalDuration }}</dd>
              <dt>Runtime</dt>
            </div>
            <div class="tracker-header-stat">
              <dd>{{ trackerTotalFrames.toLocaleString() }}</dd>
              <dt>Frames</dt>
            </div>
          </template>
        </dl>
        <p v-if="currentProject.description" class="project-desc-text">{{ currentProject.description }}</p>
      </div>
      <span v-else-if="currentProject.description" class="project-desc-text is-standalone">{{ currentProject.description }}</span>
    </div>

    <template #actions>
      <VMenu
        v-if="!currentTracker && !currentPage && canShowProjectCreateMenu && !isRestrictedMember"
        :open="showNewMenu"
        align="end"
        teleport
        class="project-header-action-slot project-header-action-slot-primary"
        @update:open="setNewMenuOpen"
      >
        <template #trigger="{ triggerProps }">
          <button class="v-btn v-btn-primary v-btn-sm" v-bind="triggerProps" @click.stop="toggleProjectNewMenu()">
            <svg class="icon"><use href="#icon-plus"/></svg>
            <span class="project-header-btn-label">New</span>
          </button>
        </template>
        <VMenuActionList :actions="projectCreateMenuActions" />
      </VMenu>

      <VMenu
        v-if="!currentTracker && !currentPage && canShowProjectCreateMenu && isRestrictedMember"
        :open="showArtistNewMenu"
        align="end"
        teleport
        class="project-header-action-slot project-header-action-slot-primary"
        @update:open="setNewMenuOpen"
      >
        <template #trigger="{ triggerProps }">
          <button class="v-btn v-btn-primary v-btn-sm" v-bind="triggerProps" @click.stop="toggleArtistNewMenu()">
            <svg class="icon"><use href="#icon-plus"/></svg>
            <span class="project-header-btn-label">New</span>
          </button>
        </template>
        <VMenuActionList :actions="projectCreateMenuActions" />
      </VMenu>

      <button v-if="canOpenProjectSettings" type="button" class="v-btn v-btn-secondary v-btn-sm project-header-settings-btn project-header-action-slot" :aria-label="currentTracker ? 'Tracker settings' : currentPage ? 'Dashboard settings' : 'Project settings'" @click="openProjectSettings()">
        <svg class="icon"><use href="#icon-settings"/></svg>
        <span class="project-header-btn-label">Settings</span>
      </button>
    </template>

    <template #notices>
      <div
        v-if="showOfflineNotice || (currentProject.uses_internal_storage && isAdmin && !shareMode && !currentTracker && !currentPage)"
        class="project-header-notices"
      >
        <div v-if="showOfflineNotice" class="project-header-notice is-offline" :class="{ 'is-expanded': showOfflineDetails }">
          <span class="project-header-notice__icon" aria-hidden="true"><svg class="icon"><use href="#icon-alert" /></svg></span>
          <p class="project-header-notice__copy">
            <strong>{{ storageUnavailable ? 'Storage unavailable' : 'Media needs attention' }}</strong>
            <span v-if="storageUnavailable">Reconnect the drive, or relink the project folder.</span>
            <span v-else>{{ mediaIssueCount }} file{{ mediaIssueCount === 1 ? '' : 's' }} need{{ mediaIssueCount === 1 ? 's' : '' }} attention</span>
          </p>
          <div v-if="isAdmin" class="project-header-notice__actions">
            <button v-if="!storageUnavailable" type="button" class="v-btn v-btn-quiet v-btn-sm" :aria-expanded="showOfflineDetails" @click="toggleOfflineDetails">
              {{ showOfflineDetails ? 'Hide' : 'Details' }}
              <svg class="icon project-header-notice__chevron" :class="{ 'is-open': showOfflineDetails }"><use href="#icon-chevron-down" /></svg>
            </button>
            <button v-if="storageUnavailable" type="button" class="v-btn v-btn-quiet v-btn-sm" @click="openRelocateProject">Relink folder</button>
            <button v-else type="button" class="v-btn v-btn-quiet v-btn-sm" @click="openRelinkMedia">Find media</button>
            <button
              type="button"
              class="v-icon-action is-muted is-compact project-header-notice__dismiss"
              aria-label="Dismiss media notice"
              title="Dismiss"
              @click="dismissOfflineNotice"
            >
              <svg class="icon" aria-hidden="true"><use href="#icon-close" /></svg>
            </button>
          </div>

          <div v-if="showOfflineDetails && !storageUnavailable" class="project-offline-details">
            <div v-if="offlineDetailsLoading" class="project-offline-details__state">Loading file details…</div>
            <div v-else-if="offlineDetailsError" class="project-offline-details__state is-error">
              <span>{{ offlineDetailsError }}</span>
              <button type="button" class="v-btn v-btn-quiet v-btn-sm" @click="loadOfflineDetails">Retry</button>
            </div>
            <div v-else-if="!offlineMedia.length" class="project-offline-details__state">No files need attention.</div>
            <div v-else class="project-offline-details__list">
              <div v-for="item in offlineMedia" :key="item.asset_id" class="project-offline-item">
                <span class="project-offline-item__icon" aria-hidden="true"><svg class="icon"><use :href="item.references?.length ? '#icon-video' : '#icon-file'" /></svg></span>
                <div class="project-offline-item__copy">
                  <strong>{{ item.file_name || 'File' }}</strong>
                  <span>{{ formatOfflineIssue(item) }}</span>
                  <small :title="item.file_path">{{ item.file_path }}</small>
                  <details v-if="item.references?.length" class="project-offline-item__references">
                    <summary>{{ item.references.length }} affected version{{ item.references.length === 1 ? '' : 's' }}</summary>
                    <ul><li v-for="reference in item.references" :key="reference.version_id || reference.shot_id">{{ formatOfflineReference(reference) }}</li></ul>
                  </details>
                </div>
              </div>
              <p v-if="offlineDetailsTotal > offlineMedia.length" class="project-offline-details__more">
                Showing {{ offlineMedia.length }} of {{ offlineDetailsTotal }} files
              </p>
            </div>
          </div>
        </div>

        <div v-if="currentProject.uses_internal_storage && isAdmin && !shareMode && !currentTracker && !currentPage" class="project-header-notice is-storage-hint">
          <span class="project-header-notice__icon" aria-hidden="true"><svg class="icon"><use href="#icon-folder" /></svg></span>
          <p class="project-header-notice__copy">
            <strong>Legacy internal storage</strong>
            <span>Choose a working project folder</span>
          </p>
          <button type="button" class="v-btn v-btn-quiet v-btn-sm" @click="openRelocateProject">Relink folder</button>
        </div>
      </div>
    </template>
  </ProjectMasthead>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ProjectMasthead from '../components/projects/ProjectMasthead.vue'
import api, { getApiErrorMessage } from '../lib/api'
import { VMenu, VMenuActionList } from '../components/primitives'
import { useProjectCreateMenu } from '../composables/useProjectCreateMenu'
import { useProjectTrackerSelectionStore } from '../ownership/projectTrackerSelection'
import { useSessionAuthStore } from '../ownership/sessionAuth'
import { useShareAccessContext } from '../ownership/shareAccessContext'
import { useProjectWorkspaceStore } from '../ownership/projectWorkspace'

const { currentProject, currentTracker, currentPage } = useProjectTrackerSelectionStore()
const { currentUser, isAdmin, isRestrictedMember } = useSessionAuthStore()
const { shareMode } = useShareAccessContext()
const {
  currentProjectHeaderThumbnailUrl,
  canOpenProjectSettings,
  canViewTrackerDetails,
  openProjectSettings,
  openRelinkMedia,
  openRelocateProject,
  trackerTotalDuration,
  trackerTotalFrames,
  showNewMenu,
  toggleProjectNewMenu,
  closeNewMenu,
  showArtistNewMenu,
  toggleArtistNewMenu,
} = useProjectWorkspaceStore()
const {
  canShowProjectCreateMenu,
  projectCreateMenuActions,
} = useProjectCreateMenu()

/* VMenu owns dismissal (outside pointerdown, Escape with focus restore, Tab)
   and only ever reports closing, so this just forwards to the store. */
function setNewMenuOpen(open) {
  if (!open) closeNewMenu()
}

const showOfflineDetails = ref(false)
const offlineDetailsLoading = ref(false)
const offlineDetailsError = ref('')
const offlineDetailsProjectId = ref('')
const offlineMedia = ref([])
const offlineDetailsTotal = ref(0)
const offlineDetailsStorageAvailable = ref(true)
const offlineNoticeDismissed = ref(false)
let offlineDetailsRequest = 0
const storageUnavailable = computed(() => currentProject.value?.storage_available === false || !offlineDetailsStorageAvailable.value)
const mediaIssueCount = computed(() => offlineDetailsProjectId.value === currentProject.value?.id
  ? offlineDetailsTotal.value : Number(currentProject.value?.unavailable_asset_count || 0))

const offlineNoticeStorageKey = computed(() => {
  const projectId = currentProject.value?.id
  if (!projectId) return ''
  return `vueio:offline-notice-dismissed:${currentUser.value?.id || 'session'}:${projectId}`
})

const showOfflineNotice = computed(() => (
  (storageUnavailable.value || mediaIssueCount.value > 0)
  && !offlineNoticeDismissed.value
  && !shareMode.value
))

function syncOfflineNoticeDismissal() {
  const key = offlineNoticeStorageKey.value
  if (!key || typeof window === 'undefined') {
    offlineNoticeDismissed.value = false
    return
  }
  try {
    offlineNoticeDismissed.value = Boolean(window.localStorage.getItem(key))
  } catch {
    offlineNoticeDismissed.value = false
  }
}

function dismissOfflineNotice() {
  const key = offlineNoticeStorageKey.value
  if (!key || typeof window === 'undefined') return
  try {
    window.localStorage.setItem(key, 'dismissed')
    offlineNoticeDismissed.value = true
    showOfflineDetails.value = false
  } catch {
    // Browsers may deny storage in hardened private contexts; the notice remains visible.
  }
}

async function loadOfflineDetails() {
  const projectId = currentProject.value?.id
  if (!projectId || !isAdmin.value) return
  const request = ++offlineDetailsRequest
  offlineDetailsLoading.value = true
  offlineDetailsError.value = ''
  try {
    const { data } = await api.get(`/api/projects/${encodeURIComponent(projectId)}/offline-media`)
    if (request !== offlineDetailsRequest) return
    offlineMedia.value = data.items || []
    offlineDetailsTotal.value = Number(data.total || 0)
    offlineDetailsStorageAvailable.value = data.storage_available !== false
    offlineDetailsProjectId.value = projectId
  } catch (error) {
    if (request === offlineDetailsRequest) offlineDetailsError.value = getApiErrorMessage(error, 'Unable to load file details.')
  } finally {
    if (request === offlineDetailsRequest) offlineDetailsLoading.value = false
  }
}

async function toggleOfflineDetails() {
  showOfflineDetails.value = !showOfflineDetails.value
  if (showOfflineDetails.value) {
    await loadOfflineDetails()
  }
}

function formatOfflineIssue(item) {
  if (item.issue === 'relink' || item.unavailable_reason === 'duplicate_active_generation') return 'Locate the original file to reconnect it.'
  if (item.issue === 'changed' || ['replaced', 'external_signature_mismatch'].includes(item.unavailable_reason)) {
    return 'File changed — locate the original, or add the current file as a new version.'
  }
  return 'File missing — locate the original to reconnect it.'
}

function formatOfflineReference(reference) {
  return [reference.tracker_name, reference.shot_code, reference.version_label].filter(Boolean).join(' · ')
}

// A refreshed project summary supersedes previously loaded issue details.
watch([currentProject, () => currentProject.value?.storage_available, () => currentProject.value?.unavailable_asset_count], () => {
  offlineDetailsRequest += 1
  showOfflineDetails.value = false
  offlineDetailsProjectId.value = ''
  offlineMedia.value = []
  offlineDetailsTotal.value = 0
  offlineDetailsStorageAvailable.value = true
  offlineDetailsLoading.value = false
  offlineDetailsError.value = ''
})

watch(offlineNoticeStorageKey, syncOfflineNoticeDismissal, { immediate: true })
</script>
