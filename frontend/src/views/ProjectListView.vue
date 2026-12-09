<template>
      <!-- Projects List -->
      <div class="projects-list">
        <!-- Page Header -->
        <header class="v-page-header v-page-header-compact project-browser-header">
          <div class="project-browser-heading">
            <h1 class="v-page-title">Projects</h1>
            <p class="project-browser-summary">
              <span>{{ projectCountLabel }}</span>
              <span class="project-browser-summary__divider" aria-hidden="true"></span>
              <span class="project-browser-summary__active">
                <span class="v-project-status-dot"></span>
                {{ activeProjectCount }} active
              </span>
            </p>
          </div>

          <div class="v-page-actions project-browser-actions">
              <!-- View Toggle -->
              <div class="project-view-toggle" role="group" aria-label="Project view">
                <button
                  type="button"
                  title="Grid view"
                  aria-label="Grid view"
                  :aria-pressed="!projectsListView"
                  @click="setProjectsListView(false)"
                >
                  <svg class="icon" aria-hidden="true"><use href="#icon-grid"/></svg>
                  <span class="project-view-toggle__label">Grid</span>
                </button>
                <button
                  type="button"
                  title="List view"
                  aria-label="List view"
                  :aria-pressed="projectsListView"
                  @click="setProjectsListView(true)"
                >
                  <svg class="icon" aria-hidden="true"><use href="#icon-list"/></svg>
                  <span class="project-view-toggle__label">List</span>
                </button>
              </div>

              <!-- Filter/Sort -->
              <VMenu
                :open="showSortMenu"
                align="start"
                teleport
                :min-width="220"
                class="projects-sort-menu"
                panel-class="projects-sort-dropdown"
                @update:open="open => !open && closeSortMenu()"
              >
                <template #trigger="{ triggerProps }">
                  <button
                    type="button"
                    class="v-btn v-btn-secondary project-sort-trigger"
                    :class="{ 'is-filtered': hideDoneProjects }"
                    :aria-label="hideDoneProjects ? 'Sort and filter projects, completed projects hidden' : 'Sort and filter projects'"
                    v-bind="triggerProps"
                    @click="toggleSortMenu()"
                  >
                    <svg class="icon project-sort-icon" aria-hidden="true"><use href="#icon-sort"/></svg>
                    <span class="project-sort-label">{{ projectSortLabel }}</span>
                    <span class="project-sort-label-compact">Sort</span>
                    <span v-if="hideDoneProjects" class="project-sort-filter-dot" aria-hidden="true"></span>
                    <svg class="icon project-sort-chevron" aria-hidden="true"><use href="#icon-chevron-down"/></svg>
                  </button>
                </template>
                <div class="v-section-label v-dropdown-label">Sort projects</div>
                <button
                  v-for="option in projectSortOptions"
                  :key="option.value"
                  class="v-dropdown-item project-sort-option"
                  type="button"
                  role="menuitemradio"
                  :aria-checked="projectSort === option.value"
                  @click="setProjectSort(option.value)"
                >
                  <span>{{ option.label }}</span>
                  <svg v-if="projectSort === option.value" class="icon project-sort-check" aria-hidden="true"><use href="#icon-check"/></svg>
                </button>
                <div class="v-dropdown-divider"></div>
                <div class="v-section-label v-dropdown-label">Organize view</div>
                <button class="v-dropdown-item project-sort-option" type="button" role="menuitemcheckbox" :aria-checked="groupByStatus" @click="toggleGroupByStatus()">
                  <span>Group by status</span>
                  <svg v-if="groupByStatus" class="icon project-sort-check" aria-hidden="true"><use href="#icon-check"/></svg>
                </button>
                <button class="v-dropdown-item project-sort-option" type="button" role="menuitemcheckbox" :aria-checked="hideDoneProjects" @click="toggleHideDoneProjects()">
                  <span>Hide completed</span>
                  <svg v-if="hideDoneProjects" class="icon project-sort-check" aria-hidden="true"><use href="#icon-check"/></svg>
                </button>
              </VMenu>

              <button v-if="canCreateProjects" type="button" class="v-btn v-btn-primary" @click="openCreateProjectModal()">
                <svg class="icon" aria-hidden="true"><use href="#icon-plus"/></svg>
                <span>New project</span>
              </button>
          </div>
        </header>

        <div v-if="projects.length === 0" class="v-empty-state">
          <svg class="icon v-empty-state-icon"><use href="#icon-project"/></svg>
          <p class="v-empty-state-title">No projects yet</p>
          <p class="v-empty-state-hint">{{ canCreateProjects ? 'Create a project to organize files and reviews.' : 'Projects will appear here when you are added to them.' }}</p>
        </div>

        <div v-else-if="sortedProjects.length === 0" class="v-empty-state">
          <svg class="icon v-empty-state-icon"><use href="#icon-search"/></svg>
          <p class="v-empty-state-title">No projects match this view</p>
          <p class="v-empty-state-hint">Completed projects are currently hidden.</p>
          <button v-if="hideDoneProjects" class="v-btn v-btn-secondary v-btn-sm" @click="toggleHideDoneProjects()">
            Show completed projects
          </button>
        </div>

        <!-- Grid View -->
        <div v-else-if="!projectsListView" class="project-groups">
          <section
            v-for="section in projectSections"
            :key="section.key"
            class="project-group"
          >
            <header
              v-if="section.grouped"
              class="v-section-label v-section-label--ruled project-group-header"
              :class="`is-${projectStatusVariant(section.status)}`"
            >
              <span class="v-dot" :class="`v-dot-${section.status.replace('_', '-')}`"></span>
              <h2 class="project-group-label">{{ section.label }}</h2>
              <span class="v-section-count project-group-count">{{ section.count }}</span>
            </header>

            <div class="file-grid v-projects-grid">
              <div
                v-for="p in section.projects"
                :key="p.id"
                class="v-card v-card-interactive file-card v-project-card"
                :class="{ 'has-open-menu': projectMenuOpen === p.id, 'is-opening': openingProjectId === p.id }"
                role="link"
                tabindex="0"
                :aria-label="`Open project ${p.title}`"
                @click="openProject(p.id)"
                @keydown.enter.self="openProject(p.id)"
                @keydown.space.prevent.self="openProject(p.id)"
              >
                <div class="v-project-thumb">
                  <div class="v-project-thumb-blank" :style="identityColorStyle(p.id)">
                    <span class="v-project-thumb-initials">{{ projectInitials(p) }}</span>
                  </div>
                  <VMediaThumbnail
                    :src="getProjectThumbnailUrl(p.id, p.thumbnail_path)"
                    class="v-project-cover"
                  />

                  <span
                    v-if="p.storage_read_only"
                    class="v-project-capability-badge v-project-readonly-badge"
                    :title="readOnlyExplanation"
                    :aria-label="readOnlyExplanation"
                  >
                    <svg class="icon"><use href="#icon-lock" /></svg>
                    <span>Read-only</span>
                    <svg class="icon v-project-readonly-badge__info"><use href="#icon-info" /></svg>
                  </span>
                </div>

                <div class="v-project-body">
                  <div class="v-project-title" :title="p.title">{{ p.title }}</div>

                  <div class="v-project-meta">
                    <span class="v-project-meta-item" :title="`${p.shot_count} shot${p.shot_count !== 1 ? 's' : ''}`">
                      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="2" y="2" width="20" height="20" rx="2.18" ry="2.18"/>
                        <line x1="7" y1="2" x2="7" y2="22"/><line x1="17" y1="2" x2="17" y2="22"/>
                        <line x1="2" y1="12" x2="22" y2="12"/><line x1="2" y1="7" x2="7" y2="7"/>
                        <line x1="2" y1="17" x2="7" y2="17"/><line x1="17" y1="7" x2="22" y2="7"/>
                        <line x1="17" y1="17" x2="22" y2="17"/>
                      </svg>
                      {{ p.shot_count }}<span class="v-project-meta-word"> shot{{ p.shot_count !== 1 ? 's' : '' }}</span>
                    </span>
                    <span class="v-project-meta-sep" aria-hidden="true">·</span>
                    <span
                      v-if="p.due_date"
                      class="v-project-meta-item"
                      :class="projectMeta(p).dueClass"
                      :title="projectMeta(p).dueTitle"
                    >
                      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/>
                        <line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>
                      </svg>
                      {{ projectMeta(p).dueLabel }}
                    </span>
                    <span v-else class="v-project-meta-item is-updated" :title="projectMeta(p).activityTitle">
                      <svg class="icon"><use href="#icon-clock" /></svg>
                      {{ projectMeta(p).updatedLabel }}
                    </span>
                  </div>

                  <div class="v-project-footer">
                    <ProjectStatusControl :project="p" :editable="canOpenProjectSettingsItem(p)" />
                  </div>
                </div>

                <div class="file-menu v-card-overflow v-project-menu" :class="{ 'is-open': projectMenuOpen === p.id }" @click.stop>
                  <VMenu
                    v-if="canShareProjectItem(p) || canDeleteProjectItem(p) || canOpenProjectSettingsItem(p)"
                    :open="projectMenuOpen === p.id"
                    align="end"
                    class="project-menu"
                    panel-class="file-menu-dropdown project-card-menu-dropdown"
                    @update:open="open => !open && resetProjectMenu()"
                  >
                    <template #trigger="{ triggerProps }">
                      <VOverflowButton type="button" floating v-bind="triggerProps" :active="projectMenuOpen === p.id" @click.stop="toggleProjectMenu(p.id)" />
                    </template>
                    <VMenuActionList :actions="projectMenuActions(p)" />
                  </VMenu>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- Flat View - List -->
        <div v-else class="v-projects-list-view">
          <div class="v-column-header v-project-list-header">
            <span class="v-list-col-project">Project</span>
            <span class="v-list-col-status">Status</span>
            <span class="v-list-col-shots">Shots</span>
            <span class="v-list-col-due">Due</span>
            <span class="v-list-col-updated">Updated</span>
            <span class="v-list-col-actions"></span>
          </div>

          <div class="v-projects-list-body">
            <div
              v-for="p in sortedProjects"
              :key="p.id"
              class="v-project-list-item"
              :class="{ 'has-open-menu': projectMenuOpen === p.id, 'is-opening': openingProjectId === p.id }"
              role="link"
              tabindex="0"
              :aria-label="`Open project ${p.title}`"
              @click="openProject(p.id)"
              @keydown.enter.self="openProject(p.id)"
              @keydown.space.prevent.self="openProject(p.id)"
            >
              <!-- Thumbnail -->
              <div class="v-project-list-thumb">
                <div class="v-project-thumb-blank v-project-thumb-blank-sm" :style="identityColorStyle(p.id)">
                  <span class="v-project-thumb-initials">{{ projectInitials(p) }}</span>
                </div>
                <VMediaThumbnail
                  :src="getProjectThumbnailUrl(p.id, p.thumbnail_path)"
                  class="v-project-cover"
                />
              </div>

              <!-- Title + subtle subtitle -->
              <div class="v-project-list-main">
                <div class="v-project-list-title">{{ p.title }}</div>
                <div
                  class="v-project-list-subtitle"
                  :class="{ 'has-desktop-subtitle': p.storage_read_only || projectMeta(p).flagOfflineMedia }"
                >
                  <span v-if="p.storage_read_only" class="v-project-status-inline is-readonly" :title="readOnlyExplanation">
                    <svg class="icon"><use href="#icon-lock" /></svg>
                    Read-only
                    <svg class="icon v-project-readonly-info"><use href="#icon-info" /></svg>
                  </span>
                  <ProjectStatusControl class="v-project-status-mobile" :project="p" :editable="canOpenProjectSettingsItem(p)" />
                  <span v-if="projectMeta(p).flagOfflineMedia" class="v-project-capability-inline is-warning">
                    <svg class="icon"><use href="#icon-alert" /></svg>
                    {{ p.storage_available === false ? 'Storage unavailable' : 'Check media' }}
                  </span>
                  <span class="v-project-list-meta-mobile">
                    <span>{{ p.shot_count }} shot{{ p.shot_count !== 1 ? 's' : '' }}</span>
                    <template v-if="p.due_date">
                      <span class="v-project-meta-sep" aria-hidden="true">·</span>
                      <span :class="projectMeta(p).dueClass">{{ projectMeta(p).dueSummary }}</span>
                    </template>
                  </span>
                </div>
              </div>

              <!-- Shot Count -->
              <div class="v-project-list-shots">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" opacity="0.55">
                  <rect x="2" y="2" width="20" height="20" rx="2.18" ry="2.18"/>
                  <line x1="7" y1="2" x2="7" y2="22"/><line x1="17" y1="2" x2="17" y2="22"/>
                  <line x1="2" y1="12" x2="22" y2="12"/>
                </svg>
                <span class="v-project-list-shots-value">{{ p.shot_count }}</span>
              </div>

              <!-- Status -->
              <div class="v-project-list-status" @click.stop>
                <ProjectStatusControl :project="p" :editable="canOpenProjectSettingsItem(p)" />
              </div>

              <!-- Due Date -->
              <div class="v-project-list-due">
                <template v-if="p.due_date">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" opacity="0.55">
                    <rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/>
                    <line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>
                  </svg>
                  <span :class="projectMeta(p).dueClass">{{ projectMeta(p).dueLabel }}</span>
                </template>
                <span v-else class="v-project-list-due-empty">Not set</span>
              </div>

              <div class="v-project-list-updated" :title="projectMeta(p).activityTitle">
                {{ projectMeta(p).updatedLabel }}
              </div>

              <!-- More Actions -->
              <div class="project-card-actions v-row-overflow" @click.stop>
                <VMenu
                  v-if="canShareProjectItem(p) || canDeleteProjectItem(p) || canOpenProjectSettingsItem(p)"
                  :open="projectMenuOpen === p.id"
                  align="end"
                  class="project-menu"
                  panel-class="project-card-menu-dropdown project-card-menu-dropdown-list"
                  @update:open="open => !open && resetProjectMenu()"
                >
                  <template #trigger="{ triggerProps }">
                    <VOverflowButton type="button" floating v-bind="triggerProps" :active="projectMenuOpen === p.id" @click.stop="toggleProjectMenu(p.id)" />
                  </template>
                  <VMenuActionList :actions="projectMenuActions(p)" />
                </VMenu>
              </div>
            </div>
          </div>
        </div>
      </div>
</template>

<script setup>
import { computed } from 'vue'
import ProjectStatusControl from '../components/projects/ProjectStatusControl.vue'
import VMediaThumbnail from '../components/media/VMediaThumbnail.vue'
import { VMenu, VMenuActionList, VOverflowButton } from '../components/primitives'
import { canonicalProjectStatus, projectStatusLabel, useProjectSettingsStore } from '../ownership/projectSettings'
import { useProjectTrackerSelectionStore } from '../ownership/projectTrackerSelection'
import { useProjectWorkspaceStore } from '../ownership/projectWorkspace'
import { useSessionAuthStore } from '../ownership/sessionAuth'
import { useViewerStore } from '../ownership/viewer'
import { formatDateMMDDYYYY as formatDate } from '../utils/formatters'
import { identityColorStyle } from '../utils/semanticColors'

const {
  projects,
  sortedProjects,
  hideDoneProjects,
  projectsListView,
  setProjectsListView,
  showSortMenu,
  toggleSortMenu,
  projectSort,
  projectSortLabel,
  setProjectSort,
  groupByStatus,
  toggleGroupByStatus,
  toggleHideDoneProjects,
  openCreateProjectModal,
  projectGroups,
  openProject,
  projectMenuOpen,
  resetProjectMenu,
  toggleProjectMenu,
  shareProjectFromList,
  deleteProjectConfirm,
} = useProjectWorkspaceStore()

/* VMenu owns dismissal for both menus; these only forward the close. */
function closeSortMenu() {
  showSortMenu.value = false
}

/* One list, rendered by both the grid and list cards. Dividers mark group
   boundaries; VMenuActionList drops any that end up leading or doubled. */
function projectMenuActions(project) {
  const canSettings = canOpenProjectSettingsItem(project)
  const canStorage = Boolean(project && isAdmin.value)
  return [
    { label: 'Project settings', icon: '#icon-settings', show: canSettings, run: () => openProjectSettings(project) },
    { divider: true },
    { label: 'Share project', icon: '#icon-share', show: canShareProjectItem(project), run: () => shareProjectFromList(project) },
    { divider: true },
    { label: 'Project folder', icon: '#icon-folder', show: canStorage, run: () => openProjectStorage(project) },
    { divider: true },
    { label: 'Delete project', icon: '#icon-trash', danger: true, show: canDeleteProjectItem(project), run: () => deleteProjectConfirm(project) },
  ]
}

const {
  openProjectSettings,
  openProjectStorage,
} = useProjectSettingsStore()

const { openingProjectId } = useProjectTrackerSelectionStore()
const { currentUser, isAdmin, canCreateProjects, canDeleteProjects } = useSessionAuthStore()
const { getProjectThumbnailUrl } = useViewerStore().media.core

function canDeleteProjectItem(project) {
  return Boolean(project && canDeleteProjects.value && (isAdmin.value || project.access_role === 'owner'))
}

function canOpenProjectSettingsItem(project) {
  return Boolean(
    project
    && (
      isAdmin.value
      || (
        currentUser.value?.app_access?.manage_project_content === true
        && ['owner', 'editor'].includes(project.access_role)
      )
    )
  )
}

function canShareProjectItem(project) {
  return Boolean(project && (isAdmin.value || project.access_role === 'owner'))
}

const readOnlyExplanation = 'Project files are on read-only storage. Change its permissions or relocate the project to make changes.'

const projectSortOptions = [
  { value: 'updated', label: 'Last updated' },
  { value: 'created', label: 'Created date' },
  { value: 'title', label: 'Project title' },
  { value: 'due_date', label: 'Due date' },
]

const activeProjectCount = computed(() => (
  projects.value.filter((project) => canonicalProjectStatus(project.status) === 'in_progress').length
))

const projectCountLabel = computed(() => {
  const visibleCount = sortedProjects.value.length
  const totalCount = projects.value.length
  const projectWord = totalCount === 1 ? 'project' : 'projects'

  if (hideDoneProjects.value && visibleCount !== totalCount) {
    return `${visibleCount} visible of ${totalCount} ${projectWord}`
  }

  return `${totalCount} ${projectWord}`
})

const projectSections = computed(() => {
  if (projectsListView.value) {
    return []
  }
  if (groupByStatus.value) {
    return projectGroups.value.map((group) => ({
      key: group.status,
      label: projectStatusLabel(group.status),
      status: group.status,
      count: group.projects.length,
      projects: group.projects,
      grouped: true,
    }))
  }
  return [
    {
      key: 'all-projects',
      label: 'Projects',
      status: 'all',
      count: sortedProjects.value.length,
      projects: sortedProjects.value,
      grouped: false,
    },
  ]
})

function projectStatusVariant(status) {
  if (canonicalProjectStatus(status) === 'in_progress') return 'active'
  if (status === 'waiting_review') return 'review'
  if (status === 'edits_requested') return 'hold'
  if (status === 'not_started') return 'draft'
  return status || 'draft'
}

const projectDateFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
})

const projectCompactDateFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
})

function parsedProjectDate(value) {
  if (!value) return null
  if (typeof value === 'number') {
    const milliseconds = value < 1e12 ? value * 1000 : value
    const date = new Date(milliseconds)
    return Number.isNaN(date.getTime()) ? null : date
  }
  const normalizedValue = /^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T12:00:00` : value
  const date = new Date(normalizedValue)
  return Number.isNaN(date.getTime()) ? null : date
}

const EMPTY_PROJECT_META = Object.freeze({
  dueTitle: '',
  dueLabel: 'Not set',
  dueSummary: '',
  dueClass: Object.freeze({ 'is-overdue': false, 'is-due-soon': false }),
  updatedLabel: 'Not recorded',
  activityTitle: 'Not recorded',
  flagOfflineMedia: false,
})

const projectDisplayMetaMap = computed(() => {
  const map = new Map()
  const nowMs = Date.now()
  const cutoff = new Date(nowMs)
  cutoff.setDate(cutoff.getDate() + 7)
  cutoff.setHours(23, 59, 59, 999)
  const soonCutoffMs = cutoff.getTime()

  for (const project of projects.value || []) {
    if (!project) continue
    const isDone = canonicalProjectStatus(project.status) === 'done'
    const dueDate = parsedProjectDate(project.due_date)
    let isOverdue = false
    let isDueSoon = false
    if (dueDate && !isDone) {
      dueDate.setHours(23, 59, 59, 999)
      const dueMs = dueDate.getTime()
      isOverdue = dueMs < nowMs
      isDueSoon = !isOverdue && dueMs <= soonCutoffMs
    }
    const compactDue = dueDate ? projectCompactDateFormatter.format(dueDate) : 'Not set'
    const dueLabel = isOverdue ? `Overdue ${compactDue}` : compactDue
    const dueSummary = isOverdue ? dueLabel : `Due ${compactDue}`
    const dueTitle = project.due_date ? `Due ${formatDate(project.due_date)}` : ''

    const updatedDate = parsedProjectDate(project.updated_at)
    const updatedLabel = updatedDate ? projectDateFormatter.format(updatedDate) : 'Not recorded'
    const activityTitle = updatedLabel === 'Not recorded' ? updatedLabel : `Updated ${updatedLabel}`

    map.set(project.id, {
      dueTitle,
      dueLabel,
      dueSummary,
      dueClass: { 'is-overdue': isOverdue, 'is-due-soon': isDueSoon },
      updatedLabel,
      activityTitle,
      flagOfflineMedia: Boolean(project.has_offline_media && !isDone),
    })
  }
  return map
})

function projectMeta(project) {
  return projectDisplayMetaMap.value.get(project?.id) || EMPTY_PROJECT_META
}

function projectInitials(p) {
  const title = String(p?.title || '').trim()
  if (!title) return '?'
  const parts = title.split(/\s+/).filter(Boolean).slice(0, 2)
  const letters = parts.map((part) => part.charAt(0)).join('')
  return (letters || title.charAt(0)).toUpperCase()
}

</script>

<style>
.projects-list {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--v-bg);
}

.project-groups {
  display: flex;
  flex-direction: column;
  gap: 32px;
  padding: 22px 24px 44px;
}

.project-group {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin: 0;
  min-width: 0;
}

/* Same heading language as the sidebar: dot, plain label, count pill. */
.project-group-header {
  gap: var(--v-space-2);
  min-height: 24px;
  padding-inline: 2px;
  color: var(--v-text-secondary);
  font-size: var(--v-text-base);
  font-weight: 650;
  letter-spacing: 0;
  text-transform: none;
}

.project-group-header .v-dot {
  margin-right: 2px;
}

.project-group-label {
  white-space: nowrap;
}

.project-group-count {
  min-width: 20px;
  background: color-mix(in srgb, var(--v-text) 6%, transparent);
  box-shadow: none;
  font-size: var(--v-text-xs);
  font-weight: 500;
}


/* ─── Project Cards ───────────────────────────────────────────────────────── */

.v-project-card {
  position: relative;
  min-width: 0;
  min-height: 100%;
  display: flex;
  flex-direction: column;
  isolation: isolate;
  overflow: hidden;
  border-radius: var(--v-radius-lg);
  background: color-mix(in srgb, var(--v-surface-panel) 94%, black);
  border-color: var(--v-surface-border-soft);
  box-shadow: none;
  content-visibility: auto;
  contain-intrinsic-size: 250px 230px;
  transition:
    border-color var(--v-duration-fast) var(--v-ease-emphasized),
    background var(--v-duration-fast) var(--v-ease-emphasized),
    box-shadow var(--v-duration-normal) var(--v-ease-emphasized);
}

.v-project-card:hover {
  border-color: var(--v-surface-border-strong);
  background: color-mix(in srgb, var(--v-surface-panel) 97%, white);
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.28);
}

.v-project-card .v-project-cover img {
  transition: transform var(--v-duration-slow) var(--v-ease-emphasized);
}

.v-project-card:hover .v-project-cover img {
  transform: scale(1.03);
}

.v-project-card:focus-visible,
.v-project-list-item:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px var(--v-accent-muted);
}

.v-project-card:focus-visible {
  border-color: var(--v-border-focus);
}

.v-project-card.is-opening {
  opacity: 0.88;
  pointer-events: none;
}

.v-project-thumb {
  position: relative;
  aspect-ratio: 16 / 9;
  border-radius: var(--v-radius-lg) var(--v-radius-lg) 0 0;
  overflow: hidden;
  background: var(--v-surface-panel-soft);
}

.v-project-thumb .v-project-cover,
.v-project-list-thumb .v-project-cover {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  z-index: 1;
}

.v-project-thumb .v-project-cover.is-failed,
.v-project-list-thumb .v-project-cover.is-failed { display: none; }

/* Soft inner vignette to anchor the status pill regardless of image content */
.v-project-thumb::after {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.025);
  z-index: 2;
}

.v-project-thumb-blank {
  --v-identity-color: var(--v-accent);
  position: absolute;
  inset: 0;
  z-index: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--v-identity-color) 8%, var(--v-surface-panel-soft));
  color: color-mix(in srgb, var(--v-identity-color) 38%, var(--v-text-muted));
}

.v-project-thumb-blank::before {
  content: "";
  position: absolute;
  inset: 0 0 auto;
  height: 1px;
  background: color-mix(in srgb, var(--v-identity-color) 35%, transparent);
  opacity: 1;
  pointer-events: none;
}

.v-project-thumb-initials {
  position: relative;
  font-family: var(--v-font);
  font-size: 28px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: inherit;
}

/* Storage capability stays left; workflow status stays right. */
.v-project-capability-badge {
  position: absolute;
  top: 8px;
  bottom: auto;
  left: 8px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: var(--v-space-1);
  min-height: 22px;
  height: 22px;
  padding: 0 7px;
  border: 1px solid color-mix(in srgb, var(--v-accent) 25%, rgba(255, 255, 255, 0.12));
  border-radius: var(--v-radius-full);
  color: color-mix(in srgb, var(--v-accent) 86%, white);
  background: rgba(11, 13, 13, 0.9);
  font-size: var(--v-text-2xs);
  font-weight: 600;
  line-height: 1.5;
}

.v-project-readonly-badge .icon,
.v-project-readonly-info { width: 11px; height: 11px; }
.v-project-readonly-badge__info,
.v-project-readonly-info { opacity: 0.72; }



.v-project-status-inline.is-readonly {
  color: var(--v-accent);
  border-color: color-mix(in srgb, var(--v-accent) 24%, var(--v-control-border));
}

.v-project-status-inline.is-readonly .icon {
  width: 11px;
  height: 11px;
}

.v-project-status-dot {
  width: 6px;
  height: 6px;
  border-radius: var(--v-radius-full);
  background: var(--v-status-draft);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-draft) 22%, transparent);
}

.v-project-status-inline.is-active .v-project-status-dot { background: var(--v-status-active); box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-active) 24%, transparent); }
.v-project-status-inline.is-review .v-project-status-dot { background: var(--v-status-review); box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-review) 24%, transparent); }
.v-project-status-inline.is-done .v-project-status-dot { background: var(--v-status-done); box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-done) 24%, transparent); }
.v-project-status-inline.is-hold .v-project-status-dot { background: var(--v-status-hold); box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-hold) 24%, transparent); }
.v-project-status-inline.is-draft .v-project-status-dot { background: var(--v-status-draft); box-shadow: 0 0 0 2px color-mix(in srgb, var(--v-status-draft) 20%, transparent); }

.v-project-status-inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--v-font);
  font-size: var(--v-text-xs);
  font-weight: 600;
  color: var(--v-text-secondary);
}

/* ─── Project body (title + meta) ─────────────────────────────────────────── */

.v-project-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  gap: 5px;
  padding: 13px 14px 12px;
  min-width: 0;
}

/* Status and the card menu share one quiet row at the bottom. */
.v-project-footer {
  display: flex;
  align-items: center;
  min-height: 28px;
  margin-top: auto;
  padding: 7px 34px 0 0;
}

.v-project-title {
  font-family: var(--v-font);
  font-size: var(--v-text-lg);
  font-weight: 650;
  line-height: 1.3;
  letter-spacing: 0;
  color: var(--v-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.v-project-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px 7px;
  font-family: var(--v-font);
  font-size: var(--v-text-sm);
  color: var(--v-text-dim);
  font-variant-numeric: tabular-nums;
  min-width: 0;
}

.v-project-meta-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
  min-width: 0;
}

.v-project-meta-item svg {
  width: 12px;
  height: 12px;
  flex-shrink: 0;
  opacity: 0.48;
}

.v-project-meta-item.is-overdue,
.v-project-list-due .is-overdue,
.v-project-list-meta-mobile .is-overdue {
  color: var(--v-danger);
  font-weight: 600;
}

.v-project-meta-item.is-due-soon,
.v-project-list-due .is-due-soon,
.v-project-list-meta-mobile .is-due-soon {
  color: var(--v-status-review-text);
}

.v-project-meta-item.is-updated {
  color: var(--v-text-muted);
}

.v-project-meta-sep {
  opacity: 0.4;
}

/* ─── Projects Grid ───────────────────────────────────────────────────────── */

.v-projects-grid {
  position: relative;
  display: grid;
  isolation: isolate;
  grid-template-columns: repeat(auto-fill, minmax(272px, 1fr));
  gap: 16px;
}

/* Project card menu positioning */
.v-project-card .project-menu {
  position: relative;
}

.project-card-menu-dropdown {
  min-width: 210px;
}

.project-card-menu-dropdown-list {
  top: 36px;
}

.v-project-card .v-project-menu {
  position: absolute;
  right: 10px;
  bottom: 12px;
  z-index: 3;
  opacity: 0.6;
  transition: opacity var(--v-duration-fast) var(--v-ease-emphasized);
}

.v-project-card:hover .v-project-menu,
.v-project-card:focus-within .v-project-menu,
.v-project-card .v-project-menu.is-open {
  opacity: 1;
}

@media (hover: hover) {
  .v-project-card:not(:hover, :focus-within, .has-open-menu) .v-project-menu {
    opacity: 0;
  }
}

.v-project-card.has-open-menu {
  z-index: 40;
  overflow: visible;
  content-visibility: visible;
}

/* ─── Projects List View ──────────────────────────────────────────────────── */

.v-projects-list-view {
  display: flex;
  flex-direction: column;
  margin: 24px 24px 44px;
  border: 1px solid var(--v-surface-border-soft);
  border-radius: var(--v-radius-lg);
  background: color-mix(in srgb, var(--v-surface-panel) 72%, transparent);
  overflow: visible;
}

.v-project-list-header {
  display: grid;
  grid-template-columns: 68px minmax(0, 1fr) 76px 126px 126px 118px 36px;
  gap: 14px;
  align-items: center;
  min-height: 36px;
  padding: 0 10px;
  border-bottom: 1px solid var(--v-surface-border-soft);
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  font-weight: 600;
  letter-spacing: 0;
  text-transform: none;
  background: var(--v-surface-panel-soft);
  border-radius: var(--v-radius-lg) var(--v-radius-lg) 0 0;
}

.v-project-list-header > * { grid-row: 1; }
.v-list-col-project { grid-column: 2; }
.v-list-col-status { grid-column: 4; }
.v-list-col-shots { grid-column: 3; }
.v-list-col-due { grid-column: 5; }
.v-list-col-updated { grid-column: 6; }
.v-list-col-actions { grid-column: 7; }

.v-projects-list-body {
  display: flex;
  flex-direction: column;
}

.v-project-list-item {
  display: grid;
  grid-template-columns: 68px minmax(0, 1fr) 76px 126px 126px 118px 36px;
  gap: 14px;
  align-items: center;
  min-height: 58px;
  padding: 8px 10px;
  background: transparent;
  cursor: pointer;
  transition: background var(--v-duration-fast) var(--v-ease-emphasized);
  position: relative;
}

.v-project-list-item + .v-project-list-item {
  border-top: 1px solid var(--v-surface-border-soft);
}

.v-project-list-item:hover {
  background: var(--v-surface-tint-hover);
}

.v-project-list-item.is-opening {
  background: var(--v-surface-inline);
  pointer-events: none;
  opacity: 0.88;
}

.v-project-list-thumb {
  position: relative;
  width: 68px;
  height: 38px;
  border-radius: var(--v-radius-sm);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--v-text) 8%, transparent);
  overflow: hidden;
  background: var(--v-surface-panel-soft);
  flex-shrink: 0;
}

.v-project-thumb-blank-sm .v-project-thumb-initials {
  font-size: var(--v-text-md);
}

.v-project-list-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.v-project-list-title {
  font-family: var(--v-font);
  font-size: var(--v-text-md);
  font-weight: 650;
  letter-spacing: 0;
  color: var(--v-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* On desktop, a row with no warnings keeps its title centred. */
@media (min-width: 769px) {
  .v-project-list-subtitle:not(.has-desktop-subtitle) {
    display: none;
  }
}

.v-project-list-subtitle {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--v-text-xs);
  color: var(--v-text-secondary);
}

.v-project-list-item .v-project-status-control.v-project-status-mobile {
  display: none;
}

.v-project-capability-inline {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--v-text-secondary);
  white-space: nowrap;
}

.v-project-capability-inline .icon {
  width: 11px;
  height: 11px;
}

.v-project-capability-inline.is-warning {
  color: var(--v-status-hold);
}

.v-project-list-shots {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--v-font);
  font-size: var(--v-text-sm);
  color: var(--v-text-secondary);
  font-variant-numeric: tabular-nums;
}

.v-project-list-shots-value {
  color: var(--v-text);
  font-weight: 500;
}

.v-project-list-status {
  display: flex;
  align-items: center;
  min-width: 0;
}

.v-project-list-due {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--v-font);
  font-size: var(--v-text-sm);
  color: var(--v-text-secondary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.v-project-list-updated {
  color: var(--v-text-secondary);
  font-size: var(--v-text-sm);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.v-project-list-due-empty {
  color: var(--v-text-muted);
  font-style: normal;
}

.v-project-list-item .project-card-actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  opacity: 0.58;
  transition: opacity var(--v-duration-fast) var(--v-ease-emphasized);
}

.v-project-list-item:hover .project-card-actions,
.v-project-list-item:focus-within .project-card-actions,
.v-project-list-item.has-open-menu .project-card-actions {
  opacity: 1;
}

.v-project-list-item .project-menu {
  position: relative;
}

.v-project-list-item.has-open-menu {
  z-index: 20;
  overflow: visible;
}

/* Hide the mobile-only inline subtitle row on desktop */
.v-project-list-meta-mobile { display: none; }

@media (max-width: 1200px) and (min-width: 769px) {
  .v-project-list-header,
  .v-project-list-item {
    grid-template-columns: 60px minmax(0, 1fr) 66px 118px 114px 36px;
    gap: 12px;
  }

  .v-project-list-thumb {
    width: 60px;
    height: 38px;
  }

  .v-list-col-project { grid-column: 2; }
  .v-list-col-shots { grid-column: 3; }
  .v-list-col-status { grid-column: 4; }
  .v-list-col-due { grid-column: 5; }
  .v-list-col-actions { grid-column: 6; }
  .v-list-col-updated,
  .v-project-list-updated { display: none; }
}

/* ─── Mobile Responsive ───────────────────────────────────────────────────── */

@media (max-width: 768px) {
  /* Page Header */
  .projects-list .v-page-header {
    flex-wrap: wrap;
    padding: var(--v-space-3) var(--v-space-4);
    gap: var(--v-space-3);
  }

  .projects-list .v-page-title {
    font-size: var(--v-text-lg);
  }

  .projects-list .v-page-actions {
    width: 100%;
    margin-top: 0;
    justify-content: space-between;
  }

  /* Touch targets */
  .projects-list .v-btn {
    min-height: 44px;
    padding: var(--v-space-3) var(--v-space-4);
  }

  .projects-list .v-btn-icon {
    min-width: 44px;
    min-height: 44px;
  }

  .v-project-list-item .project-card-actions {
    opacity: 1;
  }

  .projects-list .v-btn-sm {
    min-height: 36px;
  }

  .projects-list .v-dropdown-item {
    min-height: 44px;
  }

  .v-project-list-item .v-project-status-control.v-project-status-mobile {
    display: inline-flex;
  }
}

/* ── Projects List View — collapses to rich card-rows at narrow widths ── */

@media (max-width: 768px) {
  .v-projects-list-view {
    margin: 16px 14px 28px;
    border-radius: var(--v-radius-lg);
  }

  .v-project-list-header { display: none; }

  .v-project-list-item {
    grid-template-columns: 52px minmax(0, 1fr) auto;
    grid-template-rows: auto auto;
    grid-template-areas:
      "thumb main actions"
      "thumb subtitle actions";
    column-gap: var(--v-space-3);
    row-gap: 2px;
    padding: 12px 14px;
    align-items: center;
  }

  .v-project-list-item + .v-project-list-item {
    box-shadow: 0 -1px 0 var(--v-border);
  }

  .v-project-list-thumb {
    grid-area: thumb;
    width: 52px;
    height: 52px;
    border-radius: var(--v-radius-md);
  }

  .v-project-list-main {
    grid-area: main;
  }

  .v-project-list-main .v-project-list-subtitle {
    grid-area: subtitle;
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  .v-project-list-meta-mobile {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--v-text-secondary);
  }

  .v-project-list-title {
    font-size: var(--v-text-md);
    line-height: 1.2;
  }

  /* Hide redundant columns on mobile — info is in the subtitle row */
  .v-project-list-shots,
  .v-project-list-status,
  .v-project-list-due,
  .v-project-list-updated { display: none; }

  .v-project-list-item .project-card-actions {
    grid-area: actions;
    align-self: center;
  }

  .v-project-list-item .v-dropdown {
    z-index: 9990;
  }
}

@media (max-width: 640px) {
  .v-projects-grid,
  .project-group,
  .v-projects-list-view {
    overflow: visible;
  }

  /* 2-column portrait grid on mobile */
  .v-projects-grid {
    grid-template-columns: repeat(2, 1fr);
    gap: var(--v-space-3);
  }

  .v-project-card { border-radius: var(--v-radius-lg); }
  .v-project-card .v-project-thumb {
    border-radius: var(--v-radius-lg) var(--v-radius-lg) 0 0;
    aspect-ratio: 4 / 3;
  }
  .v-project-body {
    padding: 10px 10px 10px;
    gap: 3px;
  }
  .v-project-footer {
    padding-top: 6px;
  }
  .v-project-title { font-size: var(--v-text-base); }
  .v-project-meta {
    font-size: var(--v-text-xs);
    gap: 3px 5px;
  }
  .v-project-meta-word { display: none; }

  .v-project-card .v-project-menu {
    right: 4px;
    bottom: 8px;
  }

  .v-project-card.has-open-menu {
    overflow: visible;
    z-index: 50;
  }

  .v-project-card .v-dropdown {
    z-index: 9990;
  }

  .projects-list {
    padding: 0;
  }
}

/* ═══════════════════════════════════════════════════════════════════════════
   END DESIGN SYSTEM v1.0
   ═══════════════════════════════════════════════════════════════════════════ */

@media (max-width: 768px) {
  .projects-list { padding: 0; }
}

.v-page-header.project-browser-header {
  --project-control-size: 34px;
  align-items: center;
  justify-content: space-between;
  gap: var(--v-space-5);
  min-height: 84px;
  padding: 18px 24px;
  border-bottom: 1px solid var(--v-divider);
}

.project-browser-heading {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.project-browser-heading .v-page-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -0.01em;
}

.project-browser-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  line-height: 1.4;
  font-variant-numeric: tabular-nums;
}

.project-browser-summary__divider {
  width: 1px;
  height: 11px;
  background: var(--v-surface-border-strong);
}

.project-browser-summary__active {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--v-text-secondary);
}

.project-browser-summary__active .v-project-status-dot {
  width: 6px;
  height: 6px;
  background: var(--v-status-active);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--v-status-active) 18%, transparent);
}

.project-browser-actions {
  flex: 0 0 auto;
  flex-wrap: nowrap;
  align-items: center;
  gap: var(--v-space-2);
}

.project-browser-actions .v-btn {
  height: var(--project-control-size);
  min-height: 0;
}

/* Same segmented control as the sidebar view switch. */
.project-view-toggle {
  display: inline-grid;
  grid-auto-flow: column;
  gap: 2px;
  height: var(--project-control-size);
  padding: 2px;
  border: 1px solid var(--v-control-border);
  border-radius: var(--v-radius-md);
  background: var(--v-surface-inset);
  box-shadow: var(--v-surface-shadow-inset);
}

.project-view-toggle button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-width: 0;
  padding: 0 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--v-text-dim);
  font: inherit;
  font-size: var(--v-text-sm);
  font-weight: 600;
  cursor: pointer;
  transition:
    color var(--v-duration-fast) var(--v-ease-soft),
    background var(--v-duration-fast) var(--v-ease-soft),
    box-shadow var(--v-duration-fast) var(--v-ease-soft);
}

.project-view-toggle button:hover {
  color: var(--v-text);
}

.project-view-toggle button[aria-pressed="true"] {
  background: var(--v-surface-inline-strong);
  color: var(--v-text);
  box-shadow:
    inset 0 0 0 1px color-mix(in srgb, var(--v-text) 7%, transparent),
    0 1px 2px rgba(0, 0, 0, 0.24);
}

.project-view-toggle button:focus-visible {
  outline: 2px solid var(--v-border-focus);
  outline-offset: -2px;
}

.project-view-toggle .icon,
.project-sort-trigger .icon {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}

.project-sort-trigger {
  gap: 7px;
  padding: 0 10px 0 11px;
  font-weight: 600;
}

.project-sort-icon {
  color: var(--v-text-dim);
}

.project-sort-chevron {
  margin-left: 1px;
  color: var(--v-text-muted);
  transition: transform var(--v-duration-fast) var(--v-ease-soft);
}

.project-sort-trigger[aria-expanded="true"] .project-sort-chevron {
  transform: rotate(180deg);
}

/* A small dot tells the user that a filter hides some projects. */
.project-sort-filter-dot {
  width: 6px;
  height: 6px;
  border-radius: var(--v-radius-full);
  background: var(--v-accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--v-accent) 18%, transparent);
}

.project-sort-trigger.is-filtered .project-sort-icon {
  color: var(--v-accent);
}

.project-browser-header .v-btn-primary {
  padding: 0 14px 0 12px;
}

.project-sort-label-compact {
  display: none;
}

.projects-sort-dropdown {
  padding-block: 7px;
}

.project-sort-option {
  justify-content: space-between;
}

.project-sort-check {
  width: 14px;
  height: 14px;
  color: var(--v-accent);
}

@media (max-width: 768px) {
  .v-page-header.project-browser-header {
    --project-control-size: 40px;
    align-items: stretch;
    flex-direction: column;
    gap: var(--v-space-3);
    min-height: 0;
    padding: 14px 14px 12px;
  }

  .project-browser-heading .v-page-title {
    font-size: 20px;
  }

  .project-browser-summary {
    font-size: var(--v-text-xs);
  }

  .project-browser-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
    gap: var(--v-space-2);
  }

  /* Icons carry the meaning; labels stay in the accessible name. */
  .project-view-toggle__label {
    display: none;
  }

  .project-view-toggle button {
    width: 40px;
    padding: 0;
  }

  .project-view-toggle .icon {
    width: 16px;
    height: 16px;
  }

  .project-sort-label {
    display: none;
  }

  .project-sort-label-compact {
    display: inline;
  }

  .projects-sort-dropdown .v-dropdown-item {
    min-height: 44px;
  }

  .project-browser-header .v-btn-primary {
    flex: 1 1 0;
    min-width: 0;
  }

  .project-groups {
    gap: var(--v-space-6);
    padding: 16px 14px 28px;
  }

  .project-group {
    gap: 10px;
  }

  .v-projects-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  .v-project-card {
    border-radius: var(--v-radius-md);
  }

  .v-project-card .v-project-thumb {
    aspect-ratio: 4 / 3;
    border-radius: var(--v-radius-md) var(--v-radius-md) 0 0;
  }

  .v-project-body {
    min-height: 86px;
    padding: 10px 38px 11px 10px;
  }

  .v-project-card .v-project-menu {
    right: 5px;
    bottom: 6px;
    opacity: 1;
  }

  .v-projects-list-view {
    margin: 16px 14px 28px;
    border-radius: 0;
  }
}

@media (max-width: 420px) {
  .v-project-card .v-project-meta-sep {
    display: none;
  }

  .v-project-title {
    font-size: var(--v-text-sm);
  }

  .v-project-meta {
    font-size: var(--v-text-2xs);
  }
}

@media (prefers-reduced-motion: reduce) {
  .v-project-card .v-project-cover img {
    transition: none;
  }

  .v-project-card:hover .v-project-cover img {
    transform: none;
  }
}
</style>
