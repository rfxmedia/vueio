import { ref, reactive, computed, onMounted, onScopeDispose, watch } from 'vue'
import api, { getApiErrorMessage } from '../lib/api'
import { getCanonicalMediaRefs, MODEL_EXTENSIONS, normalizeMediaEntity } from '../lib/mediaEntity'
import { normalizeProjectContentItems } from '../lib/projectContentItems'
import { notify } from '../utils/toasts'
import { formatVersionLabel } from '../utils/versionLabels'
import { hasAppAccess } from '../utils/accountAccess'
import { useFolderChanges } from './useFolderChanges'

const TRACKER_IMPORT_MEDIA_EXTS = new Set([
  ...MODEL_EXTENSIONS,
  'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'tiff', 'tif', 'heic', 'heif',
  'mp4', 'mov', 'avi', 'mkv', 'webm', 'm4v', 'mxf', 'r3d', 'braw', 'prores',
])

const PROJECT_PICKER_MODES = new Set(['shot-import', 'shot', 'bulk-version-update', 'comment-reference', 'extra-file'])
const PICKER_MEDIA_INFO_BATCH_SIZE = 16
const PICKER_MEDIA_INFO_BATCH_DELAY_MS = 40

function isTrackerImportMediaItem(item) {
  if (!item) return false
  if (item.type === 'image' || item.type === 'video') return true
  const ext = String(item.extension || item.name || '').split('.').pop()?.toLowerCase?.() || ''
  return TRACKER_IMPORT_MEDIA_EXTS.has(ext)
}

export function useFilePickerModal({
  canAddShots,
  canAddVersions,
  currentUser,
  currentProject,
  currentTracker,
  trackerShotsForDisplay,
  projectPath,
  getLatestShotFilePath,
  formatTimecode,
  refreshCurrentTrackerPreserveState,
  refreshProjectContents,
  onThumbnailSourcePicked,
  onDeliveryLogoSourcePicked,
  onPageResourcePicked,
}) {
  const showFilePicker = ref(false)
  const pickerPath = ref('')
  const pickerFiles = ref([])
  const pickerShot = ref(null)
  const pickerMode = ref('shot')
  const pickerSource = ref('nas')
  const pickerSelectedItems = ref([])
  const mediaQuickInfo = reactive({})
  const versionPickerFileSearch = ref('')
  const versionPickerTargetShotId = ref('')
  const versionPickerSelectedCandidatePath = ref('')
  const versionPickerNotes = ref('')
  const versionPickerVisibleCount = ref(36)
  const versionPickerApplyBusy = ref(false)
  const shotImportApplyBusy = ref(false)
  const projectLinkApplyBusy = ref(false)
  const commentReferenceLimit = ref(3)
  let commentReferenceApplyHandler = null
  let commentUploadHandler = null
  // Extras: choose one file to fill an extra, or several to add.
  const extraFileLimit = ref(20)
  let extraFileApplyHandler = null
  const versionPickerCurrentInfo = ref(null)
  const pendingPickerMediaInfoPaths = new Set()
  let versionPickerCurrentInfoToken = 0
  let pickerMediaInfoQueueRunning = false
  let pickerMediaInfoFlushTimer = null
  const loadedPickerFolder = ref(null)
  let pickerLoadToken = 0
  let pickerLoadController = null

  const currentTrackerRef = () => (
    currentTracker.value?.id || currentTracker.value?.slug || currentTracker.value?.name || ''
  )

  const isVersionPickerMode = computed(() => ['shot', 'bulk-version-update'].includes(pickerMode.value))
  const showTrackerImportModeToggle = computed(() => (
    !!currentTracker.value && ['shot-import', 'bulk-version-update'].includes(pickerMode.value)
  ))
  const trackerImportMode = computed(() => (
    pickerMode.value === 'bulk-version-update' ? 'bulk-version-update' : 'shot-import'
  ))
  const trackerImportModeTabs = computed(() => ([
    { value: 'shot-import', label: 'Add shots', disabled: !canAddShots.value },
    { value: 'bulk-version-update', label: 'Bulk update', disabled: !canAddVersions.value || !versionPickerShots.value.length },
  ]))
  const canUseProjectPicker = computed(() => (
    !!currentProject.value?.id &&
    PROJECT_PICKER_MODES.has(pickerMode.value)
  ))
  const canUseNasPicker = computed(() => hasAppAccess(currentUser?.value, 'file_browser'))
  const effectivePickerSource = computed(() => {
    if (pickerMode.value === 'comment-reference') return 'project'
    if (!canUseProjectPicker.value) return 'nas'
    if (!canUseNasPicker.value) return 'project'
    return pickerSource.value
  })
  const pickerContext = computed(() => JSON.stringify([
    currentUser?.value?.id || '', currentProject.value?.id || '', effectivePickerSource.value, pickerMode.value,
  ]))
  const pickerSourceTabs = computed(() => {
    if (!canUseProjectPicker.value) return []
    if (pickerMode.value === 'comment-reference') return [{ value: 'project', label: 'Project files' }]
    const tabs = [{ value: 'project', label: 'Project files' }]
    if (canUseNasPicker.value) tabs.push({ value: 'nas', label: 'Storage' })
    return tabs
  })

  const filePickerTitle = computed(() => {
    if (showTrackerImportModeToggle.value || pickerMode.value === 'bulk-version-update' || pickerMode.value === 'shot-import') return 'Import'
    if (pickerMode.value === 'delivery-logo-source') return 'Choose Delivery Logo'
    if (pickerMode.value === 'thumbnail-source') return 'Choose from storage'
    if (pickerMode.value === 'page-resource') return 'Add resource from storage'
    if (pickerMode.value === 'project-link') return 'Link from storage'
    if (pickerMode.value === 'comment-reference') return 'Add attachment'
    if (pickerMode.value === 'extra-file') return extraFileLimit.value === 1 ? 'Choose a file' : 'Choose extras'
    return 'Add version'
  })

  const versionPickerShots = computed(() => {
    const allShots = trackerShotsForDisplay.value || []
    if (!allShots.length) return []
    if (pickerMode.value === 'shot') return pickerShot.value ? [pickerShot.value] : []
    return allShots
  })

  const selectedVersionPickerShot = computed(() => {
    const shotRef = versionPickerTargetShotId.value
    if (!shotRef) return null
    return (currentTracker.value?.shots || []).find(shot => getShotPickerRef(shot) === shotRef || shot.shot_id === shotRef) || null
  })

  const selectedVersionPickerCurrentMedia = computed(() => {
    const shot = selectedVersionPickerShot.value
    if (!shot) return null
    const versions = shot.versions || []
    const latest = versions[versions.length - 1]
    if (latest) return normalizeMediaEntity(latest)
    const path = getLatestShotFilePath(shot)
    return path ? normalizeMediaEntity({ path, file_path: path }) : null
  })

  const selectedVersionPickerCurrentPath = computed(() => selectedVersionPickerCurrentMedia.value?.path || '')
  const versionPickerBrowserItems = computed(() => {
    const query = versionPickerFileSearch.value.trim().toLowerCase()
    const filteredItems = pickerFiles.value.filter(item => {
      if (item.type !== 'folder' && !isTrackerImportMediaItem(item)) return false
      if (!query) return true
      return String(item.name || '').toLowerCase().includes(query)
    })
    const folders = filteredItems.filter(item => item.type === 'folder')
    const files = filteredItems.filter(item => item.type !== 'folder')
    return [...folders, ...files.slice(0, versionPickerVisibleCount.value)]
  })

  const versionPickerCandidates = computed(() => {
    const query = versionPickerFileSearch.value.trim().toLowerCase()
    return pickerFiles.value.filter(item => {
      if (item.type === 'folder') return false
      if (!isTrackerImportMediaItem(item)) return false
      if (!query) return true
      return String(item.name || '').toLowerCase().includes(query)
    })
  })

  const visibleVersionPickerCandidates = computed(() => versionPickerCandidates.value.slice(0, versionPickerVisibleCount.value))
  const canLoadMoreVersionPickerCandidates = computed(() => versionPickerCandidates.value.length > visibleVersionPickerCandidates.value.length)
  const remainingVersionPickerCandidateCount = computed(() => Math.max(0, versionPickerCandidates.value.length - visibleVersionPickerCandidates.value.length))

  const selectedVersionPickerCandidate = computed(() => {
    const targetPath = versionPickerSelectedCandidatePath.value
    if (!targetPath) return null
    return pickerFiles.value.find(item => item.path === targetPath) || null
  })

  const canApplyVersionPickerSelection = computed(() => (
    !!selectedVersionPickerShot.value && !!selectedVersionPickerCandidate.value && !versionPickerApplyBusy.value
  ))
  const selectedShotImportItems = computed(() => pickerSelectedItems.value.filter(item => isTrackerImportMediaItem(item)))
  const selectedShotImportCount = computed(() => selectedShotImportItems.value.length)
  const canApplyShotImportSelection = computed(() => (
    pickerMode.value === 'shot-import' &&
    !!currentProject.value &&
    !!currentTracker.value &&
    selectedShotImportCount.value > 0 &&
    !shotImportApplyBusy.value
  ))
  const shotImportApplyLabel = computed(() => {
    const count = selectedShotImportCount.value
    if (shotImportApplyBusy.value) return count === 1 ? 'Importing 1 file…' : `Importing ${count} files…`
    if (count === 0) return 'Import files'
    if (count === 1) return 'Import 1 file'
    return `Import ${count} files`
  })
  const selectedProjectLinkCount = computed(() => pickerSelectedItems.value.length)
  const canApplyProjectLinkSelection = computed(() => (
    ['project-link', 'comment-reference', 'extra-file'].includes(pickerMode.value) &&
    selectedProjectLinkCount.value > 0 &&
    !projectLinkApplyBusy.value
  ))
  const projectLinkApplyLabel = computed(() => {
    const count = selectedProjectLinkCount.value
    if (projectLinkApplyBusy.value) return 'Linking...'
    if (pickerMode.value === 'extra-file') return count === 1 ? 'Use this file' : count ? `Use ${count} files` : 'Choose files'
    if (count === 0) return pickerMode.value === 'comment-reference' ? 'Attach items' : 'Link files'
    if (pickerMode.value === 'comment-reference') return count === 1 ? 'Attach 1 item' : `Attach ${count} items`
    if (count === 1) return 'Link 1 file'
    return `Link ${count} files`
  })

  const versionPickerFooterText = computed(() => {
    const shot = selectedVersionPickerShot.value
    const candidate = selectedVersionPickerCandidate.value
    if (!shot) return 'Choose a shot.'
    if (!candidate) return `Choose an existing file for ${shot.shot_id}.`
    const nextVersion = (shot.versions?.length || 0) + 1
    return `Ready to add V${nextVersion} to ${shot.shot_id} · ${candidate.name}`
  })

  function mergeCanonicalMediaInfo(baseMediaInput, extraInfo = null) {
    const canonicalMedia = normalizeMediaEntity(baseMediaInput)
    if (!canonicalMedia && !extraInfo) return null
    return normalizeMediaEntity({
      ...(extraInfo || {}),
      ...(canonicalMedia || {}),
      path: canonicalMedia?.path || extraInfo?.path || '',
      file_path: canonicalMedia?.file_path || extraInfo?.file_path || canonicalMedia?.path || extraInfo?.path || '',
    })
  }

  function closeFilePicker() {
    cancelPickerLoad()
    showFilePicker.value = false
  }

  function cancelPickerLoad() {
    pickerLoadToken += 1
    pickerLoadController?.abort()
    pickerLoadController = null
    loadedPickerFolder.value = null
    if (pickerMediaInfoFlushTimer !== null) {
      window.clearTimeout(pickerMediaInfoFlushTimer)
      pickerMediaInfoFlushTimer = null
    }
    pendingPickerMediaInfoPaths.clear()
  }

  function setVersionPickerFileSearch(value) {
    versionPickerFileSearch.value = value
  }

  function setVersionPickerNotes(value) {
    versionPickerNotes.value = value
  }

  function loadMoreVersionPickerCandidates() {
    versionPickerVisibleCount.value += 36
  }

  function getQuickMediaInfo(path) {
    return path ? mediaQuickInfo[path] || null : null
  }

  function getMediaDurationLabel(mediaInput, info = null) {
    const media = typeof mediaInput === 'string' ? { path: mediaInput } : normalizeMediaEntity(mediaInput)
    const source = info || getQuickMediaInfo(media?.path) || media
    if (!source) return ''
    if (source.duration_formatted) return source.duration_formatted
    if (Number.isFinite(source.duration) && source.duration > 0) return formatTimecode(source.duration)
    return ''
  }

  function getShotVersionCount(shot) {
    return shot?.versions?.length || 0
  }

  function getPickerItemMedia(item) {
    if (!item?.path) return null
    const pickerSourceForItem = item._pickerSource || effectivePickerSource.value
    const path = pickerSourceForItem === 'project' && item.is_linked && item.source_path ? item.source_path : item.path
    return normalizeMediaEntity({
      ...(getQuickMediaInfo(path) || getQuickMediaInfo(item.path) || {}),
      ...item,
      path,
      file_path: path,
      name: item.name,
      _pickerSource: pickerSourceForItem,
      _projectFile: pickerSourceForItem === 'project' && !item.is_linked,
      storage_scope: pickerSourceForItem === 'project' && !item.is_linked ? 'project' : item.storage_scope,
    })
  }

  function setVersionPickerTarget(shot) {
    versionPickerTargetShotId.value = getShotPickerRef(shot)
  }

  function getShotPickerRef(shot) {
    return shot?.id || shot?.shot_id || ''
  }

  function resetVersionPickerState() {
    versionPickerFileSearch.value = ''
    versionPickerTargetShotId.value = ''
    versionPickerSelectedCandidatePath.value = ''
    versionPickerNotes.value = ''
    versionPickerVisibleCount.value = 36
    versionPickerApplyBusy.value = false
    versionPickerCurrentInfo.value = null
  }

  function resetPickerSource() {
    pickerSource.value = canUseProjectPicker.value ? 'project' : 'nas'
  }

  async function setPickerSource(source) {
    const nextSource = source === 'project' || !canUseNasPicker.value
      ? (canUseProjectPicker.value ? 'project' : 'nas')
      : 'nas'
    if (pickerSource.value === nextSource && pickerPath.value === '') return
    pickerSource.value = nextSource
    pickerPath.value = ''
    pickerSelectedItems.value = []
    versionPickerSelectedCandidatePath.value = ''
    await loadPickerFiles('')
  }

  function normalizePickerItems(items = [], source = effectivePickerSource.value) {
    if (source !== 'project') return items || []
    return normalizeProjectContentItems(items)
  }

  function getTrackerImportFilePath(item) {
    if (!item) return ''
    if (item._pickerSource === 'project' && item.is_linked && item.source_path) return item.source_path
    return item.path || ''
  }

  function shouldUseProjectScopedPickerMediaInfo() {
    return !!currentProject.value?.id && currentProject.value?.source === 'horizons_db'
  }

  async function fetchBatchMediaInfo(paths) {
    const context = pickerContext.value
    const uniquePaths = [...new Set((paths || []).filter(Boolean))].filter(path => {
      const cached = mediaQuickInfo[path]
      return !cached || (!cached._loading && !cached._loaded)
    })
    if (!uniquePaths.length) return

    uniquePaths.forEach(path => {
      mediaQuickInfo[path] = { ...(mediaQuickInfo[path] || {}), path, _loading: true, _loaded: false }
    })
    const loadingEntries = new Map(uniquePaths.map(path => [path, mediaQuickInfo[path]]))

    try {
      let data
      if (shouldUseProjectScopedPickerMediaInfo()) {
        const response = await api.post(`/api/horizons/projects/${currentProject.value.id}/media-info/batch`, { paths: uniquePaths })
        data = response.data
      } else {
        const response = await api.post('/api/media-info/batch', {
          paths: uniquePaths,
          project_id: currentProject.value?.id || null,
        })
        data = response.data
      }

      if (context !== pickerContext.value) return
      for (const item of data.items || []) {
        if (mediaQuickInfo[item.path] !== loadingEntries.get(item.path)) continue
        mediaQuickInfo[item.path] = { ...(mediaQuickInfo[item.path] || {}), ...item, _loading: false, _loaded: true }
      }
    } catch (error) {
      if (context !== pickerContext.value) return
      console.warn('Failed to load batch media info')
      uniquePaths.forEach(path => {
        if (mediaQuickInfo[path] !== loadingEntries.get(path)) return
        mediaQuickInfo[path] = { ...(mediaQuickInfo[path] || {}), path, _loading: false, _loaded: false }
      })
    }
  }

  async function drainPickerMediaInfoQueue() {
    if (pickerMediaInfoQueueRunning) return
    pickerMediaInfoQueueRunning = true
    try {
      while (showFilePicker.value && pendingPickerMediaInfoPaths.size) {
        const batch = []
        for (const path of pendingPickerMediaInfoPaths) {
          batch.push(path)
          pendingPickerMediaInfoPaths.delete(path)
          if (batch.length >= PICKER_MEDIA_INFO_BATCH_SIZE) break
        }
        if (batch.length) await fetchBatchMediaInfo(batch)
      }
    } finally {
      pickerMediaInfoQueueRunning = false
      if (showFilePicker.value && pendingPickerMediaInfoPaths.size) void drainPickerMediaInfoQueue()
    }
  }

  function schedulePickerMediaInfoDrain() {
    if (pickerMediaInfoQueueRunning || pickerMediaInfoFlushTimer !== null) return
    pickerMediaInfoFlushTimer = window.setTimeout(() => {
      pickerMediaInfoFlushTimer = null
      if (showFilePicker.value && pendingPickerMediaInfoPaths.size) {
        void drainPickerMediaInfoQueue()
      }
    }, PICKER_MEDIA_INFO_BATCH_DELAY_MS)
  }

  function requestPickerItemMediaInfo(item) {
    if (!showFilePicker.value || !item || ['folder', 'tracker', 'page'].includes(item.type) || normalizeMediaEntity(item)?.is_model) return
    const path = getPickerItemMedia(item)?.path || item.path || ''
    const cached = path ? mediaQuickInfo[path] : null
    if (!path || cached?._loaded || cached?._loading || pendingPickerMediaInfoPaths.has(path)) return
    pendingPickerMediaInfoPaths.add(path)
    schedulePickerMediaInfoDrain()
  }

  async function fetchDetailedMediaInfo(mediaInput) {
    const media = normalizeMediaEntity(mediaInput)
    const path = media?.path || ''
    if (media?.is_model) return media
    if (!path) return null
    const quick = getQuickMediaInfo(path)
    const projectId = currentProject.value?.id || ''

    if (projectId) {
      const { shotVersionId, mediaAssetId } = getCanonicalMediaRefs(media)
      if (shotVersionId) {
        const { data } = await api.get(`/api/horizons/projects/${encodeURIComponent(projectId)}/shot-versions/${encodeURIComponent(shotVersionId)}/file-info`)
        return { ...(quick || {}), ...(data || {}) }
      }
      if (mediaAssetId) {
        const { data } = await api.get(`/api/horizons/projects/${encodeURIComponent(projectId)}/media-assets/${encodeURIComponent(mediaAssetId)}/file-info`)
        return { ...(quick || {}), ...(data || {}) }
      }
      if (shouldUseProjectScopedPickerMediaInfo()) {
        const { data } = await api.post(`/api/horizons/projects/${encodeURIComponent(projectId)}/media-info/batch`, { paths: [path] })
        return { ...(quick || {}), ...(data.items?.[0] || {}) }
      }
      const { data } = await api.post('/api/media-info/batch', {
        paths: [path],
        project_id: projectId,
      })
      return { ...(quick || {}), ...(data.items?.[0] || {}) }
    }

    const { data } = await api.get('/api/video-info', { params: { path } })
    return { ...(quick || {}), ...(data || {}) }
  }

  async function loadVersionPickerCurrentInfo(mediaInput) {
    const token = ++versionPickerCurrentInfoToken
    const media = normalizeMediaEntity(mediaInput)
    if (!media?.path) {
      versionPickerCurrentInfo.value = null
      return
    }
    try {
      const info = await fetchDetailedMediaInfo(media)
      if (token !== versionPickerCurrentInfoToken) return
      versionPickerCurrentInfo.value = mergeCanonicalMediaInfo(media, info)
    } catch (error) {
      console.warn('Failed to load current shot media info')
      if (token !== versionPickerCurrentInfoToken) return
      versionPickerCurrentInfo.value = mergeCanonicalMediaInfo(media, getQuickMediaInfo(media.path) || null)
    }
  }

  async function prepareVersionPicker(mode, shot = null) {
    pickerMode.value = mode
    pickerShot.value = shot
    pickerPath.value = ''
    resetPickerSource()
    resetVersionPickerState()
    if (shot) setVersionPickerTarget(shot)
    if (!await loadPickerFiles('')) return
    if (!shot && mode === 'bulk-version-update' && versionPickerShots.value.length) {
      setVersionPickerTarget(versionPickerShots.value[0])
    }
    showFilePicker.value = true
  }

  async function openTrackerImportPicker(mode = 'shot-import') {
    const requestedMode = mode === 'bulk-version-update' ? 'bulk-version-update' : 'shot-import'
    const allowedMode = requestedMode === 'bulk-version-update' && canAddVersions.value ? 'bulk-version-update' : 'shot-import'
    const nextPath = pickerPath.value || ''

    pickerMode.value = allowedMode
    pickerShot.value = null
    pickerSelectedItems.value = []
    resetPickerSource()
    resetVersionPickerState()

    if (!await loadPickerFiles(pickerSource.value === 'project' ? '' : nextPath)) return

    if (allowedMode === 'bulk-version-update' && versionPickerShots.value.length) {
      setVersionPickerTarget(versionPickerShots.value[0])
    }

    showFilePicker.value = true
  }

  async function setTrackerImportMode(mode) {
    if (!['shot-import', 'bulk-version-update'].includes(mode)) return
    if (mode === 'shot-import' && !canAddShots.value) return
    if (mode === 'bulk-version-update' && (!canAddVersions.value || !versionPickerShots.value.length)) return
    await openTrackerImportPicker(mode)
  }

  async function openShotImportPicker() {
    await openTrackerImportPicker('shot-import')
  }

  async function openProjectLinkPicker() {
    pickerMode.value = 'project-link'
    pickerSource.value = 'nas'
    pickerPath.value = ''
    pickerSelectedItems.value = []
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  async function openCommentReferencePicker({ limit = 3, onApply, onUpload } = {}) {
    if (!currentProject.value?.id || typeof onApply !== 'function') return
    pickerMode.value = 'comment-reference'
    pickerSource.value = 'project'
    pickerPath.value = ''
    pickerSelectedItems.value = []
    commentReferenceLimit.value = Math.max(1, Number(limit) || 3)
    commentReferenceApplyHandler = onApply
    commentUploadHandler = typeof onUpload === 'function' ? onUpload : null
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  async function openExtraFilePicker({ multiple = true, onApply } = {}) {
    if (!currentProject.value?.id || typeof onApply !== 'function') return
    pickerMode.value = 'extra-file'
    pickerSource.value = 'project'
    pickerPath.value = ''
    pickerSelectedItems.value = []
    extraFileLimit.value = multiple ? 20 : 1
    extraFileApplyHandler = onApply
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  function uploadCommentFiles() {
    if (pickerMode.value !== 'comment-reference') return
    const handler = commentUploadHandler
    showFilePicker.value = false
    handler?.()
  }

  async function openPageResourcePicker() {
    pickerMode.value = 'page-resource'
    pickerSource.value = 'nas'
    pickerPath.value = ''
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  async function openThumbnailPicker() {
    pickerMode.value = 'thumbnail-source'
    pickerSource.value = 'nas'
    pickerPath.value = ''
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  async function openDeliveryLogoPicker() {
    pickerMode.value = 'delivery-logo-source'
    pickerSource.value = 'nas'
    pickerPath.value = ''
    if (!await loadPickerFiles('')) return
    showFilePicker.value = true
  }

  async function openFolderThumbPickerFromNas() {
    await openThumbnailPicker()
  }

  function getPickerSelectionKey(item) {
    if (pickerMode.value === 'comment-reference') {
      if (item?.type === 'folder') {
        return item.path ? `folder:${item.path}` : ''
      }
      if (item?.type === 'tracker' || item?.type === 'page') {
        return item.id ? `${item.type}:${item.id}` : ''
      }
      const mediaId = item?.media_asset_id || item?.path
      return mediaId ? `media_asset:${mediaId}` : ''
    }
    return item?.path || ''
  }

  function isPickerSelected(item) {
    const key = getPickerSelectionKey(item)
    if (!key) return false
    if (isVersionPickerMode.value) return versionPickerSelectedCandidatePath.value === item.path
    return pickerSelectedItems.value.some(selected => getPickerSelectionKey(selected) === key)
  }

  function togglePickerSelectedItem(item) {
    const key = getPickerSelectionKey(item)
    if (!key || (item.type === 'folder' && pickerMode.value !== 'comment-reference')) return
    const existingIndex = pickerSelectedItems.value.findIndex(selected => getPickerSelectionKey(selected) === key)
    if (existingIndex >= 0) {
      pickerSelectedItems.value = pickerSelectedItems.value.filter((_, index) => index !== existingIndex)
      return
    }
    if (pickerMode.value === 'comment-reference' && pickerSelectedItems.value.length >= commentReferenceLimit.value) {
      notify(`You can attach up to ${commentReferenceLimit.value} items.`)
      return
    }
    if (pickerMode.value === 'extra-file' && extraFileLimit.value === 1) {
      pickerSelectedItems.value = [item]
      return
    }
    if (pickerMode.value === 'extra-file' && pickerSelectedItems.value.length >= extraFileLimit.value) {
      notify(`You can choose up to ${extraFileLimit.value} files at once.`)
      return
    }
    pickerSelectedItems.value = [...pickerSelectedItems.value, item]
  }

  function selectVersionPickerShot(shot) {
    setVersionPickerTarget(shot)
  }

  function selectVersionPickerCandidate(item) {
    versionPickerSelectedCandidatePath.value = item?.path || ''
  }

  function notifyVersionAdded(updatedShot, shot, previousStatus) {
    const versions = updatedShot?.versions || []
    const latest = versions.find(version => (
      String(version?.label ?? version?.version ?? '').trim()
      === String(updatedShot?.latest_version_label ?? '').trim()
    )) || versions[versions.length - 1]
    const versionLabel = formatVersionLabel(latest, versions.length)
    const shotLabel = updatedShot?.shot_id || shot.shot_id || 'Shot'
    if (latest?.share_state === 'pending') {
      notify(`${versionLabel} added to ${shotLabel}. It is awaiting publication and hidden from shares.`)
    } else if (updatedShot?.status === 'waiting_review' && previousStatus !== 'waiting_review') {
      notify(`${versionLabel} added. ${shotLabel} moved to Review.`)
    } else {
      notify(`${versionLabel} added to ${shotLabel}.`)
    }
  }

  async function addVersionToShot(shot, candidate, { notes = '', announce = false } = {}) {
    if (!canAddVersions.value || !currentProject.value || !currentTracker.value || versionPickerApplyBusy.value) return false
    const shotRef = getShotPickerRef(shot)
    const filePath = getTrackerImportFilePath(candidate)
    if (!shotRef || !filePath || candidate?.type === 'folder' || !isTrackerImportMediaItem(candidate)) return false

    versionPickerApplyBusy.value = true
    try {
      const previousStatus = shot.status
      const { data: updatedShot } = await api.put(`/api/projects/${currentProject.value.id}/trackers/${encodeURIComponent(currentTrackerRef())}/shots/${encodeURIComponent(shotRef)}`, {
        file_path: filePath,
        version_notes: String(notes || '').trim() || null,
      })

      if (announce) notifyVersionAdded(updatedShot, shot, previousStatus)
      await refreshCurrentTrackerPreserveState()
      return true
    } catch (error) {
      notify('Failed to add version: ' + (getApiErrorMessage(error, 'Unknown error')))
      return false
    } finally {
      versionPickerApplyBusy.value = false
    }
  }

  async function applyVersionPickerSelection() {
    if (!currentProject.value || !currentTracker.value) return

    const shot = selectedVersionPickerShot.value
    const candidate = selectedVersionPickerCandidate.value
    if (!shot || !candidate?.path) return

    const shotRef = getShotPickerRef(shot)
    const shotIndex = versionPickerShots.value.findIndex(item => getShotPickerRef(item) === shotRef || item.shot_id === shot.shot_id)
    const nextBulkShot = shotIndex >= 0 ? versionPickerShots.value[shotIndex + 1] : null
    const nextShotRef = pickerMode.value === 'bulk-version-update'
      ? getShotPickerRef(nextBulkShot) || shotRef
      : shotRef

    const added = await addVersionToShot(shot, candidate, {
      notes: versionPickerNotes.value,
      announce: pickerMode.value === 'shot',
    })
    if (!added) return false

    const refreshedShot = (currentTracker.value?.shots || []).find(item => getShotPickerRef(item) === nextShotRef || item.shot_id === nextShotRef)
    if (refreshedShot) setVersionPickerTarget(refreshedShot)
    versionPickerSelectedCandidatePath.value = ''
    versionPickerNotes.value = ''
    return true
  }

  async function addProjectItemVersion(shot, item) {
    if (!canAddVersions.value) {
      notify('You do not have permission to add versions to this tracker.')
      return false
    }
    if (versionPickerApplyBusy.value || shotImportApplyBusy.value) {
      notify('Another tracker update is already in progress.')
      return false
    }
    const candidate = normalizeProjectContentItems([item])[0]
    if (!candidate || candidate.type === 'folder' || !isTrackerImportMediaItem(candidate)) {
      notify('Drop one image, video, or 3D model to add it as a version.')
      return false
    }
    return addVersionToShot(shot, candidate, { announce: true })
  }

  async function importFolder(folder) {
    if (!currentProject.value || !currentTracker.value || shotImportApplyBusy.value) return

    shotImportApplyBusy.value = true
    try {
      const items = await fetchPickerItems(folder.path)
      const mediaFiles = items
        .filter(item => isTrackerImportMediaItem(item))
        .map(getTrackerImportFilePath)
        .filter(Boolean)

      if (mediaFiles.length === 0) {
        notify('No images, videos, or 3D models found in this folder')
        return
      }

      const trackerName = currentTracker.value.name || currentTracker.value.title || 'tracker'
      const { data } = await api.post(`/api/projects/${currentProject.value.id}/trackers/${encodeURIComponent(currentTrackerRef())}/shots/bulk`, {
        files: mediaFiles,
      })
      await completeShotImport(data, mediaFiles.length, trackerName)
    } catch (error) {
      notify('Failed to import shots: ' + (getApiErrorMessage(error)))
    } finally {
      shotImportApplyBusy.value = false
    }
  }

  async function completeShotImport(response, fallbackCount, trackerName, { skippedCount = 0 } = {}) {
    const importedCount = Number.isFinite(Number(response?.imported))
      ? Number(response.imported)
      : fallbackCount

    try {
      await refreshCurrentTrackerPreserveState()
      pickerSelectedItems.value = []
      showFilePicker.value = false
      const shotLabel = importedCount === 1 ? 'shot' : 'shots'
      const skippedLabel = skippedCount > 0
        ? ` ${skippedCount} unsupported ${skippedCount === 1 ? 'item was' : 'items were'} skipped.`
        : ''
      notify(`${importedCount} ${shotLabel} imported into ${trackerName}.${skippedLabel}`, { tone: 'success' })
    } catch (_error) {
      pickerSelectedItems.value = []
      showFilePicker.value = false
      notify(
        `${importedCount} ${importedCount === 1 ? 'shot was' : 'shots were'} imported, but the tracker could not refresh. Reopen the tracker to see ${importedCount === 1 ? 'it' : 'them'}.`,
        { tone: 'error' },
      )
    }
  }

  async function importShotFiles(mediaFiles, { skippedCount = 0 } = {}) {
    if (!mediaFiles.length || !canAddShots.value || !currentProject.value || !currentTracker.value || shotImportApplyBusy.value) {
      return false
    }

    shotImportApplyBusy.value = true
    try {
      const trackerName = currentTracker.value.name || currentTracker.value.title || 'tracker'
      const { data } = await api.post(`/api/projects/${currentProject.value.id}/trackers/${encodeURIComponent(currentTrackerRef())}/shots/bulk`, {
        files: mediaFiles,
      })
      await completeShotImport(data, mediaFiles.length, trackerName, { skippedCount })
      return true
    } catch (error) {
      notify('Failed to import shots: ' + getApiErrorMessage(error))
      return false
    } finally {
      shotImportApplyBusy.value = false
    }
  }

  async function applyShotImportSelection() {
    if (!canApplyShotImportSelection.value) return
    const mediaFiles = selectedShotImportItems.value
      .map(getTrackerImportFilePath)
      .filter(Boolean)

    if (!mediaFiles.length || !currentProject.value || !currentTracker.value) return
    return importShotFiles(mediaFiles)
  }

  async function importProjectItems(items = []) {
    if (!canAddShots.value || !currentProject.value || !currentTracker.value || shotImportApplyBusy.value) return false

    const normalizedItems = normalizeProjectContentItems(items)
    const mediaFiles = [...new Set(normalizedItems
      .filter(item => item.type !== 'folder' && isTrackerImportMediaItem(item))
      .map(getTrackerImportFilePath)
      .filter(Boolean))]
    const skippedCount = normalizedItems.filter(item => (
      item.type === 'folder' || !isTrackerImportMediaItem(item)
    )).length
    if (!mediaFiles.length) {
      notify('Drop images, videos, or 3D models to import them into this tracker.')
      return false
    }
    return importShotFiles(mediaFiles, { skippedCount })
  }

  async function linkFolderToProject(folderPath) {
    if (!currentProject.value) return
    try {
      await api.post(`/api/projects/${currentProject.value.id}/link`, {
        source_path: folderPath,
        target_folder: projectPath.value,
      })
      showFilePicker.value = false
      await refreshProjectContents()
    } catch (error) {
      notify('Failed to link folder: ' + (getApiErrorMessage(error)))
    }
  }

  async function applyProjectLinkSelection() {
    if (!currentProject.value || !canApplyProjectLinkSelection.value) return
    if (pickerMode.value === 'comment-reference') {
      const selected = pickerSelectedItems.value.slice(0, commentReferenceLimit.value)
      commentReferenceApplyHandler?.(selected)
      pickerSelectedItems.value = []
      showFilePicker.value = false
      return
    }
    if (pickerMode.value === 'extra-file') {
      const handler = extraFileApplyHandler
      const selected = pickerSelectedItems.value.filter(item => item?.type !== 'folder').slice(0, extraFileLimit.value)
      pickerSelectedItems.value = []
      showFilePicker.value = false
      handler?.(selected.map(item => ({ ...item, file_path: getTrackerImportFilePath(item) })))
      return
    }
    const sourcePaths = pickerSelectedItems.value
      .filter(item => item?.type !== 'folder')
      .map(item => item.path)
      .filter(Boolean)
    if (!sourcePaths.length) return

    projectLinkApplyBusy.value = true
    try {
      await api.post(`/api/projects/${currentProject.value.id}/links`, {
        source_paths: sourcePaths,
        target_folder: projectPath.value,
      })
      pickerSelectedItems.value = []
      showFilePicker.value = false
      await refreshProjectContents()
    } catch (error) {
      notify('Failed to link files: ' + (getApiErrorMessage(error)))
    } finally {
      projectLinkApplyBusy.value = false
    }
  }

  async function loadPickerFiles(path, { background = false, signal } = {}) {
    const context = pickerContext.value
    const previousPath = pickerPath.value
    const wasOpen = showFilePicker.value
    if (signal?.aborted || (background && (
      !wasOpen || loadedPickerFolder.value?.context !== context || path !== previousPath
    ))) return false
    pickerLoadController?.abort()
    const controller = new AbortController()
    pickerLoadController = controller
    const token = ++pickerLoadToken
    const source = effectivePickerSource.value
    const projectId = currentProject.value?.id
    const isCurrent = () => token === pickerLoadToken && context === pickerContext.value
      && previousPath === pickerPath.value && wasOpen === showFilePicker.value
    const abort = () => controller.abort()
    signal?.addEventListener('abort', abort, { once: true })
    if (!background) {
      pendingPickerMediaInfoPaths.clear()
      loadedPickerFolder.value = null
    }
    try {
      const items = await fetchPickerItems(path, { signal: controller.signal, source, projectId })
      if (controller.signal.aborted || !isCurrent()) return false
      const isTrackerMediaMode = ['shot-import', 'shot', 'bulk-version-update'].includes(pickerMode.value)
      const previousItems = path === previousPath ? pickerFiles.value : []
      const previousKeys = new Set(previousItems.map(getPickerSelectionKey))
      const nextItems = new Map(items.map(item => [getPickerSelectionKey(item), item]))
      const identityFields = ['source_signature', 'media_asset_id', 'source_path', 'storage_scope', 'mtime', 'size']
      for (const item of previousItems) {
        const next = nextItems.get(getPickerSelectionKey(item))
        if (next && !identityFields.some(field => next[field] !== item[field])) continue
        for (const mediaPath of [item.path, item.source_path].filter(Boolean)) {
          delete mediaQuickInfo[mediaPath]
          pendingPickerMediaInfoPaths.delete(mediaPath)
        }
      }
      const removedFolders = previousItems.filter(item => item.type === 'folder'
        && nextItems.get(getPickerSelectionKey(item))?.type !== 'folder')
      // Selection can span folders. Reconcile this folder and any removed
      // branches while leaving selections from other folders intact.
      pickerSelectedItems.value = pickerSelectedItems.value.flatMap(item => {
        const key = getPickerSelectionKey(item)
        if (nextItems.has(key)) return [nextItems.get(key)]
        const inFolder = item.path && item.path.split('/').slice(0, -1).join('/') === path
        const inRemovedFolder = removedFolders.some(folder => item.path?.startsWith(`${folder.path}/`))
        return previousKeys.has(key) || inFolder || inRemovedFolder ? [] : [item]
      })
      pickerFiles.value = isTrackerMediaMode
        ? items.filter(item => item.type === 'folder' || isTrackerImportMediaItem(item))
        : items
      pickerPath.value = path
      loadedPickerFolder.value = { context, path, source, projectId }
      if (!background) versionPickerVisibleCount.value = 36
      if (versionPickerSelectedCandidatePath.value && !pickerFiles.value.some(item => (
        item.path === versionPickerSelectedCandidatePath.value && item.type !== 'folder' && isTrackerImportMediaItem(item)
      ))) {
        versionPickerSelectedCandidatePath.value = ''
      }
      return true
    } catch (error) {
      if (controller.signal.aborted || !isCurrent()) return false
      if ([400, 401, 403, 404, 409, 410].includes(error?.response?.status)) {
        pendingPickerMediaInfoPaths.clear()
        for (const mediaPath of Object.keys(mediaQuickInfo)) delete mediaQuickInfo[mediaPath]
        pickerFiles.value = []
        pickerSelectedItems.value = []
        versionPickerSelectedCandidatePath.value = ''
      }
      console.warn('Failed to load picker files')
      if (!background) notify(getApiErrorMessage(error, 'Folder is unavailable.'))
      return false
    } finally {
      signal?.removeEventListener('abort', abort)
      if (token === pickerLoadToken) pickerLoadController = null
    }
  }

  async function fetchPickerItems(path, {
    signal,
    source = effectivePickerSource.value,
    projectId = currentProject.value?.id,
  } = {}) {
    if (source === 'project') {
      if (!projectId) return []
      const { data } = await api.get(`/api/projects/${projectId}/contents`, {
        params: { path, include_counts: true },
        signal,
      })
      return normalizePickerItems(data.items || [], source)
    }

    const { data } = await api.get('/api/files', { params: { path }, signal })
    return normalizePickerItems(data.items || [], source)
  }

  function pickerGoUp() {
    const parts = pickerPath.value.split('/')
    parts.pop()
    loadPickerFiles(parts.join('/'))
  }

  async function pickerSelect(item) {
    if (pickerMode.value === 'page-resource' && item?._selectFolder) {
      await onPageResourcePicked?.(item)
      showFilePicker.value = false
      return
    }

    if (pickerMode.value === 'comment-reference' && item?._selectFolder) {
      togglePickerSelectedItem(item)
      return
    }

    if (item.type === 'folder') {
      loadPickerFiles(item.path)
      return
    }

    if (isVersionPickerMode.value) {
      selectVersionPickerCandidate(item)
      return
    }

    if (pickerMode.value === 'shot-import') {
      if (!isTrackerImportMediaItem(item)) {
        notify('Choose an image, video, or 3D model')
        return
      }
      togglePickerSelectedItem(item)
      return
    }

    if (pickerMode.value === 'thumbnail-source') {
      if (item.type !== 'image' && item.type !== 'video') {
        notify('Choose an image or video file')
        return
      }
      await onThumbnailSourcePicked?.({ ...item, ...(getQuickMediaInfo(item.path) || {}) })
      showFilePicker.value = false
      return
    }

    if (pickerMode.value === 'delivery-logo-source') {
      if (item.type !== 'image') {
        notify('Choose an image file')
        return
      }
      await onDeliveryLogoSourcePicked?.({ ...item, ...(getQuickMediaInfo(item.path) || {}) })
      showFilePicker.value = false
      return
    }

    if (pickerMode.value === 'page-resource') {
      await onPageResourcePicked?.({ ...item, ...(getQuickMediaInfo(item.path) || {}) })
      showFilePicker.value = false
      return
    }

    if (pickerMode.value === 'comment-reference' && item.type !== 'tracker' && item.type !== 'page' && !item.media_asset_id) {
      notify('This file is not available as a project attachment yet.')
      return
    }

    if (['project-link', 'comment-reference', 'extra-file'].includes(pickerMode.value)) {
      togglePickerSelectedItem(item)
    }
  }

  watch(showFilePicker, (value) => {
    if (!value) {
      cancelPickerLoad()
      versionPickerCurrentInfoToken += 1
      pickerSelectedItems.value = []
      pickerShot.value = null
      shotImportApplyBusy.value = false
      projectLinkApplyBusy.value = false
      commentReferenceApplyHandler = null
      commentUploadHandler = null
      extraFileApplyHandler = null
      resetVersionPickerState()
    }
  }, { flush: 'sync' })

  onMounted(() => {
    watch(pickerContext, (_context, previous) => {
      cancelPickerLoad()
      pickerFiles.value = []
      pickerSelectedItems.value = []
      versionPickerSelectedCandidatePath.value = ''
      versionPickerCurrentInfoToken += 1
      versionPickerCurrentInfo.value = null
      for (const path of Object.keys(mediaQuickInfo)) delete mediaQuickInfo[path]
      const [previousUser, previousProject] = JSON.parse(previous)
      if (previousUser !== (currentUser?.value?.id || '') || previousProject !== (currentProject.value?.id || '')) {
        closeFilePicker()
      }
    }, { flush: 'sync' })
  })

  useFolderChanges(
    () => {
      const folder = loadedPickerFolder.value
      if (!showFilePicker.value || !folder || folder.context !== pickerContext.value || folder.path !== pickerPath.value) return null
      return {
        userId: currentUser?.value?.id,
        projectId: folder.source === 'project' ? folder.projectId : undefined,
        paths: [folder.path],
      }
    },
    async (paths, { signal }) => {
      if (paths.includes(pickerPath.value)) await loadPickerFiles(pickerPath.value, { background: true, signal })
    },
  )

  onScopeDispose(cancelPickerLoad)

  watch(versionPickerShots, (shots) => {
    if (!isVersionPickerMode.value) return
    if (!shots.length) {
      setVersionPickerTarget(null)
      return
    }
    if (!shots.some(shot => getShotPickerRef(shot) === versionPickerTargetShotId.value || shot.shot_id === versionPickerTargetShotId.value)) {
      setVersionPickerTarget(shots[0])
    }
  })

  watch(isVersionPickerMode, (enabled) => {
    if (!enabled || !showFilePicker.value) return
    const shots = versionPickerShots.value
    if (!shots.length) return
    if (!shots.some(shot => getShotPickerRef(shot) === versionPickerTargetShotId.value || shot.shot_id === versionPickerTargetShotId.value)) {
      setVersionPickerTarget(shots[0])
    }
  })

  watch(versionPickerFileSearch, () => {
    versionPickerVisibleCount.value = 36
  })

  watch(
    () => [
      showFilePicker.value,
      isVersionPickerMode.value,
      selectedVersionPickerCurrentMedia.value?.media_entity_key || selectedVersionPickerCurrentPath.value,
    ],
    ([show, versionMode, mediaKey]) => {
      if (!show || !versionMode || !mediaKey) return
      loadVersionPickerCurrentInfo(selectedVersionPickerCurrentMedia.value)
    },
    { immediate: true }
  )

  return {
    showFilePicker,
    pickerPath,
    pickerFiles,
    pickerShot,
    pickerMode,
    pickerSource,
    canUseProjectPicker,
    pickerSourceTabs,
    isVersionPickerMode,
    showTrackerImportModeToggle,
    trackerImportMode,
    trackerImportModeTabs,
    filePickerTitle,
    selectedVersionPickerShot,
    selectedVersionPickerCurrentMedia,
    selectedVersionPickerCurrentPath,
    versionPickerCurrentInfo,
    versionPickerShots,
    versionPickerTargetShotId,
    versionPickerFileSearch,
    versionPickerNotes,
    versionPickerBrowserItems,
    versionPickerSelectedCandidatePath,
    canLoadMoreVersionPickerCandidates,
    remainingVersionPickerCandidateCount,
    versionPickerFooterText,
    canApplyVersionPickerSelection,
    versionPickerApplyBusy,
    selectedShotImportCount,
    canApplyShotImportSelection,
    shotImportApplyBusy,
    shotImportApplyLabel,
    selectedProjectLinkCount,
    canApplyProjectLinkSelection,
    projectLinkApplyBusy,
    projectLinkApplyLabel,
    closeFilePicker,
    setVersionPickerFileSearch,
    setVersionPickerNotes,
    setPickerSource,
    loadMoreVersionPickerCandidates,
    getMediaDurationLabel,
    fetchBatchMediaInfo,
    getShotVersionCount,
    getPickerItemMedia,
    requestPickerItemMediaInfo,
    isTrackerImportMediaItem,
    selectVersionPickerShot,
    applyVersionPickerSelection,
    addProjectItemVersion,
    importFolder,
    applyShotImportSelection,
    importProjectItems,
    linkFolderToProject,
    applyProjectLinkSelection,
    pickerGoUp,
    pickerSelect,
    isPickerSelected,
    prepareVersionPicker,
    setTrackerImportMode,
    openShotImportPicker,
    openProjectLinkPicker,
    openCommentReferencePicker,
    openExtraFilePicker,
    uploadCommentFiles,
    openPageResourcePicker,
    openThumbnailPicker,
    openDeliveryLogoPicker,
    openFolderThumbPickerFromNas,
  }
}
