<template>
      <!-- Projects List -->
      <div class="projects-list">
        <ProjectBrowserHeader
          title="Projects"
          :view-mode="projectsListView ? 'list' : 'grid'"
          @set-view="setProjectsListView($event === 'list')"
        >
          <template #summary>
            <span>{{ projectCountLabel }}</span>
            <span class="project-browser-summary__divider" aria-hidden="true"></span>
            <span class="project-browser-summary__active">
              <span class="v-project-status-dot"></span>
              {{ activeProjectCount }} active
            </span>
          </template>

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
        </ProjectBrowserHeader>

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

            <div class="v-projects-grid">
              <ProjectBrowserItem
                v-for="p in section.projects"
                :key="p.id"
                :item="p"
                :label="`Open project ${p.title}`"
                :thumbnail="getProjectThumbnailUrl(p.id, p.thumbnail_path)"
                :opening="openingProjectId === p.id"
                :menu-open="projectMenuOpen === p.id"
                :has-menu="canShareProjectItem(p) || canDeleteProjectItem(p) || canOpenProjectSettingsItem(p)"
                @open="openProject(p.id)"
                @toggle-menu="toggleProjectMenu(p.id)"
                @close-menu="resetProjectMenu()"
              >
                <template #badge>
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
                </template>
                <template #meta>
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
                </template>
                <template #footer>
                  <ProjectStatusControl :project="p" :editable="canOpenProjectSettingsItem(p)" />
                </template>
                <template #menu>
                  <VMenuActionList :actions="projectMenuActions(p)" />
                </template>
              </ProjectBrowserItem>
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
            <ProjectBrowserItem
              v-for="p in sortedProjects"
              list
              :key="p.id"
              :item="p"
              :label="`Open project ${p.title}`"
              :thumbnail="getProjectThumbnailUrl(p.id, p.thumbnail_path)"
              :opening="openingProjectId === p.id"
              :menu-open="projectMenuOpen === p.id"
              :has-menu="canShareProjectItem(p) || canDeleteProjectItem(p) || canOpenProjectSettingsItem(p)"
              @open="openProject(p.id)"
              @toggle-menu="toggleProjectMenu(p.id)"
              @close-menu="resetProjectMenu()"
            >
              <template #subtitle>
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
              </template>
              <template #columns>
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
              </template>
              <template #menu>
                <VMenuActionList :actions="projectMenuActions(p)" />
              </template>
            </ProjectBrowserItem>
          </div>
        </div>
      </div>
</template>

<script setup>
import { computed } from 'vue'
import ProjectStatusControl from '../components/projects/ProjectStatusControl.vue'
import ProjectBrowserHeader from '../components/projects/ProjectBrowserHeader.vue'
import ProjectBrowserItem from '../components/projects/ProjectBrowserItem.vue'
import { VMenu, VMenuActionList } from '../components/primitives'
import { canonicalProjectStatus, projectStatusLabel, useProjectSettingsStore } from '../ownership/projectSettings'
import { useProjectTrackerSelectionStore } from '../ownership/projectTrackerSelection'
import { useProjectWorkspaceStore } from '../ownership/projectWorkspace'
import { useSessionAuthStore } from '../ownership/sessionAuth'
import { useViewerStore } from '../ownership/viewer'
import { formatDateMMDDYYYY as formatDate } from '../utils/formatters'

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
</script>
