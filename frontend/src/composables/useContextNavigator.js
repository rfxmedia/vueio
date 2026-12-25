import { computed, inject, onBeforeUnmount, provide, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { buildShareCredentialQuery } from '../lib/api'
import { useAppChromeStore } from '../ownership/appChrome'
import { useFileBrowserStore } from '../ownership/fileBrowser'
import { useProjectTrackerSelectionStore } from '../ownership/projectTrackerSelection'
import { canonicalProjectStatus, projectStatusLabel } from '../ownership/projectSettings'
import { useProjectWorkspaceStore } from '../ownership/projectWorkspace'
import { useSessionAuthStore } from '../ownership/sessionAuth'
import { useShareAccessContext } from '../ownership/shareAccessContext'
import { useTrackerStore } from '../ownership/tracker'
import { useViewerStore } from '../ownership/viewer'
import { getMediaKind } from '../lib/mediaEntity'
import { fileTypeVisual, isFileBrowserEntry } from '../utils/fileBrowserItems'
import { isRestrictedProjectMember } from '../utils/accountAccess'
import {
  readWorkspacePayload,
  requestWorkspacePayload,
  workspaceCacheKey,
  writeWorkspacePayload,
} from '../lib/workspacePayloadCache'

const NAVIGATOR_OPEN_STORAGE_KEY = 'vueio.navigator.open'
const NAVIGATOR_GROUPS_STORAGE_KEY = 'vueio.navigator.collapsedGroups'
const NAVIGATOR_WIDTH_STORAGE_KEY = 'vueio.navigator.width'

export const NAVIGATOR_DEFAULT_WIDTH = 236
export const NAVIGATOR_MIN_WIDTH = 196
export const NAVIGATOR_MAX_WIDTH = 420

const PROJECT_STATUS_GROUPS = [
  { status: 'in_progress' },
  { status: 'waiting_review' },
  { status: 'edits_requested' },
  { status: 'not_started' },
  { status: 'done', defaultOpen: false },
]

function readStoredOpen() {
  try {
    return globalThis.localStorage?.getItem(NAVIGATOR_OPEN_STORAGE_KEY) !== '0'
  } catch {
    return true
  }
}

function readCollapsedGroups() {
  try {
    const raw = globalThis.localStorage?.getItem(NAVIGATOR_GROUPS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter((key) => typeof key === 'string') : []
  } catch {
    return []
  }
}

export function clampNavigatorWidth(value) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return NAVIGATOR_DEFAULT_WIDTH
  return Math.round(Math.min(NAVIGATOR_MAX_WIDTH, Math.max(NAVIGATOR_MIN_WIDTH, numeric)))
}

function readStoredWidth() {
  try {
    const stored = globalThis.localStorage?.getItem(NAVIGATOR_WIDTH_STORAGE_KEY)
    return stored === null ? NAVIGATOR_DEFAULT_WIDTH : clampNavigatorWidth(stored)
  } catch {
    return NAVIGATOR_DEFAULT_WIDTH
  }
}

// Shared across every mount point so the rail and the mobile drawer agree.
const pinnedOpen = ref(readStoredOpen())
// On narrow desktop screens the navigator floats over the page, starts closed and
// closes after each choice, so the page keeps its full width.
const floatingQuery = globalThis.matchMedia?.('(max-width: 1099px)')
const navigatorFloating = ref(Boolean(floatingQuery?.matches))
const floatingOpen = ref(false)
floatingQuery?.addEventListener?.('change', (event) => {
  navigatorFloating.value = event.matches
  floatingOpen.value = false
})
const navigatorOpen = computed(() => (navigatorFloating.value ? floatingOpen.value : pinnedOpen.value))
const navigatorWidth = ref(readStoredWidth())
const navigatorThumbnails = ref((() => {
  try { return globalThis.localStorage?.getItem('vueio.navigator.thumbnails') !== '0' }
  catch { return true }
})())
const collapsedGroups = reactive(new Set(readCollapsedGroups()))

function persistOpen(value) {
  try {
    globalThis.localStorage?.setItem(NAVIGATOR_OPEN_STORAGE_KEY, value ? '1' : '0')
  } catch {
    // Preference persistence is best effort.
  }
}

function persistCollapsedGroups() {
  try {
    globalThis.localStorage?.setItem(NAVIGATOR_GROUPS_STORAGE_KEY, JSON.stringify([...collapsedGroups]))
  } catch {
    // Preference persistence is best effort.
  }
}

function persistWidth(value) {
  try {
    globalThis.localStorage?.setItem(NAVIGATOR_WIDTH_STORAGE_KEY, String(value))
  } catch {
    // Preference persistence is best effort.
  }
}

// Mirrors the status palette the project list already uses.
export function projectStatusVariant(status) {
  if (status === 'in_progress') return 'active'
  if (status === 'waiting_review') return 'review'
  if (status === 'edits_requested') return 'hold'
  if (status === 'done' || status === 'completed') return 'done'
  return 'draft'
}

export function buildProjectNavigatorGroups(projects, openProject, thumbnailFor = () => '') {
  const buckets = new Map()
  for (const project of projects || []) {
    const status = canonicalProjectStatus(project.status)
    if (!buckets.has(status)) buckets.set(status, [])
    buckets.get(status).push({
      key: `project:${project.id}`,
      label: project.title,
      thumbnail: thumbnailFor(project),
      statusVariant: projectStatusVariant(status),
      tone: 'default',
      active: false,
      run: () => openProject(project.id),
    })
  }

  const knownStatuses = new Set(PROJECT_STATUS_GROUPS.map((group) => group.status))
  const groups = PROJECT_STATUS_GROUPS
    .filter((group) => buckets.has(group.status))
    .map((group) => ({
      key: `projects:${group.status}`,
      label: projectStatusLabel(group.status),
      tone: 'default',
      statusVariant: projectStatusVariant(group.status),
      defaultOpen: group.defaultOpen !== false,
      items: buckets.get(group.status),
    }))

  const extraStatuses = [...buckets.keys()]
    .filter((status) => !knownStatuses.has(status))
    .sort()
  for (const status of extraStatuses) {
    groups.push({
      key: `projects:${status}`,
      label: projectStatusLabel(status),
      tone: 'default',
      statusVariant: projectStatusVariant(status),
      defaultOpen: true,
      items: buckets.get(status),
    })
  }
  return groups
}

function fileIcon(item) {
  const kind = getMediaKind(item)
  if (kind === 'image') return '#icon-image'
  if (kind === 'video') return '#icon-video'
  if (kind === 'pdf') return '#icon-pdf'
  return '#icon-file'
}

export function toNavigatorNode(item) {
  const isFolder = item.type === 'folder'
  return {
    path: item.path,
    name: item.name,
    type: isFolder ? 'folder' : 'file',
    count: isFolder ? (Number.isFinite(item.item_count) ? item.item_count : item.file_count) : undefined,
    meta: isFolder ? '' : String(item.extension || '').toUpperCase(),
    icon: isFolder ? '#icon-folder' : fileIcon(item),
    fileVisual: fileTypeVisual(item),
    isWorkspace: Boolean(item.is_workspace),
    item,
  }
}

function countLabel(value) {
  if (!Number.isFinite(value) || value < 0) return ''
  return String(value)
}

const contextNavigatorKey = Symbol('vueio.contextNavigator')

function createContextNavigator() {
  const route = useRoute()
  const router = useRouter()
  const { activeModule, goToProjects, goToReviews } = useAppChromeStore()
  const { currentUser } = useSessionAuthStore()
  const { shareMode } = useShareAccessContext()
  const { currentProject, currentTracker, currentPage } = useProjectTrackerSelectionStore()
  const {
    projectPath,
    artistWorkspaceRoot,
    projectPageItems,
    projectSandboxItems,
    projectTrackerItems,
    sortedProjects,
    openPage,
    openSandbox,
    openTracker,
    openProject,
    openFileFromProject,
    navigateProjectFolder,
    currentProjectHeaderThumbnailUrl,
  } = useProjectWorkspaceStore()
  const { currentPath, handleClick, navigateTo, goToFiles } = useFileBrowserStore().browser
  const trackerStore = useTrackerStore()
  const { getProjectThumbnailUrl, getProjectFileThumbnailUrl, getThumbnailUrl } = useViewerStore().media.core

  function navigatorFileThumbnail(item) {
    if (!item || !['image', 'video'].includes(getMediaKind(item))) return ''
    return currentProject.value ? getProjectFileThumbnailUrl(item) : getThumbnailUrl(item)
  }

  async function loadProjectItems(path, { force = false, signal } = {}) {
    const projectId = currentProject.value?.id
    if (!projectId || signal?.aborted) return []
    const cacheKey = workspaceCacheKey('contents', currentUser.value?.id || 'session', projectId, path || '')
    const cached = force ? null : readWorkspacePayload(cacheKey)
    const toItems = snapshot => (snapshot?.items || [])
      .filter(isFileBrowserEntry)
      .map(toNavigatorNode)
    const query = buildShareCredentialQuery({ path: path || '', include_counts: true })
    const request = requestWorkspacePayload(cacheKey, async () => {
      // The main folder view can share this request. A tree closing must not
      // abort its load; the tree ignores replies after its own scope changes.
      const { data } = await api.get(`/api/projects/${projectId}/contents${query}`)
      const snapshot = {
        items: data?.items || [],
        projectId,
        path: path || '',
        breadcrumbs: data?.breadcrumbs || [],
        folderContext: data?.folder_context || {},
      }
      writeWorkspacePayload(cacheKey, snapshot)
      return snapshot
    })
    if (cached) {
      void request.catch(() => {})
      return toItems(cached)
    }
    const snapshot = await request
    if (!snapshot) throw new Error('Folder request did not complete')
    return toItems(snapshot)
  }

  async function loadStorageItems(path, { signal } = {}) {
    if (signal?.aborted) return []
    const query = buildShareCredentialQuery({ path: path || '', include_counts: true })
    const { data } = await requestWorkspacePayload(
      workspaceCacheKey('files', currentUser.value?.id || 'session', path || ''),
      () => api.get(`/api/files${query}`),
    )
    return (data?.items || [])
      .filter(isFileBrowserEntry)
      .map(toNavigatorNode)
  }

  function shotRef(shot) {
    return shot?.id || shot?._originalId || shot?.shot_id || ''
  }

  function trackerRef(tracker) {
    return tracker?.id || tracker?.slug || tracker?.path || tracker?.name || ''
  }

  function shotIcon(shot) {
    const versions = shot?.versions || []
    const latest = versions.at(-1)
    const kind = getMediaKind(latest || {})
    if (kind === 'image') return '#icon-image'
    if (kind === 'pdf') return '#icon-pdf'
    return '#icon-video'
  }

  async function openTrackerShot(tracker, shot) {
    await openTracker(trackerRef(tracker))
    const selected = (currentTracker.value?.shots || []).find((item) => (
      shotRef(item) === shotRef(shot) || item?.shot_id === shot?.shot_id
    ))
    if (selected) trackerStore.openShotVideo(selected)
  }

  function toShotNavigatorItem(tracker, shot) {
    return {
      key: `shot:${trackerRef(tracker)}:${shotRef(shot)}`,
      label: shot.shot_id || shot.name || 'Untitled shot',
      meta: countLabel(shot.versions?.length),
      icon: shotIcon(shot),
      thumbnail: trackerStore.getShotThumbnailUrl(shot),
      tone: 'accent',
      active: trackerStore.currentTrackerViewerShot?.value && (
        shotRef(trackerStore.currentTrackerViewerShot.value) === shotRef(shot)
      ),
      run: () => openTrackerShot(tracker, shot),
    }
  }

  async function loadTrackerShots(tracker) {
    const projectId = currentProject.value?.id
    if (!projectId) return { items: [], archived: [] }
    const ref = trackerRef(tracker)
    const cacheKey = workspaceCacheKey('tracker', currentUser.value?.id || 'session', projectId, ref)
    const cached = readWorkspacePayload(cacheKey)
    const request = requestWorkspacePayload(cacheKey, async () => {
      const { data } = await api.get(
        `/api/projects/${encodeURIComponent(projectId)}/trackers/${encodeURIComponent(ref)}`,
      )
      const refs = new Set([ref, data?.id, data?.slug, data?.name].filter(Boolean))
      for (const alias of refs) {
        writeWorkspacePayload(
          workspaceCacheKey('tracker', currentUser.value?.id || 'session', projectId, alias),
          data,
        )
      }
      return data
    })
    if (cached) void request.catch(() => {})
    const data = cached || await request
    const shots = data?.shots || []
    return {
      items: shots.filter((shot) => !shot?.archived_at).map((shot) => toShotNavigatorItem(tracker, shot)),
      archived: shots
        .filter((shot) => shot?.archived_at)
        .sort((left, right) => String(right.archived_at).localeCompare(String(left.archived_at)))
        .map((shot) => toShotNavigatorItem(tracker, shot)),
    }
  }

  const projectRootPath = computed(() => (
    isRestrictedProjectMember(currentUser.value) ? artistWorkspaceRoot.value || '' : ''
  ))

  const projectContext = computed(() => {
    const project = currentProject.value
    if (!project) return null

    const dashboards = (projectPageItems.value || []).map((item) => ({
      key: `page:${item.id || item.slug || item.path}`,
      label: item.title || item.name,
      meta: countLabel(item.block_count),
      icon: '#icon-layout',
      tone: 'page',
      active: Boolean(currentPage.value) && currentPage.value.type !== 'sandbox' && (
        currentPage.value.id === item.id
        || (item.slug && currentPage.value.slug === item.slug)
      ),
      run: () => openPage(item.slug || item.path || item.id),
    }))

    const sandboxes = (projectSandboxItems.value || []).map((item) => ({
      key: `sandbox:${item.id}`,
      label: item.name,
      description: item.description,
      meta: item.latest_version ? `v${item.latest_version}` : '',
      icon: '#icon-code',
      tone: 'sandbox',
      active: currentPage.value?.type === 'sandbox' && currentPage.value.id === item.id,
      run: () => openSandbox(item.slug || item.id),
    }))

    const trackers = (projectTrackerItems.value || []).map((item) => ({
      key: `tracker:${item.id || item.slug || item.path}`,
      label: item.name,
      description: item.description,
      meta: countLabel(item.shot_count),
      icon: '#icon-project',
      tone: 'accent',
      active: Boolean(currentTracker.value) && (
        currentTracker.value.id === item.id
        || (item.slug && currentTracker.value.slug === item.slug)
        || currentTracker.value.name === item.name
      ),
      loadChildren: () => loadTrackerShots(item),
      run: () => openTracker(item.id || item.slug || item.name),
    }))

    const groups = []
    if (dashboards.length) {
      groups.push({ key: 'dashboards', label: 'Dashboards', icon: '#icon-layout', tone: 'page', items: dashboards })
    }
    if (trackers.length) {
      groups.push({ key: 'trackers', label: 'Trackers', icon: '#icon-project', tone: 'accent', items: trackers })
    }
    if (sandboxes.length) {
      groups.push({ key: 'sandboxes', label: 'Sandboxes', icon: '#icon-code', tone: 'sandbox', items: sandboxes })
    }

    const rootPath = projectRootPath.value
    return {
      key: `project:${project.id}`,
      eyebrow: 'Project',
      title: project.title,
      icon: '#icon-project',
      thumbnail: currentProjectHeaderThumbnailUrl.value || '',
      scope: { run: () => navigateProjectFolder(rootPath) },
      back: { label: 'All projects', run: goToProjects },
      groups,
      tree: {
        label: 'Files',
        icon: '#icon-folder',
        rootLabel: 'Project files',
        rootPath,
        activePath: currentTracker.value || currentPage.value ? null : projectPath.value || rootPath,
        loadItems: loadProjectItems,
        openFolder: navigateProjectFolder,
        openFile: openFileFromProject,
        emptyLabel: 'No files or folders yet',
        dragScope: { projectId: project.id },
        watchScope: { userId: currentUser.value?.id, projectId: project.id },
      },
    }
  })

  const projectsContext = computed(() => {
    const groups = buildProjectNavigatorGroups(sortedProjects.value, openProject, project => getProjectThumbnailUrl(project.id, project.thumbnail_path))

    return {
      key: 'projects',
      eyebrow: 'Workspace',
      title: 'Projects',
      icon: '#icon-project',
      scope: { run: goToProjects },
      back: null,
      groups,
      tree: null,
      emptyLabel: 'No projects yet',
    }
  })

  const filesContext = computed(() => ({
    key: 'files',
    eyebrow: 'Storage',
    title: 'Files',
    icon: '#icon-folder',
    scope: { run: goToFiles },
    back: null,
    groups: [],
    tree: {
      label: 'Files',
      icon: '#icon-folder',
      rootLabel: 'All files',
      rootPath: '',
      activePath: currentPath.value || '',
      loadItems: loadStorageItems,
      openFolder: navigateTo,
      openFile: handleClick,
      emptyLabel: 'No files or folders here',
      watchScope: { userId: currentUser.value?.id },
    },
  }))

  const reviewsList = ref([])
  let reviewsAbort = null

  async function loadNavigatorReviews(force = false) {
    if (!currentUser.value || shareMode.value) return
    const cacheKey = workspaceCacheKey('reviews-nav', currentUser.value.id)
    const cached = force ? null : readWorkspacePayload(cacheKey)
    if (cached) reviewsList.value = cached
    reviewsAbort?.abort()
    const controller = new AbortController()
    reviewsAbort = controller
    try {
      const { data } = await api.get('/api/reviews', { params: { limit: 30 }, signal: controller.signal })
      if (controller.signal.aborted) return
      const list = Array.isArray(data?.reviews) ? data.reviews : []
      reviewsList.value = list
      writeWorkspacePayload(cacheKey, list)
    } catch {
      // Best-effort navigator population.
    }
  }

  function handleReviewsChanged() {
    if (activeModule.value === 'reviews') void loadNavigatorReviews(true)
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('vueio:reviews-changed', handleReviewsChanged)
    onBeforeUnmount(() => {
      window.removeEventListener('vueio:reviews-changed', handleReviewsChanged)
      reviewsAbort?.abort()
    })
  }
  watch([activeModule, () => currentUser.value?.id, () => route.params.reviewId], ([mod]) => {
    if (mod === 'reviews') void loadNavigatorReviews(false)
  }, { immediate: true })

  function reviewCoverThumbnail(entry) {
    const p = entry?.preview
    if (!p?.path || (!p.is_video && !p.is_image && !p.is_model)) return ''
    return getThumbnailUrl({
      ...p,
      _reviewBase: `/api/reviews/${entry.id}/versions/${p.version_id}`,
      _projectId: p.source_project_id || null,
    })
  }

  const reviewsContext = computed(() => {
    const activeId = String(route.params.reviewId || '')
    const items = (reviewsList.value || []).map((entry) => ({
      key: `review:${entry.id}`,
      label: entry.title,
      meta: entry.open_note_count
        ? `${entry.open_note_count} open`
        : countLabel(entry.item_count),
      icon: '#icon-video',
      thumbnail: reviewCoverThumbnail(entry),
      tone: 'accent',
      active: Boolean(activeId) && activeId === entry.id,
      run: () => router.push(`/reviews/${entry.id}`),
    }))
    const groups = items.length
      ? [{ key: 'reviews:active', label: 'Active reviews', icon: '#icon-video', tone: 'accent', items }]
      : []
    return {
      key: 'reviews',
      eyebrow: 'Private',
      title: 'Reviews',
      icon: '#icon-video',
      scope: { run: goToReviews },
      back: activeId ? { label: 'All reviews', run: goToReviews } : null,
      groups,
      tree: null,
      emptyLabel: 'No active reviews',
    }
  })

  const navigatorContext = computed(() => {
    if (!currentUser.value || shareMode.value) return null
    if (activeModule.value === 'projects') return currentProject.value ? projectContext.value : projectsContext.value
    if (activeModule.value === 'files') return filesContext.value
    if (activeModule.value === 'reviews') return reviewsContext.value
    return null
  })

  const hasNavigator = computed(() => Boolean(navigatorContext.value))

  function setNavigatorOpen(value) {
    if (navigatorFloating.value) {
      floatingOpen.value = Boolean(value)
      return
    }
    pinnedOpen.value = Boolean(value)
    persistOpen(pinnedOpen.value)
  }

  function toggleNavigator() {
    setNavigatorOpen(!navigatorOpen.value)
  }

  function setNavigatorWidth(value) {
    navigatorWidth.value = clampNavigatorWidth(value)
    persistWidth(navigatorWidth.value)
  }

  function resetNavigatorWidth() {
    setNavigatorWidth(NAVIGATOR_DEFAULT_WIDTH)
  }

  function isGroupOpen(key, defaultOpen = true) {
    return defaultOpen ? !collapsedGroups.has(key) : collapsedGroups.has(key)
  }

  function toggleGroup(key) {
    if (collapsedGroups.has(key)) collapsedGroups.delete(key)
    else collapsedGroups.add(key)
    persistCollapsedGroups()
  }

  return {
    navigatorThumbnails,
    navigatorFileThumbnail,
    toggleNavigatorThumbnails() {
      navigatorThumbnails.value = !navigatorThumbnails.value
      try { globalThis.localStorage?.setItem('vueio.navigator.thumbnails', navigatorThumbnails.value ? '1' : '0') }
      catch { /* Preference persistence is best effort. */ }
    },
    navigatorContext,
    hasNavigator,
    navigatorOpen,
    navigatorFloating,
    navigatorWidth,
    setNavigatorOpen,
    toggleNavigator,
    setNavigatorWidth,
    resetNavigatorWidth,
    isGroupOpen,
    toggleGroup,
  }
}

export function provideContextNavigator() {
  const navigator = createContextNavigator()
  provide(contextNavigatorKey, navigator)
  return navigator
}

export function useContextNavigator() {
  return inject(contextNavigatorKey, null) || createContextNavigator()
}
