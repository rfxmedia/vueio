import { computed, getCurrentScope, nextTick, onMounted, onScopeDispose, ref, shallowRef, watch } from 'vue'

import api, { buildShareCredentialQuery, getApiErrorMessage, resolveAccessEndpoint } from '../lib/api'
import { isSafePngDataUrl } from '../lib/annotations'
import { getCanonicalMediaRefs, getMediaKind, normalizeMediaEntity } from '../lib/mediaEntity'
import { parseCubeLut } from '../lib/cubeLut'
import { formatSizeBytes, formatTimecodeWithFrames } from '../utils/formatters'
import { useMediaComments } from './useMediaComments'
import { useViewerAnnotationOverlay } from './useViewerAnnotationOverlay'
import { flattenViewerComments, useViewerFrameActions } from './useViewerFrameActions'
import { useViewerMediaCore } from './useViewerMediaCore'
import { useViewerStreamEngine } from './useViewerStreamEngine'
import { useViewerTransport } from './useViewerTransport'

const EMPTY_MEDIA_INFO = Object.freeze({
  fps: 24,
  frames: 0,
  duration: 0,
  resolution: '',
  codec: '',
  extension: '',
})

function emptyMediaInfo() {
  return { ...EMPTY_MEDIA_INFO }
}

export function getViewerMediaRequestKey(mediaInput) {
  const media = normalizeMediaEntity(mediaInput)
  const { shotVersionId, mediaAssetId } = getCanonicalMediaRefs(media)
  return [media?._projectId || '', shotVersionId || '', mediaAssetId || '', media?.path || ''].join(':')
}

export function resolveViewerMediaInfoRequest(mediaInput, { shareId = null, credential = {} } = {}) {
  const media = normalizeMediaEntity(mediaInput)
  const { shotVersionId, mediaAssetId } = getCanonicalMediaRefs(media)
  const useSharedObjectRoute = !!(media?._projectId || media?.is_project_file || media?._openedFromTracker)
  const sharedEndpoint = shotVersionId && useSharedObjectRoute
    ? `/api/projects/shared/${shareId}/shot-versions/${shotVersionId}/file-info`
    : mediaAssetId && useSharedObjectRoute
      ? `/api/projects/shared/${shareId}/media-assets/${mediaAssetId}/file-info`
      : `/api/projects/shared/${shareId}/file-info`
  const authenticatedEndpoint = media?._projectId && shotVersionId
    ? `/api/horizons/projects/${media._projectId}/shot-versions/${shotVersionId}/file-info`
    : media?._projectId && mediaAssetId
      ? `/api/horizons/projects/${media._projectId}/media-assets/${mediaAssetId}/file-info`
      : media?._projectId && media?._projectFile
        ? `/api/projects/${media._projectId}/file-info`
        : '/api/video-info'
  const needsPath = shareId
    ? !(useSharedObjectRoute && (shotVersionId || mediaAssetId))
    : !(media?._projectId && (shotVersionId || mediaAssetId))
  const endpoint = resolveAccessEndpoint({
    shareId,
    shared: sharedEndpoint,
    authenticated: authenticatedEndpoint,
  })
  const query = buildShareCredentialQuery(
    needsPath
      ? { path: media?.path || '', ...(mediaAssetId ? { media_asset_id: mediaAssetId } : {}) }
      : {},
    shareId ? credential : {},
  )
  return `${endpoint}${query}`
}

function readRef(source) {
  return typeof source === 'function' ? source() : source?.value
}

/**
 * Owns the generic media-viewer lifecycle. Tracker stepping and version comparison
 * deliberately stay outside this controller and interact through narrow callbacks.
 */
export function useMediaViewerController({
  currentProject,
  currentTracker,
  currentUser,
  shareMode,
  shareRoot,
  shareAllowDownload,
  pendingShareId,
  shareAccessToken,
  shareAccessTokenScope,
  getShareCredential = () => ({}),
  getShotVersions,
  triggerBlobDownload,
  getFallbackFrameSourceName,
  onError,
  onTrackerActivityChanged,
  onCommentCountsLoaded,
  onThumbnailUpdated,
  onMediaChanged,
  onMediaDismissed,
  onViewerClosed,
  onOpenProjectReference,
  getCommentReferenceOriginContext = () => ({}),
  onRestoreCommentReferenceOrigin,
  isCloseLocked = () => false,
  windowTarget = typeof window === 'undefined' ? null : window,
  documentTarget = typeof document === 'undefined' ? null : document,
} = {}) {
  const currentVideo = ref(null)
  const videoEl = ref(null)
  const videoContainer = ref(null)
  const imageStage = ref(null)
  const modelViewer = shallowRef(null)
  const modelReady = ref(false)
  const suppressViewerAutoplay = ref(false)
  const viewerAutoplayPending = ref(false)
  const videoInfo = ref(emptyMediaInfo())
  const sidebarTab = ref('comments')
  const activityFocusCommentId = ref(null)
  const commentReferenceHistory = ref([])
  const colorPreviewMode = ref('source')
  const colorPreviewAvailable = ref(true)
  const colorPreviewLut = shallowRef(null)
  const customColorPreviewLut = shallowRef(null)
  const workspaceLuts = ref([])
  const libraryLoading = ref(false)
  const libraryError = ref('')
  let libraryLoadId = 0
  const libraryEndpoint = computed(() => readRef(shareMode)
    ? (readRef(pendingShareId) ? `/api/shared/${encodeURIComponent(readRef(pendingShareId))}/luts` : null)
    : '/api/luts')
  const colorPreviewPresets = computed(() => workspaceLuts.value.map(lut => ({
    value: lut.id, label: lut.name, hint: `Workspace · ${lut.size}-point 3D LUT`,
  })))
  const colorPreviewSelection = computed(() => colorPreviewMode.value === 'source'
    ? 'source' : colorPreviewLut.value?.presetId || 'lut')
  const colorPreviewLoading = ref(false)
  const colorPreviewError = ref('')
  let colorPreviewLoadId = 0
  const canReturnToCommentOrigin = computed(() => commentReferenceHistory.value.length > 0)
  const commentReferenceOriginContext = computed(() => commentReferenceHistory.value.at(-1)?.context || null)

  let activityFocusCommentTimer = null
  let pdfAnnotationRequestId = 0
  let annotations = null
  let mediaComments = null
  let preserveCommentReferenceHistory = false
  let commentOriginRestoreBusy = false

  const reportError = (message, error) => onError?.(message, error)

  function applyColorPreviewLut(lut) {
    colorPreviewLut.value = lut
    colorPreviewAvailable.value = true
    colorPreviewError.value = ''
    colorPreviewMode.value = 'lut'
  }

  async function refreshColorPreviewLibrary() {
    if (!libraryEndpoint.value) return
    const loadId = ++libraryLoadId
    libraryLoading.value = true
    libraryError.value = ''
    try {
      const { data } = await api.get(libraryEndpoint.value)
      if (loadId !== libraryLoadId) return
      workspaceLuts.value = data.luts
      const activeId = colorPreviewLut.value?.presetId
      if (activeId && !data.luts.some(lut => lut.id === activeId)) {
        setColorPreviewMode('source')
        colorPreviewLut.value = null
      }
    } catch (error) {
      if (loadId !== libraryLoadId) return
      workspaceLuts.value = []
      libraryError.value = getApiErrorMessage(error, 'Could not load workspace LUTs.')
      if (colorPreviewLut.value?.presetId) {
        setColorPreviewMode('source')
        colorPreviewLut.value = null
      }
    } finally {
      if (loadId === libraryLoadId) libraryLoading.value = false
    }
  }

  function setColorPreviewMode(mode) {
    const preset = workspaceLuts.value.find(item => item.id === mode)
    if (preset) {
      const endpoint = `${libraryEndpoint.value}/${encodeURIComponent(preset.id)}`
      return loadColorPreviewLut({
        name: `${preset.id}.cube`, size: preset.byte_size,
        text: async () => (await api.get(endpoint, { responseType: 'text' })).data,
      }, preset)
    }
    colorPreviewLoadId++
    colorPreviewLoading.value = false
    if (mode === 'lut' && customColorPreviewLut.value) applyColorPreviewLut(customColorPreviewLut.value)
    else colorPreviewMode.value = 'source'
  }

  async function loadColorPreviewLut(file, preset = null) {
    if (!file) return
    const loadId = ++colorPreviewLoadId
    colorPreviewLoading.value = true
    colorPreviewError.value = ''
    try {
      if (!/\.cube$/i.test(file.name)) throw new Error('Select a .cube LUT file.')
      if (file.size > 32 * 1024 * 1024) throw new Error('The LUT file must be 32 MiB or smaller.')
      const text = await file.text()
      if (loadId !== colorPreviewLoadId) return
      const lut = parseCubeLut(text, file.name)
      if (preset) {
        if (!workspaceLuts.value.some(item => item.id === preset.id)) throw new Error('This workspace LUT is no longer available.')
        lut.name = preset.name
        lut.presetId = preset.id
      } else customColorPreviewLut.value = lut
      applyColorPreviewLut(lut)
    } catch (error) {
      if (loadId === colorPreviewLoadId) colorPreviewError.value = getApiErrorMessage(error, 'Could not read this LUT file.')
    } finally {
      if (loadId === colorPreviewLoadId) colorPreviewLoading.value = false
    }
  }

  function clearColorPreviewLut() {
    colorPreviewLoadId++
    colorPreviewLoading.value = false
    if (colorPreviewLut.value === customColorPreviewLut.value) {
      setColorPreviewMode('source')
      colorPreviewLut.value = null
    }
    customColorPreviewLut.value = null
    colorPreviewError.value = ''
  }

  function handleColorPreviewUnavailable(error) {
    colorPreviewAvailable.value = false
    colorPreviewMode.value = 'source'
    colorPreviewError.value = error?.message || 'LUT preview is unavailable in this browser.'
    reportError('LUT preview unavailable', error)
  }

  const media = useViewerMediaCore({
    currentVideo,
    videoInfo,
    shareMode,
    pendingShareId,
    shareAccessToken,
    shareAccessTokenScope,
    currentProject,
    currentTracker,
    handleStreamError: error => reportError('Stream preparation failed', error),
  })

  function hideAnnotationPreview() {
    if (mediaComments) mediaComments.showAnnotationPreview.value = false
  }

  const transport = useViewerTransport({
    videoEl,
    videoInfo,
    suppressViewerAutoplay,
    viewerAutoplayPending,
    isVideoActive: () => media.isViewingVideo.value,
    canUseNativeVideoFullscreen: () => colorPreviewMode.value === 'source',
    onNativeFullscreenBlocked: () => reportError('Turn off LUT preview to use native fullscreen on this browser.'),
    isSeekBlocked: () => annotations?.isDrawingMode.value || false,
    onPlayingTimeUpdate: hideAnnotationPreview,
    onLoadedMedia: () => annotations?.setupAnnotationCanvas(),
    onPlaybackStarted: hideAnnotationPreview,
    onUserSeek: hideAnnotationPreview,
  })

  function createCommentReferenceOrigin(comment) {
    if (!currentVideo.value) return null
    return {
      media: { ...currentVideo.value },
      sidebarTab: sidebarTab.value,
      commentId: sidebarTab.value === 'brief' ? null : comment?.id || null,
      context: getCommentReferenceOriginContext?.() || {},
    }
  }

  function rememberCommentReferenceOrigin(origin) {
    if (origin) commentReferenceHistory.value.push(origin)
  }

  // Open a file that belongs to what is open now, such as an extra of a
  // version. The back button returns to it, on the given sidebar tab.
  async function openRelatedMedia(item, { returnTab = 'comments' } = {}) {
    const origin = createCommentReferenceOrigin(null)
    if (origin) rememberCommentReferenceOrigin({ ...origin, sidebarTab: returnTab })
    const kind = getMediaKind(item)
    if (kind === 'image') openImage(item)
    else if (kind === 'pdf') openPdf(item)
    else await openVideo(item)
  }

  async function openCommentProjectReference(reference, comment) {
    const projectId = readRef(currentProject)?.id
    if (!projectId || !reference?.target_id) return
    if (['folder', 'shot', 'tracker', 'page'].includes(reference.target_type)) {
      const origin = createCommentReferenceOrigin(comment)
      rememberCommentReferenceOrigin(origin)
      preserveCommentReferenceHistory = true
      try {
        dismissCurrentMedia({ preserveCommentHistory: true })
        const opened = await onOpenProjectReference?.(reference)
        if (opened === false) await returnToCommentOrigin()
      } finally {
        preserveCommentReferenceHistory = false
      }
      return
    }
    if (reference.target_type !== 'media_asset') return

    if (reference.kind === 'file') {
      windowTarget?.open?.(
        `/api/horizons/projects/${projectId}/media-assets/${reference.target_id}/file`,
        '_blank',
        'noopener',
      )
      return
    }

    try {
      const { data } = await api.get(`/api/horizons/projects/${projectId}/media-assets/${reference.target_id}/file-info`)
      const item = normalizeMediaEntity({
        ...data,
        name: data.name || reference.name,
        path: data.path || data.file_path,
        file_path: data.file_path || data.path,
        media_asset_id: reference.target_id,
        horizons_media_asset_id: reference.target_id,
        version_id: null,
        horizons_shot_version_id: null,
        media_entity_type: 'media_asset',
        media_entity_id: reference.target_id,
        media_entity_key: `asset:${reference.target_id}`,
        _projectId: projectId,
        _projectFile: true,
      })
      if (item?.is_image || item?.is_pdf || item?.is_video || item?.is_model) {
        rememberCommentReferenceOrigin(createCommentReferenceOrigin(comment))
        if (item.is_image) openImage(item)
        else if (item.is_pdf) openPdf(item)
        else await openVideo(item)
      } else {
        windowTarget?.open?.(`/api/horizons/projects/${projectId}/media-assets/${reference.target_id}/file`, '_blank', 'noopener')
      }
    } catch (error) {
      reportError('Failed to open project attachment', error)
    }
  }

  annotations = useViewerAnnotationOverlay({
    videoEl,
    videoContainer,
    imageStage,
    currentTime: transport.currentTime,
    isPlaying: transport.isPlaying,
    isViewingVideo: media.isViewingVideo,
    isViewingImage: media.isViewingImage,
    isViewingPdf: media.isViewingPdf,
    isViewingModel: media.isViewingModel,
    getModelView: () => modelViewer.value?.captureView(),
    getModelRect: () => modelViewer.value?.getViewportRect(),
    onAnnotationStart: () => modelViewer.value?.pause(),
    videoInfo,
    onAnnotationPreviewVisibilityChange: visible => {
      if (mediaComments) mediaComments.showAnnotationPreview.value = visible
    },
    windowTarget,
    documentTarget,
  })

  async function focusPdfCommentWithAnnotation(comment) {
    const annotationData = comment?.annotation_data
    if (!annotationData || isSafePngDataUrl(annotationData)) {
      annotations.requestPdfFocus(comment)
      return
    }
    if (typeof annotationData !== 'string' || !/^\/api\/comments\/\d+\/annotation\.png(?:\?.*)?$/.test(annotationData)) {
      annotations.requestPdfFocus(comment)
      return
    }
    const requestId = ++pdfAnnotationRequestId
    annotations.requestPdfFocus(comment)
    try {
      const response = await fetch(annotationData, { credentials: 'same-origin' })
      if (!response.ok || requestId !== pdfAnnotationRequestId || !media.isViewingPdf.value) return
      const blob = await response.blob()
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '')
        reader.onerror = () => reject(reader.error)
        reader.readAsDataURL(blob)
      })
      if (requestId !== pdfAnnotationRequestId || !media.isViewingPdf.value || !isSafePngDataUrl(dataUrl)) return
      comment.annotation_data = dataUrl
      annotations.requestPdfFocus({ ...comment, annotation_data: dataUrl })
    } catch {
      // Best-effort lazy annotation hydration for PDF comments.
    }
  }

  function seekToComment(comment) {
    frames.setFrameCaptureComment(comment)
    void focusViewerCommentCard(comment?.id)
    if (media.isViewingPdf.value) {
      void focusPdfCommentWithAnnotation(comment)
      return
    }

    if (media.isViewingModel.value) {
      void modelViewer.value?.focusComment(comment)
      return
    }
    const video = videoEl.value
    if (!video) return
    transport.disableLoopForUserSeek()
    video.currentTime = transport.clampSeekTime(Number(comment?.timestamp))
    video.pause()
    if (comment?.annotation_data) {
      mediaComments.showAnnotationFromData(comment.annotation_data)
    } else {
      annotations.clearAnnotationPreview()
    }
  }

  mediaComments = useMediaComments({
    shareMode,
    shareAllowDownload,
    pendingShareId,
    shareAccessToken,
    shareAccessTokenScope,
    currentVideo,
    currentTime: transport.currentTime,
    isViewingImage: media.isViewingImage,
    isViewingPdf: media.isViewingPdf,
    previewCanvas: annotations.previewCanvas,
    videoEl,
    pendingAnnotation: annotations.pendingAnnotation,
    pendingAnnotationTimestamp: annotations.pendingAnnotationTimestamp,
    pendingAnnotationTarget: annotations.pendingAnnotationTarget,
    getModelView: () => media.isViewingModel.value ? modelViewer.value?.captureView() : null,
    currentProject: () => readRef(currentProject),
    currentTracker: () => readRef(currentTracker),
    currentUser: () => readRef(currentUser),
    getShotVersions,
    handleError: reportError,
    onTrackerActivityChanged,
    onCommentCountsLoaded,
    rememberPausedTime: transport.rememberPausedTime,
    setupAnnotationCanvas: annotations.setupAnnotationCanvas,
    clearAnnotationPreview: annotations.clearAnnotationPreview,
    clearPendingAnnotation: annotations.clearPendingAnnotation,
    seekToComment,
    onOpenProjectReference: openCommentProjectReference,
  })

  const currentFrame = computed(() => (
    Math.floor(transport.currentTime.value * (videoInfo.value.fps || 24))
  ))

  const frames = useViewerFrameActions({
    videoEl,
    currentTime: transport.currentTime,
    currentFrame,
    videoInfo,
    isViewingVideo: media.isViewingVideo,
    currentMedia: media.currentMedia,
    currentProject,
    comments: mediaComments.comments,
    annotationCanvas: annotations.annotationCanvas,
    previewCanvas: annotations.previewCanvas,
    showAnnotationPreview: mediaComments.showAnnotationPreview,
    colorPreviewMode,
    colorPreviewLut,
    shareMode,
    getFallbackSourceName: getFallbackFrameSourceName,
    triggerBlobDownload,
    onThumbnailUpdated: (target, token) => {
      if (currentVideo.value) {
        currentVideo.value = {
          ...currentVideo.value,
          thumbnail_refresh_token: token,
          _thumbnailCacheBust: token,
        }
      }
      onThumbnailUpdated?.(target, token)
    },
  })

  const mediaUnavailable = computed(() => (
    media.currentMedia.value?.exists === false || videoInfo.value?.exists === false
  ))
  const stream = useViewerStreamEngine({
    videoEl,
    videoManifestUrl: media.videoManifestUrl,
    duration: transport.duration,
    streamPreparing: media.streamPreparing,
    streamProgress: media.streamProgress,
    isViewingVideo: media.isViewingVideo,
    mediaUnavailable,
    suppressViewerAutoplay,
    handleStreamError: error => reportError('Playback failed', error),
  })

  const sidebarTabs = computed(() => [
    { value: 'comments', label: 'Comments', icon: '#icon-comment', count: mediaComments.comments.value.length },
    { value: 'info', label: 'File info', icon: '#icon-info' },
  ])
  const canShowToolbar = computed(() => (
    media.isViewingVideo.value && !mediaUnavailable.value && !media.streamPreparing.value
  ))

  function enrichProjectMedia(mediaInput, kind, { normalize = false } = {}) {
    const source = normalize ? normalizeMediaEntity(mediaInput) : mediaInput
    const projectFile = source?._projectFile ?? media.isProjectScopedPath(source?.path)
    const projectId = source?._projectId ?? (projectFile ? readRef(currentProject)?.id : null)
    return {
      ...source,
      ...(kind === 'video' ? { is_image: false } : {}),
      ...(kind === 'image' ? { is_image: true } : {}),
      ...(kind === 'pdf' ? { is_pdf: true } : {}),
      _projectFile: projectFile,
      _projectId: projectId,
    }
  }

  async function loadMediaInfo(mediaInput) {
    const requestKey = getViewerMediaRequestKey(mediaInput)
    try {
      const shareId = shareMode?.value ? pendingShareId?.value : null
      const url = resolveViewerMediaInfoRequest(mediaInput, {
        shareId,
        credential: shareId ? getShareCredential({ shareId }) : {},
      })
      const { data } = await api.get(url)
      if (requestKey !== getViewerMediaRequestKey(currentVideo.value)) return

      const merged = { ...emptyMediaInfo(), ...data }
      const rawSize = merged.size ?? merged.file_size ?? merged.fileSize ?? merged.file_size_bytes
      if (!merged.size_formatted && Number.isFinite(rawSize) && rawSize > 0) {
        merged.size_formatted = formatSizeBytes(rawSize)
      }

      if (currentVideo.value && !currentVideo.value.size_formatted && merged.size_formatted) {
        currentVideo.value.size_formatted = merged.size_formatted
      }
      if (currentVideo.value) {
        if (!currentVideo.value.media_asset_id && merged.media_asset_id) currentVideo.value.media_asset_id = merged.media_asset_id
        if (!currentVideo.value.horizons_media_asset_id && merged.media_asset_id) currentVideo.value.horizons_media_asset_id = merged.media_asset_id
        if (currentVideo.value.media_entity_type !== 'media_asset') {
          if (!currentVideo.value.version_id && merged.horizons_shot_version_id) currentVideo.value.version_id = merged.horizons_shot_version_id
          if (!currentVideo.value.horizons_shot_version_id && merged.horizons_shot_version_id) currentVideo.value.horizons_shot_version_id = merged.horizons_shot_version_id
        }
      }
      videoInfo.value = merged
    } catch (error) {
      console.error('Failed to load media info')
      if (requestKey === getViewerMediaRequestKey(currentVideo.value)) {
        videoInfo.value = emptyMediaInfo()
      }
    }
  }

  async function openVideo(item) {
    const viewerItem = enrichProjectMedia(item, getMediaKind(item), { normalize: true })
    if (!viewerItem?.path) {
      console.error('openVideo called with an invalid item')
      return
    }

    mediaComments.resetMediaCommentState()
    annotations.resetPdfAnnotationState()
    transport.resetForMediaOpen()
    currentVideo.value = viewerItem
    media.streamProgress.value = 0
    viewerAutoplayPending.value = !viewerItem.is_model
    modelReady.value = false
    videoInfo.value = emptyMediaInfo()

    await Promise.all([
      media.checkStreamStatus(viewerItem),
      viewerItem.is_model ? Promise.resolve() : loadMediaInfo(viewerItem),
      mediaComments.loadComments(),
    ])
  }

  function openImage(item) {
    const viewerItem = enrichProjectMedia(item, 'image')
    mediaComments.resetMediaCommentState()
    transport.lastPausedTime.value = null
    media.clearStreamPolling()
    annotations.resetPdfAnnotationState()
    currentVideo.value = viewerItem
    media.streamPreparing.value = false
    media.streamProgress.value = 0
    void loadMediaInfo(item)
    void mediaComments.loadComments()
  }

  function openPdf(item) {
    const viewerItem = enrichProjectMedia(item, 'pdf')
    mediaComments.resetMediaCommentState()
    transport.lastPausedTime.value = null
    media.clearStreamPolling()
    annotations.resetPdfAnnotationState()
    currentVideo.value = viewerItem
    media.streamPreparing.value = false
    media.streamProgress.value = 0
    videoInfo.value = { extension: 'pdf', size_formatted: viewerItem.size_formatted }
    void mediaComments.loadComments()
  }

  function dismissCurrentMedia({ preserveCommentHistory = false } = {}) {
    pdfAnnotationRequestId += 1
    if (!preserveCommentHistory && !preserveCommentReferenceHistory) {
      commentReferenceHistory.value = []
    }
    media.clearStreamPolling()
    media.streamPreparing.value = false
    media.streamProgress.value = 0
    currentVideo.value = null
    viewerAutoplayPending.value = false
    videoInfo.value = emptyMediaInfo()
    frames.frameCaptureCommentId.value = null
    transport.resetPlaybackState()
    sidebarTab.value = 'comments'
    annotations.resetPdfAnnotationState()
    mediaComments.resetMediaCommentState()
    onMediaDismissed?.()
  }

  async function returnToCommentOrigin() {
    if (commentOriginRestoreBusy) return false
    const origin = commentReferenceHistory.value.at(-1)
    if (!origin?.media) return false

    commentOriginRestoreBusy = true
    preserveCommentReferenceHistory = true
    try {
      const restored = await onRestoreCommentReferenceOrigin?.(origin)
      if (restored === false) throw new Error('The original review context is no longer available')

      const kind = getMediaKind(origin.media)
      if (kind === 'image') openImage(origin.media)
      else if (kind === 'pdf') openPdf(origin.media)
      else if (kind === 'video' || kind === 'model') await openVideo(origin.media)
      else throw new Error('The original media can no longer be opened')

      sidebarTab.value = origin.sidebarTab || 'comments'
      if (origin.commentId) await focusMediaComment(origin.commentId)
      commentReferenceHistory.value.pop()
      return true
    } catch (error) {
      reportError('Failed to return to the original comment', error)
      return false
    } finally {
      preserveCommentReferenceHistory = false
      commentOriginRestoreBusy = false
    }
  }

  function closeViewer() {
    if (isCloseLocked()) return
    const filePath = currentVideo.value?.path || ''
    dismissCurrentMedia()
    onViewerClosed?.({ filePath, shareRoot: shareRoot?.value || '' })
  }

  function handleCommentClick(comment) {
    frames.setFrameCaptureComment(comment)
    mediaComments.handleCommentClick(comment)
  }

  function handleVideoContainerClick() {
    if (annotations.consumeViewerClickSuppression() || annotations.isDrawingMode.value) return
    transport.togglePlay()
  }

  function setVideoElRef(element) {
    videoEl.value = element
  }

  function setVideoContainerRef(element) {
    videoContainer.value = element
  }

  function setImageStageRef(element) {
    imageStage.value = element
  }

  function onImageLoaded() {
    annotations.setupAnnotationCanvas()
  }

  function formatTimecode(seconds) {
    return formatTimecodeWithFrames(seconds, videoInfo.value.fps || 24)
  }

  function handleViewerKeydown(event, { disabled = false } = {}) {
    if (disabled || event.defaultPrevented || !currentVideo.value || !videoEl.value) return false
    if (event.target?.closest?.('textarea, input, [role="tab"], [role="tabpanel"]')) return false
    const oneFrame = 1 / (videoInfo.value.fps || 24)
    if (event.code === 'Space') {
      event.preventDefault()
      transport.togglePlay()
      return true
    }
    if (event.code === 'ArrowLeft' || event.code === 'ArrowRight') {
      event.preventDefault()
      const direction = event.code === 'ArrowLeft' ? -1 : 1
      const distance = event.shiftKey ? 1 : oneFrame
      transport.seekVideo((videoEl.value.currentTime || 0) + (direction * distance))
      return true
    }
    return false
  }

  function escapeSelectorValue(value) {
    const text = String(value || '')
    return windowTarget?.CSS?.escape ? windowTarget.CSS.escape(text) : text.replace(/["\\]/g, '\\$&')
  }

  async function focusViewerCommentCard(commentId, { scroll = true } = {}) {
    const normalizedCommentId = String(commentId || '').trim()
    if (!normalizedCommentId) return
    sidebarTab.value = 'comments'
    activityFocusCommentId.value = normalizedCommentId

    if (activityFocusCommentTimer) windowTarget?.clearTimeout?.(activityFocusCommentTimer)
    activityFocusCommentTimer = windowTarget?.setTimeout?.(() => {
      if (activityFocusCommentId.value === normalizedCommentId) activityFocusCommentId.value = null
      activityFocusCommentTimer = null
    }, 2600) || null

    if (!scroll) return
    await nextTick()
    const scrollToComment = () => {
      const selector = `[data-comment-id="${escapeSelectorValue(normalizedCommentId)}"]`
      documentTarget?.querySelector?.(selector)?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
    }
    if (windowTarget?.requestAnimationFrame) windowTarget.requestAnimationFrame(scrollToComment)
    else scrollToComment()
  }

  async function focusMediaComment(commentId) {
    const normalizedCommentId = String(commentId || '').trim()
    if (!normalizedCommentId || !currentVideo.value?.path) return
    await mediaComments.loadComments()
    await nextTick()
    await new Promise(resolve => {
      if (windowTarget?.requestAnimationFrame) windowTarget.requestAnimationFrame(resolve)
      else resolve()
    })
    const comment = flattenViewerComments(mediaComments.comments.value)
      .find(item => String(item?.id || '') === normalizedCommentId)
    if (comment) handleCommentClick(comment)
    await focusViewerCommentCard(normalizedCommentId)
  }

  function cleanup() {
    setColorPreviewMode('source')
    clearColorPreviewLut()
    colorPreviewLut.value = null
    libraryLoadId++
    workspaceLuts.value = []
    libraryLoading.value = false
    libraryError.value = ''
    if (activityFocusCommentTimer) {
      windowTarget?.clearTimeout?.(activityFocusCommentTimer)
      activityFocusCommentTimer = null
    }
    media.clearStreamPolling()
    annotations.cleanupCanvasResize()
    transport.stopSmoothProgress()
  }

  // App creates the session after this controller; read its lazy getter after setup.
  onMounted(() => {
    watch([libraryEndpoint, () => readRef(currentUser)?.id], () => {
      setColorPreviewMode('source')
      colorPreviewLut.value = null
      customColorPreviewLut.value = null
      libraryLoadId++
      workspaceLuts.value = []
      libraryLoading.value = false
      libraryError.value = ''
    }, { flush: 'sync' })
  })

  watch(media.currentMedia, () => {
    frames.frameCaptureCommentId.value = null
    onMediaChanged?.(media.currentMedia.value)
  })
  // The clock ticks 60×/s during playback and the staleness check walks the
  // comment tree, so gate it to ~4Hz — the cadence timeupdate provides anyway.
  let lastFrameCaptureStaleCheck = 0
  watch(transport.currentTime, () => {
    const now = Date.now()
    if (now - lastFrameCaptureStaleCheck < 250) return
    lastFrameCaptureStaleCheck = now
    frames.clearFrameCaptureCommentIfStale()
  })

  if (getCurrentScope()) onScopeDispose(cleanup)

  return Object.freeze({
    state: Object.freeze({
      currentVideo,
      currentMedia: media.currentMedia,
      videoInfo,
      mediaInfo: media.mediaInfo,
      videoEl,
      videoContainer,
      imageStage,
      modelViewer,
      modelReady,
      currentFrame,
      mediaUnavailable,
      sidebarTab,
      sidebarTabs,
      sidebarTabVariant: 'rail',
      activityFocusCommentId,
      canReturnToCommentOrigin,
      commentReferenceOriginContext,
      canShowToolbar,
    }),
    media: Object.freeze({
      isViewingImage: media.isViewingImage,
      isViewingPdf: media.isViewingPdf,
      isViewingModel: media.isViewingModel,
      isViewingVideo: media.isViewingVideo,
      mediaStreamUrl: media.mediaStreamUrl,
      videoManifestUrl: media.videoManifestUrl,
      resolveViewerMediaRoutes: media.resolveViewerMediaRoutes,
      getThumbnailUrl: media.getThumbnailUrl,
      getScrubPreviewUrl: media.getScrubPreviewUrl,
      isProjectRenderPath: media.isProjectRenderPath,
      isProjectScopedPath: media.isProjectScopedPath,
      getProjectThumbnailUrl: media.getProjectThumbnailUrl,
      getProjectFolderThumbnailUrl: media.getProjectFolderThumbnailUrl,
      bumpProjectHeaderThumbnailRefresh: media.bumpProjectHeaderThumbnailRefresh,
      currentProjectHeaderThumbnailUrl: media.currentProjectHeaderThumbnailUrl,
      currentProjectDeliveryThumbnailUrl: media.currentProjectDeliveryThumbnailUrl,
      getProjectFileThumbnailUrl: media.getProjectFileThumbnailUrl,
      openVideo,
      openImage,
      openPdf,
      openRelatedMedia,
      loadMediaInfo,
      dismissCurrentMedia,
      closeViewer,
      returnToCommentOrigin,
    }),
    stream: Object.freeze({
      preparing: media.streamPreparing,
      showPreparingOverlay: media.showStreamPreparingOverlay,
      progress: media.streamProgress,
      clearPolling: media.clearStreamPolling,
      checkStatus: media.checkStreamStatus,
      getInterval: media.getStreamInterval,
      qualityOptions: stream.qualityOptions,
      selectedQuality: stream.selectedQuality,
      selectedQualityLabel: stream.selectedQualityLabel,
      scrubPreviewSourceUrl: stream.scrubPreviewSourceUrl,
      setQuality: stream.setStreamQuality,
    }),
    transport,
    annotations,
    comments: mediaComments,
    frames,
    colorPreview: Object.freeze({
      mode: colorPreviewMode,
      available: colorPreviewAvailable,
      lut: colorPreviewLut,
      customLut: customColorPreviewLut,
      presets: colorPreviewPresets,
      libraryLoading,
      libraryError,
      refreshLibrary: refreshColorPreviewLibrary,
      selection: colorPreviewSelection,
      loading: colorPreviewLoading,
      error: colorPreviewError,
      load: loadColorPreviewLut,
      clear: clearColorPreviewLut,
      setMode: setColorPreviewMode,
      handleUnavailable: handleColorPreviewUnavailable,
    }),
    actions: Object.freeze({
      setVideoElRef,
      setVideoContainerRef,
      setImageStageRef,
      setModelViewerRef: viewer => { modelViewer.value = viewer },
      onModelLoaded: info => {
        modelReady.value = true
        videoInfo.value = { ...videoInfo.value, ...info }
      },
      onModelTime: time => { transport.currentTime.value = time },
      onModelAnnotation: data => {
        if (data) mediaComments.showAnnotationFromData(data)
        else annotations.clearAnnotationPreview()
      },
      onImageLoaded,
      handleVideoContainerClick,
      handleCommentClick,
      seekToComment,
      focusViewerCommentCard,
      focusMediaComment,
      handleViewerKeydown,
      formatTimecode,
      cleanup,
    }),
  })
}
