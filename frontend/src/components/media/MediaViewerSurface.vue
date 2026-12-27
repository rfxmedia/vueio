<template>
  <div
    class="player-main"
    :class="[playerMainClass, { 'is-stream-preparing': isViewingVideo && showStreamPreparingOverlay }]"
  >
    <div v-if="isViewingVideo && showStreamPreparingOverlay" class="stream-overlay">
      <div class="stream-box">
        <div class="progress-ring"><svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="45"/><circle class="fg" cx="50" cy="50" r="45" :style="`stroke-dashoffset: ${283 - (283 * streamProgress / 100)}`"/></svg><span class="progress-text">{{ Math.round(streamProgress) }}%</span></div>
        <h3>Preparing preview…</h3><p>Playback starts when the preview is ready.</p>
      </div>
    </div>

    <div v-else class="video-container" :ref="setVideoContainerElement" :style="imageFrameStyle" @click="handleContainerClick">
      <div v-if="mediaUnavailable" class="media-unavailable" role="status">
        <svg class="icon"><use href="#icon-file" /></svg>
        <h3>Version unavailable</h3>
        <p>The source file was deleted or replaced. Its tracker notes and comments remain available.</p>
      </div>
      <MediaModelViewer
        v-else-if="isViewingModel"
        :key="mediaStreamUrl"
        :ref="setModelViewerRef"
        :source-url="mediaStreamUrl"
        :is-drawing-mode="isDrawingMode"
        :show-annotation-preview="showAnnotationPreview"
        :comments="comments"
        :start-pointer-drawing="startPointerDrawing"
        :move-pointer-drawing="movePointerDrawing"
        :finish-pointer-drawing="finishPointerDrawing"
        :set-annotation-canvas-ref="setAnnotationCanvasRef"
        :set-preview-canvas-ref="setPreviewCanvasRef"
        @loaded="onModelLoaded"
        @time="onModelTime"
        @annotation="onModelAnnotation"
        @click.stop
      />
      <MediaPdfViewer
        v-else-if="isViewingPdf"
        :source-url="mediaStreamUrl"
        :file-name="currentMedia?.name || currentMedia?.path?.split('/').pop() || ''"
        :comments="comments"
        :is-drawing-mode="isDrawingMode"
        :focus-request="pdfFocusRequest"
        :start-pointer-drawing="startPointerDrawing"
        :move-pointer-drawing="movePointerDrawing"
        :finish-pointer-drawing="finishPointerDrawing"
        :on-activate-annotation-canvas="onActivateAnnotationCanvas"
        :on-annotation-target-change="onPdfAnnotationTargetChange"
        :on-loaded="onPdfLoaded"
        :on-download="onDownloadCurrentMedia"
        :on-comment-select="onPdfCommentSelect"
      />
      <div
        v-else
        ref="mediaShellRef"
        class="viewer-image-shell"
        :class="mediaShellClass"
        @wheel.stop="handleMediaWheel"
        @mousedown.stop="handleMediaPointerDown"
        @dblclick.stop="handleMediaDoubleClick"
        @touchstart="handleMediaTouchStart"
        @touchmove="handleMediaTouchMove"
        @touchend="handleMediaTouchEnd"
        @touchcancel="handleMediaTouchEnd"
        @gesturestart.prevent="handleMediaGestureStart"
        @gesturechange.prevent="handleMediaGestureChange"
        @gestureend.prevent="handleMediaGestureEnd"
      >
        <div
          :ref="setMediaStageElement"
          class="viewer-image-stage"
          :class="{ 'is-video-stage': !isViewingImage }"
          :style="mediaStageStyle"
        >
          <img
            v-if="isViewingImage"
            ref="imageElementRef"
            :src="mediaStreamUrl"
            :alt="currentMedia?.name || ''"
            class="viewer-image"
            :class="{ 'is-color-previewed': colorPreviewReady }"
            draggable="false"
            @dragstart.prevent
            @load="handleImageLoad"
          />
          <video
            v-else
            :ref="setVideoElement"
            :muted="playerMuted"
            :loop="nativeVideoLoop"
            :poster="videoPosterUrl || undefined"
            draggable="false"
            @dragstart.prevent
            @timeupdate="handleVideoTimeUpdate"
            @loadedmetadata="handleVideoLoadedMetadata"
            @loadeddata="scheduleColorPreviewFrame"
            @canplay="handleVideoCanPlay"
            @ended="handleVideoEnded"
            @play="handleVideoPlay"
            @pause="handleVideoPause"
            @seeked="handleVideoSeeked"
            playsinline
            webkit-playsinline
            preload="metadata"
          ></video>

          <canvas
            ref="colorPreviewCanvasRef"
            class="video-color-preview-canvas"
            :class="{ 'image-color-preview-canvas': isViewingImage, 'is-visible': colorPreviewReady }"
            aria-hidden="true"
            @webglcontextlost.prevent="handleColorPreviewContextLost"
          ></canvas>

          <canvas
            :ref="setAnnotationCanvasRef"
            class="annotation-canvas"
            :class="{ 'drawing-mode': isDrawingMode }"
            @pointerdown="startPointerDrawing"
            @pointermove="movePointerDrawing"
            @pointerup="finishPointerDrawing"
            @pointercancel="finishPointerDrawing"
          ></canvas>

          <canvas
            :ref="setPreviewCanvasRef"
            class="annotation-preview-canvas"
            :class="{ visible: showAnnotationPreview }"
          ></canvas>
        </div>

        <div
          v-if="canUseMediaZoom"
          class="viewer-zoom-controls"
          :class="{ 'is-zoomed': isMediaZoomed }"
          role="group"
          aria-label="Zoom controls"
          @click.stop
          @mousedown.stop
          @dblclick.stop
          @touchstart.stop
          @wheel.stop
        >
          <button
            type="button"
            class="viewer-zoom-btn"
            aria-label="Zoom out"
            title="Zoom out (-)"
            :disabled="!isMediaZoomed"
            @click="stepMediaZoom(-1)"
          >
            <span aria-hidden="true">−</span>
          </button>
          <button
            type="button"
            class="viewer-zoom-readout"
            :aria-label="isMediaZoomed ? `Reset zoom (${zoomPercentLabel})` : 'Zoom at 100%'"
            :title="isMediaZoomed ? 'Reset zoom (0 or F)' : 'Scroll or pinch to zoom'"
            :disabled="!isMediaZoomed"
            @click="resetMediaTransform({ animate: true })"
          >
            {{ zoomPercentLabel }}
          </button>
          <button
            type="button"
            class="viewer-zoom-btn"
            aria-label="Zoom in"
            title="Zoom in (+)"
            :disabled="mediaScale >= MAX_MEDIA_SCALE - 0.001"
            @click="stepMediaZoom(1)"
          >
            <span aria-hidden="true">+</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { clamp } from '../../utils/math'
import { createVideoColorPreviewRenderer, isVideoColorPreviewActive } from '../../lib/videoColorPreview'

const MediaModelViewer = defineAsyncComponent(() => import('./MediaModelViewer.vue'))
const MediaPdfViewer = defineAsyncComponent(() => import('./MediaPdfViewer.vue'))

const props = defineProps({
  playerMainClass: { type: [String, Array, Object], default: '' },
  isViewingImage: { type: Boolean, default: false },
  isViewingPdf: { type: Boolean, default: false },
  isViewingModel: { type: Boolean, default: false },
  setModelViewerRef: { type: Function, default: null },
  onModelLoaded: { type: Function, default: null },
  onModelTime: { type: Function, default: null },
  onModelAnnotation: { type: Function, default: null },
  isViewingVideo: { type: Boolean, default: false },
  enableImageDesktopNavigation: { type: Boolean, default: false },
  streamPreparing: { type: Boolean, default: false },
  showStreamPreparingOverlay: { type: Boolean, default: false },
  streamProgress: { type: Number, default: 0 },
  mediaStreamUrl: { type: String, default: '' },
  videoPosterUrl: { type: String, default: '' },
  mediaUnavailable: { type: Boolean, default: false },
  currentMedia: { type: Object, default: null },
  comments: { type: Array, default: () => [] },
  playerMuted: { type: Boolean, default: false },
  nativeVideoLoop: { type: Boolean, default: false },
  isDrawingMode: { type: Boolean, default: false },
  showAnnotationPreview: { type: Boolean, default: false },
  colorPreviewMode: { type: String, default: 'source' },
  colorPreviewLut: { type: Object, default: null },
  pdfFocusRequest: { type: Object, default: null },
  onPdfLoaded: { type: Function, default: null },
  onPdfAnnotationTargetChange: { type: Function, default: null },
  onActivateAnnotationCanvas: { type: Function, default: null },
  onDownloadCurrentMedia: { type: Function, default: null },
  onPdfCommentSelect: { type: Function, default: null },
  handleVideoContainerClick: { type: Function, required: true },
  onImageLoaded: { type: Function, required: true },
  onTimeUpdate: { type: Function, required: true },
  onLoaded: { type: Function, required: true },
  onVideoCanPlay: { type: Function, required: true },
  onVideoEnded: { type: Function, required: true },
  onVideoPlay: { type: Function, required: true },
  onVideoPause: { type: Function, required: true },
  onVideoSeeked: { type: Function, required: true },
  startPointerDrawing: { type: Function, required: true },
  movePointerDrawing: { type: Function, required: true },
  finishPointerDrawing: { type: Function, required: true },
  setVideoContainerRef: { type: Function, required: true },
  setVideoElRef: { type: Function, required: true },
  setImageStageRef: { type: Function, required: true },
  setAnnotationCanvasRef: { type: Function, required: true },
  setPreviewCanvasRef: { type: Function, required: true },
  onColorPreviewUnavailable: { type: Function, default: null },
})

const MAX_MEDIA_SCALE = 8
const ZOOM_STEPS = [1, 1.25, 1.5, 2, 2.5, 3, 4, 6, MAX_MEDIA_SCALE]
const DRAG_THRESHOLD_PX = 4

const mediaShellRef = ref(null)
const mediaStageRef = ref(null)
const imageElementRef = ref(null)
const videoElementRef = ref(null)
const videoContainerElementRef = ref(null)
const colorPreviewCanvasRef = ref(null)
const colorPreviewReady = ref(false)
const mediaScale = ref(1)
const mediaPanX = ref(0)
const mediaPanY = ref(0)
const isMediaDragging = ref(false)
const isZoomAnimating = ref(false)
const imageAspect = ref(0)

let isPointerTracking = false
let dragMoved = false
let dragStartX = 0
let dragStartY = 0
let dragOriginX = 0
let dragOriginY = 0
let gestureScaleOrigin = 1
let isNativeGestureActive = false
let dragBounds = null
let pendingDragPoint = null
let mediaDragFrame = 0
let mediaResizeFrame = 0
let wheelFrame = 0
let wheelMetricsTimer = 0
let cachedWheelMetrics = null
let pendingWheelPanX = 0
let pendingWheelPanY = 0
let pendingWheelZoomFactor = 1
let hasPendingWheelZoom = false
let pendingWheelClientX = 0
let pendingWheelClientY = 0
let gestureFrame = 0
let pendingGestureEvent = null
let gestureMetrics = null
let zoomAnimationTimer = 0
let suppressClickUntil = 0
let touchPinchState = null
let touchPanState = null
let colorPreviewRenderer = null
let colorPreviewFrameHandle = 0
let colorPreviewFallbackFrame = 0
let colorPreviewResizeFrame = 0
let colorPreviewResizeObserver = null
let cachedContainerWidth = 0
let cachedContainerHeight = 0

const colorPreviewActive = computed(() => isVideoColorPreviewActive(props.colorPreviewMode) && !!props.colorPreviewLut)

function setVideoElement(element) {
  cancelColorPreviewFrame()
  videoElementRef.value = element || null
  props.setVideoElRef(element)
  if (!element) {
    colorPreviewReady.value = false
    destroyColorPreviewRenderer()
    return
  }
  if (colorPreviewActive.value) scheduleColorPreviewFrame()
}

function setVideoContainerElement(element) {
  videoContainerElementRef.value = element || null
  props.setVideoContainerRef(element)
  colorPreviewResizeObserver?.disconnect()
  colorPreviewResizeObserver = null
  cachedContainerWidth = Number(element?.clientWidth || 0)
  cachedContainerHeight = Number(element?.clientHeight || 0)
  invalidateInteractionMetrics()
  if (element && typeof ResizeObserver !== 'undefined') {
    colorPreviewResizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0]
      const width = Number(entry?.contentRect?.width ?? element.clientWidth ?? 0)
      const height = Number(entry?.contentRect?.height ?? element.clientHeight ?? 0)
      if (width > 0) cachedContainerWidth = width
      if (height > 0) cachedContainerHeight = height
      invalidateInteractionMetrics()
      scheduleColorPreviewResize()
      scheduleMediaPanClamp()
    })
    colorPreviewResizeObserver.observe(element)
  }
}

function invalidateInteractionMetrics() {
  cachedWheelMetrics = null
  gestureMetrics = null
  if (wheelMetricsTimer) {
    window.clearTimeout(wheelMetricsTimer)
    wheelMetricsTimer = 0
  }
}

function destroyColorPreviewRenderer() {
  const renderer = colorPreviewRenderer
  colorPreviewRenderer = null
  renderer?.destroy()
}

function cancelColorPreviewFrame() {
  const video = videoElementRef.value
  if (colorPreviewFrameHandle && video?.cancelVideoFrameCallback) {
    video.cancelVideoFrameCallback(colorPreviewFrameHandle)
  }
  if (colorPreviewFallbackFrame) window.cancelAnimationFrame(colorPreviewFallbackFrame)
  if (colorPreviewResizeFrame) window.cancelAnimationFrame(colorPreviewResizeFrame)
  colorPreviewFrameHandle = 0
  colorPreviewFallbackFrame = 0
  colorPreviewResizeFrame = 0
}

function getColorPreviewRenderSize() {
  if (props.isViewingImage) {
    const image = imageElementRef.value
    const scale = Math.min(1, 2560 / Math.max(image.naturalWidth, image.naturalHeight))
    return {
      width: Math.max(1, Math.round(image.naturalWidth * scale)),
      height: Math.max(1, Math.round(image.naturalHeight * scale)),
    }
  }
  const video = videoElementRef.value
  const container = videoContainerElementRef.value
  const sourceWidth = Math.max(1, Number(video?.videoWidth || 1))
  const sourceHeight = Math.max(1, Number(video?.videoHeight || 1))
  const containerWidth = Math.max(1, Number(cachedContainerWidth || container?.clientWidth || sourceWidth))
  const containerHeight = Math.max(1, Number(cachedContainerHeight || container?.clientHeight || sourceHeight))
  const sourceAspect = sourceWidth / sourceHeight
  const displayWidth = sourceAspect >= containerWidth / containerHeight
    ? containerWidth
    : containerHeight * sourceAspect
  const pixelRatio = Math.min(2, Math.max(1, Number(window.devicePixelRatio || 1)))
  const requestedWidth = Math.min(sourceWidth, Math.round(displayWidth * mediaScale.value * pixelRatio))
  const scale = Math.min(1, 2560 / requestedWidth)
  const width = Math.max(1, Math.round(requestedWidth * scale))
  return {
    width,
    height: Math.max(1, Math.round(width / sourceAspect)),
  }
}

function ensureColorPreviewRenderer() {
  if (colorPreviewRenderer) return colorPreviewRenderer
  colorPreviewRenderer = createVideoColorPreviewRenderer(colorPreviewCanvasRef.value)
  return colorPreviewRenderer
}

function renderColorPreviewFrame() {
  if (!colorPreviewActive.value) return false
  const source = props.isViewingImage ? imageElementRef.value : videoElementRef.value
  if (!source || (props.isViewingImage
    ? !source.complete || !source.naturalWidth
    : Number(source.readyState || 0) < 2)) return false
  try {
    const size = getColorPreviewRenderSize()
    const rendered = ensureColorPreviewRenderer().render(
      source,
      props.colorPreviewLut,
      size.width,
      size.height,
    )
    if (rendered) colorPreviewReady.value = true
    return rendered
  } catch (error) {
    handleColorPreviewFailure(error)
    return false
  }
}

function requestColorPreviewFrame() {
  const video = videoElementRef.value
  if (!props.isViewingVideo || !colorPreviewActive.value || !video || video.paused || video.ended) return
  if (typeof video.requestVideoFrameCallback === 'function') {
    colorPreviewFrameHandle = video.requestVideoFrameCallback(() => {
      colorPreviewFrameHandle = 0
      renderColorPreviewFrame()
      requestColorPreviewFrame()
    })
    return
  }
  colorPreviewFallbackFrame = window.requestAnimationFrame(() => {
    colorPreviewFallbackFrame = 0
    renderColorPreviewFrame()
    requestColorPreviewFrame()
  })
}

function scheduleColorPreviewFrame() {
  if (!colorPreviewActive.value) return
  renderColorPreviewFrame()
  if (!colorPreviewFrameHandle && !colorPreviewFallbackFrame) requestColorPreviewFrame()
}

function scheduleColorPreviewResize() {
  if (props.isViewingImage || !colorPreviewActive.value) return
  if (colorPreviewResizeFrame) return
  colorPreviewResizeFrame = window.requestAnimationFrame(() => {
    colorPreviewResizeFrame = 0
    renderColorPreviewFrame()
  })
}

function handleColorPreviewFailure(error) {
  cancelColorPreviewFrame()
  colorPreviewReady.value = false
  destroyColorPreviewRenderer()
  props.onColorPreviewUnavailable?.(error)
}

function handleColorPreviewContextLost() {
  handleColorPreviewFailure(new Error('The color preview graphics context was lost'))
}

function handleVideoTimeUpdate(event) {
  props.onTimeUpdate(event)
  if (event?.currentTarget?.paused) scheduleColorPreviewFrame()
}

function handleVideoLoadedMetadata(event) {
  props.onLoaded(event)
  clampMediaPanToBounds()
  scheduleColorPreviewFrame()
}

function handleVideoCanPlay(event) {
  props.onVideoCanPlay(event)
  scheduleColorPreviewFrame()
}

function handleVideoPlay(event) {
  props.onVideoPlay(event)
  scheduleColorPreviewFrame()
}

function handleVideoPause(event) {
  props.onVideoPause(event)
  cancelColorPreviewFrame()
  renderColorPreviewFrame()
}

function handleVideoEnded(event) {
  props.onVideoEnded(event)
  cancelColorPreviewFrame()
  renderColorPreviewFrame()
}

function handleVideoSeeked(event) {
  props.onVideoSeeked(event)
  scheduleColorPreviewFrame()
}

const canUseMediaZoom = computed(() => (
  !props.mediaUnavailable &&
  !(props.isViewingVideo && props.showStreamPreparingOverlay) &&
  (props.isViewingImage || props.isViewingVideo)
))

const isMediaZoomed = computed(() => mediaScale.value > 1.001)
const zoomPercentLabel = computed(() => `${Math.round(mediaScale.value * 100)}%`)

const mediaShellClass = computed(() => ({
  'is-interactive': canUseMediaZoom.value,
  'is-image-viewer': props.isViewingImage,
  'is-video-viewer': props.isViewingVideo,
  'is-zoomed': isMediaZoomed.value,
  'is-dragging': isMediaDragging.value,
  'is-zoom-animating': isZoomAnimating.value,
  'is-drawing': props.isDrawingMode,
}))

// Compact layouts shape the frame to the image, within limits, so tall
// images are not shrunk into a 16:9 box.
const imageFrameStyle = computed(() => (
  props.isViewingImage && imageAspect.value
    ? { '--viewer-image-aspect': Math.min(2.4, Math.max(0.75, imageAspect.value)) }
    : null
))

const mediaStageStyle = computed(() => ({
  transform: `translate3d(${mediaPanX.value}px, ${mediaPanY.value}px, 0) scale(${mediaScale.value})`,
}))

function setMediaStageElement(el) {
  mediaStageRef.value = el
  props.setImageStageRef(props.isViewingImage ? el : null)
}

function triggerZoomAnimation() {
  if (zoomAnimationTimer) window.clearTimeout(zoomAnimationTimer)
  isZoomAnimating.value = true
  zoomAnimationTimer = window.setTimeout(() => {
    zoomAnimationTimer = 0
    isZoomAnimating.value = false
  }, 180)
}

function clearZoomAnimation() {
  if (zoomAnimationTimer) {
    window.clearTimeout(zoomAnimationTimer)
    zoomAnimationTimer = 0
  }
  if (isZoomAnimating.value) isZoomAnimating.value = false
}

function cancelPendingWheelAndGesture() {
  if (wheelFrame) {
    window.cancelAnimationFrame(wheelFrame)
    wheelFrame = 0
  }
  if (gestureFrame) {
    window.cancelAnimationFrame(gestureFrame)
    gestureFrame = 0
  }
  pendingWheelPanX = 0
  pendingWheelPanY = 0
  pendingWheelZoomFactor = 1
  hasPendingWheelZoom = false
  pendingGestureEvent = null
  invalidateInteractionMetrics()
}

function resetMediaTransform({ animate = false } = {}) {
  if (animate && (mediaScale.value > 1.001 || mediaPanX.value !== 0 || mediaPanY.value !== 0)) {
    triggerZoomAnimation()
  } else {
    clearZoomAnimation()
  }
  cancelPendingWheelAndGesture()
  mediaScale.value = 1
  mediaPanX.value = 0
  mediaPanY.value = 0
  stopMediaDrag()
  touchPinchState = null
  touchPanState = null
}

function readMediaPanBounds() {
  const shell = mediaShellRef.value
  const stage = mediaStageRef.value
  if (!shell || !stage) return null
  const shellWidth = Number(shell.clientWidth || 0)
  const shellHeight = Number(shell.clientHeight || 0)
  if (!shellWidth || !shellHeight) return null

  if (props.isViewingVideo) {
    const video = videoElementRef.value
    const videoWidth = Number(video?.videoWidth || 0)
    const videoHeight = Number(video?.videoHeight || 0)
    if (videoWidth > 0 && videoHeight > 0) {
      const videoAspect = videoWidth / videoHeight
      const shellAspect = shellWidth / shellHeight
      const stageWidth = videoAspect >= shellAspect ? shellWidth : shellHeight * videoAspect
      const stageHeight = videoAspect >= shellAspect ? shellWidth / videoAspect : shellHeight
      return { shellWidth, shellHeight, stageWidth, stageHeight }
    }
    return { shellWidth, shellHeight, stageWidth: shellWidth, stageHeight: shellHeight }
  }

  return {
    shellWidth,
    shellHeight,
    stageWidth: Number(stage.offsetWidth || 0),
    stageHeight: Number(stage.offsetHeight || 0),
  }
}

function clampMediaPan(nextX, nextY, nextScale = mediaScale.value, bounds = null) {
  if (nextScale <= 1.001) return { x: 0, y: 0 }

  const {
    shellWidth = 0,
    shellHeight = 0,
    stageWidth = 0,
    stageHeight = 0,
  } = bounds || readMediaPanBounds() || {}
  if (!shellWidth || !shellHeight || !stageWidth || !stageHeight) {
    return { x: nextX, y: nextY }
  }

  const maxPanX = Math.max(0, ((stageWidth * nextScale) - shellWidth) / 2)
  const maxPanY = Math.max(0, ((stageHeight * nextScale) - shellHeight) / 2)

  return {
    x: clamp(nextX, -maxPanX, maxPanX),
    y: clamp(nextY, -maxPanY, maxPanY),
  }
}

function applyMediaPan(nextX, nextY, nextScale = mediaScale.value, bounds = null) {
  const clamped = clampMediaPan(nextX, nextY, nextScale, bounds)
  mediaPanX.value = clamped.x
  mediaPanY.value = clamped.y
}

function getMediaFocusPoint(clientX, clientY, shellRect = null) {
  const rect = shellRect || mediaShellRef.value?.getBoundingClientRect?.()
  if (!rect) return null
  return {
    x: clientX - (rect.left + rect.width / 2),
    y: clientY - (rect.top + rect.height / 2),
  }
}

function setMediaScaleAtPoint(
  nextScale,
  clientX,
  clientY,
  { animate = false, shellRect = null, bounds = null } = {},
) {
  if (animate) triggerZoomAnimation()
  else clearZoomAnimation()

  const clampedScale = clamp(nextScale, 1, MAX_MEDIA_SCALE)
  const previousScale = mediaScale.value
  const focusPoint = clientX != null && clientY != null
    ? getMediaFocusPoint(clientX, clientY, shellRect)
    : { x: 0, y: 0 }

  if (!focusPoint) {
    mediaScale.value = clampedScale
    applyMediaPan(mediaPanX.value, mediaPanY.value, clampedScale, bounds)
    return
  }

  const localX = (focusPoint.x - mediaPanX.value) / previousScale
  const localY = (focusPoint.y - mediaPanY.value) / previousScale
  const nextPanX = focusPoint.x - (localX * clampedScale)
  const nextPanY = focusPoint.y - (localY * clampedScale)

  mediaScale.value = clampedScale
  applyMediaPan(nextPanX, nextPanY, clampedScale, bounds)
}

function stepMediaZoom(direction) {
  if (!canUseMediaZoom.value) return
  const current = mediaScale.value
  let target = current
  if (direction > 0) {
    target = ZOOM_STEPS.find(step => step > current + 0.02) ?? MAX_MEDIA_SCALE
  } else {
    for (let i = ZOOM_STEPS.length - 1; i >= 0; i -= 1) {
      if (ZOOM_STEPS[i] < current - 0.02) {
        target = ZOOM_STEPS[i]
        break
      }
    }
    if (target === current) target = 1
  }
  setMediaScaleAtPoint(target, null, null, { animate: true })
}

function isLikelyTrackpadPan(event) {
  return event.deltaMode === 0 && Math.abs(event.deltaX) < 48 && Math.abs(event.deltaY) < 48
}

function ensureWheelMetrics() {
  if (!cachedWheelMetrics) {
    const shell = mediaShellRef.value
    cachedWheelMetrics = {
      shellRect: shell?.getBoundingClientRect?.() || null,
      panBounds: readMediaPanBounds(),
    }
  }
  if (wheelMetricsTimer) window.clearTimeout(wheelMetricsTimer)
  wheelMetricsTimer = window.setTimeout(() => {
    wheelMetricsTimer = 0
    cachedWheelMetrics = null
  }, 200)
  return cachedWheelMetrics
}

function flushMediaWheel() {
  wheelFrame = 0
  if (!canUseMediaZoom.value) {
    pendingWheelPanX = 0
    pendingWheelPanY = 0
    pendingWheelZoomFactor = 1
    hasPendingWheelZoom = false
    return
  }
  const metrics = ensureWheelMetrics()
  if (hasPendingWheelZoom) {
    const factor = pendingWheelZoomFactor
    const clientX = pendingWheelClientX
    const clientY = pendingWheelClientY
    pendingWheelZoomFactor = 1
    hasPendingWheelZoom = false
    setMediaScaleAtPoint(mediaScale.value * factor, clientX, clientY, {
      shellRect: metrics.shellRect,
      bounds: metrics.panBounds,
    })
  }
  if (pendingWheelPanX !== 0 || pendingWheelPanY !== 0) {
    const dx = pendingWheelPanX
    const dy = pendingWheelPanY
    pendingWheelPanX = 0
    pendingWheelPanY = 0
    clearZoomAnimation()
    applyMediaPan(mediaPanX.value + dx, mediaPanY.value + dy, mediaScale.value, metrics.panBounds)
  }
}

function scheduleMediaWheelFlush() {
  if (wheelFrame) return
  wheelFrame = window.requestAnimationFrame(flushMediaWheel)
}

function handleMediaWheel(event) {
  if (!canUseMediaZoom.value) return

  const modifierZoom = event.ctrlKey || event.metaKey
  if (modifierZoom && isNativeGestureActive) {
    event.preventDefault()
    return
  }
  const trackpadLike = isLikelyTrackpadPan(event)

  if (!modifierZoom && trackpadLike) {
    if (mediaScale.value <= 1.001 && !hasPendingWheelZoom) return
    event.preventDefault()
    pendingWheelPanX -= event.deltaX
    pendingWheelPanY -= event.deltaY
    scheduleMediaWheelFlush()
    return
  }

  event.preventDefault()
  const rawDelta = Math.abs(event.deltaY) >= Math.abs(event.deltaX) ? event.deltaY : event.deltaX
  const normalizedDelta = event.deltaMode === 1 ? rawDelta * 24 : rawDelta
  const sensitivity = modifierZoom ? 0.01 : 0.002
  const zoomFactor = Math.exp(-normalizedDelta * sensitivity)
  pendingWheelZoomFactor *= zoomFactor
  pendingWheelClientX = event.clientX
  pendingWheelClientY = event.clientY
  hasPendingWheelZoom = true
  scheduleMediaWheelFlush()
}

function handleMediaDoubleClick(event) {
  if (!canUseMediaZoom.value || props.isDrawingMode) return
  event.preventDefault()
  if (mediaScale.value > 1.001) {
    resetMediaTransform({ animate: true })
    return
  }
  setMediaScaleAtPoint(2, event.clientX, event.clientY, { animate: true })
}

function handleContainerClick(event) {
  if (Date.now() < suppressClickUntil) {
    suppressClickUntil = 0
    return
  }
  props.handleVideoContainerClick(event)
}

function handleMediaPointerDown(event) {
  if (!canUseMediaZoom.value) return
  const isMiddleButton = event.button === 1
  const isPrimaryButton = event.button === 0
  if (!isMiddleButton && (!isPrimaryButton || props.isDrawingMode)) return
  if (mediaScale.value <= 1.001) return

  event.preventDefault()
  isPointerTracking = true
  dragMoved = isMiddleButton
  if (isMiddleButton) {
    clearZoomAnimation()
    isMediaDragging.value = true
  }
  dragStartX = event.clientX
  dragStartY = event.clientY
  dragOriginX = mediaPanX.value
  dragOriginY = mediaPanY.value
  dragBounds = readMediaPanBounds()
  window.addEventListener('mousemove', handleWindowMediaDrag)
  window.addEventListener('mouseup', stopMediaDrag)
  window.addEventListener('blur', stopMediaDrag)
}

function handleWindowMediaDrag(event) {
  if (!isPointerTracking) return
  const dx = event.clientX - dragStartX
  const dy = event.clientY - dragStartY
  if (!dragMoved) {
    if (Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) return
    dragMoved = true
    clearZoomAnimation()
    isMediaDragging.value = true
  }
  event.preventDefault()
  pendingDragPoint = { x: event.clientX, y: event.clientY }
  if (mediaDragFrame) return
  mediaDragFrame = window.requestAnimationFrame(flushMediaDrag)
}

function flushMediaDrag() {
  mediaDragFrame = 0
  if (!pendingDragPoint) return
  const point = pendingDragPoint
  pendingDragPoint = null
  applyMediaPan(
    dragOriginX + (point.x - dragStartX),
    dragOriginY + (point.y - dragStartY),
    mediaScale.value,
    dragBounds,
  )
}

function stopMediaDrag() {
  if (mediaDragFrame) {
    window.cancelAnimationFrame(mediaDragFrame)
    mediaDragFrame = 0
  }
  flushMediaDrag()
  if (dragMoved) {
    suppressClickUntil = Date.now() + 250
  }
  isPointerTracking = false
  dragMoved = false
  dragBounds = null
  if (isMediaDragging.value) {
    isMediaDragging.value = false
  }
  window.removeEventListener('mousemove', handleWindowMediaDrag)
  window.removeEventListener('mouseup', stopMediaDrag)
  window.removeEventListener('blur', stopMediaDrag)
}

function readTouchPair(touches) {
  const first = touches[0]
  const second = touches[1]
  return {
    distance: Math.hypot(second.clientX - first.clientX, second.clientY - first.clientY),
    midX: (first.clientX + second.clientX) / 2,
    midY: (first.clientY + second.clientY) / 2,
  }
}

function handleMediaTouchStart(event) {
  if (!canUseMediaZoom.value || props.isDrawingMode) return
  if (event.touches.length === 2) {
    event.preventDefault()
    clearZoomAnimation()
    const pair = readTouchPair(event.touches)
    const shellRect = mediaShellRef.value?.getBoundingClientRect?.() || null
    const focus = getMediaFocusPoint(pair.midX, pair.midY, shellRect) || { x: 0, y: 0 }
    touchPanState = null
    touchPinchState = {
      startDistance: Math.max(1, pair.distance),
      startScale: mediaScale.value,
      localX: (focus.x - mediaPanX.value) / mediaScale.value,
      localY: (focus.y - mediaPanY.value) / mediaScale.value,
      bounds: readMediaPanBounds(),
      shellRect,
    }
    isMediaDragging.value = true
    return
  }
  if (event.touches.length === 1 && mediaScale.value > 1.001) {
    const touch = event.touches[0]
    touchPinchState = null
    touchPanState = {
      startX: touch.clientX,
      startY: touch.clientY,
      originX: mediaPanX.value,
      originY: mediaPanY.value,
      bounds: readMediaPanBounds(),
      moved: false,
    }
  }
}

function handleMediaTouchMove(event) {
  if (!canUseMediaZoom.value || props.isDrawingMode) return
  if (touchPinchState && event.touches.length === 2) {
    event.preventDefault()
    const pair = readTouchPair(event.touches)
    const nextScale = clamp(
      touchPinchState.startScale * (pair.distance / touchPinchState.startDistance),
      1,
      MAX_MEDIA_SCALE,
    )
    const focus = getMediaFocusPoint(pair.midX, pair.midY, touchPinchState.shellRect) || { x: 0, y: 0 }
    mediaScale.value = nextScale
    applyMediaPan(
      focus.x - (touchPinchState.localX * nextScale),
      focus.y - (touchPinchState.localY * nextScale),
      nextScale,
      touchPinchState.bounds,
    )
    return
  }
  if (touchPanState && event.touches.length === 1 && mediaScale.value > 1.001) {
    const touch = event.touches[0]
    const dx = touch.clientX - touchPanState.startX
    const dy = touch.clientY - touchPanState.startY
    if (!touchPanState.moved && Math.hypot(dx, dy) >= DRAG_THRESHOLD_PX) {
      touchPanState.moved = true
      clearZoomAnimation()
      isMediaDragging.value = true
    }
    if (touchPanState.moved) {
      event.preventDefault()
      applyMediaPan(
        touchPanState.originX + dx,
        touchPanState.originY + dy,
        mediaScale.value,
        touchPanState.bounds,
      )
    }
  }
}

function handleMediaTouchEnd(event) {
  if (touchPinchState || touchPanState?.moved) {
    suppressClickUntil = Date.now() + 300
  }
  if (event.touches.length < 2) {
    touchPinchState = null
  }
  if (event.touches.length === 0) {
    touchPanState = null
    isMediaDragging.value = false
  } else if (event.touches.length === 1 && mediaScale.value > 1.001) {
    const touch = event.touches[0]
    touchPanState = {
      startX: touch.clientX,
      startY: touch.clientY,
      originX: mediaPanX.value,
      originY: mediaPanY.value,
      bounds: readMediaPanBounds(),
      moved: false,
    }
    isMediaDragging.value = false
  }
}

function handleMediaGestureStart(event) {
  if (!canUseMediaZoom.value) return
  event.preventDefault()
  isNativeGestureActive = true
  clearZoomAnimation()
  gestureScaleOrigin = mediaScale.value
  gestureMetrics = {
    shellRect: mediaShellRef.value?.getBoundingClientRect?.() || null,
    panBounds: readMediaPanBounds(),
  }
}

function flushMediaGesture() {
  gestureFrame = 0
  const pending = pendingGestureEvent
  pendingGestureEvent = null
  if (!pending || !canUseMediaZoom.value) return
  const metrics = gestureMetrics || {
    shellRect: mediaShellRef.value?.getBoundingClientRect?.() || null,
    panBounds: readMediaPanBounds(),
  }
  const rect = metrics.shellRect
  if (!rect) return
  const clientX = Number(pending.clientX || rect.left + rect.width / 2)
  const clientY = Number(pending.clientY || rect.top + rect.height / 2)
  setMediaScaleAtPoint(gestureScaleOrigin * Number(pending.scale || 1), clientX, clientY, {
    shellRect: rect,
    bounds: metrics.panBounds,
  })
}

function handleMediaGestureChange(event) {
  if (!canUseMediaZoom.value) return
  event.preventDefault()
  pendingGestureEvent = {
    scale: event.scale,
    clientX: event.clientX,
    clientY: event.clientY,
  }
  if (!gestureFrame) {
    gestureFrame = window.requestAnimationFrame(flushMediaGesture)
  }
}

function handleMediaGestureEnd() {
  if (gestureFrame) {
    window.cancelAnimationFrame(gestureFrame)
    gestureFrame = 0
  }
  flushMediaGesture()
  isNativeGestureActive = false
  gestureScaleOrigin = mediaScale.value
  gestureMetrics = null
}

function isEditableKeyTarget(target) {
  if (!(target instanceof Element)) return false
  if (target.isContentEditable) return true
  return Boolean(target.closest('input, textarea, select, [contenteditable], [role="dialog"], [role="menu"]'))
}

function handleWindowKeydown(event) {
  if (!canUseMediaZoom.value) return
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
  if (document.body?.classList?.contains('v-modal-open')) return
  if (isEditableKeyTarget(event.target)) return

  if (event.key === '+' || event.key === '=' || event.code === 'NumpadAdd') {
    event.preventDefault()
    stepMediaZoom(1)
  } else if (event.key === '-' || event.key === '_' || event.code === 'NumpadSubtract') {
    event.preventDefault()
    stepMediaZoom(-1)
  } else if (event.key === '0' || event.code === 'Numpad0' || event.key === 'f' || event.key === 'F') {
    event.preventDefault()
    resetMediaTransform({ animate: true })
  }
}

function handleImageLoad(event) {
  const { naturalWidth, naturalHeight } = event.target
  imageAspect.value = naturalWidth && naturalHeight ? naturalWidth / naturalHeight : 0
  resetMediaTransform()
  props.onImageLoaded(event)
  scheduleColorPreviewFrame()
}

function clampMediaPanToBounds() {
  applyMediaPan(mediaPanX.value, mediaPanY.value, mediaScale.value)
}

function scheduleMediaPanClamp() {
  invalidateInteractionMetrics()
  if (mediaResizeFrame) return
  mediaResizeFrame = window.requestAnimationFrame(() => {
    mediaResizeFrame = 0
    dragBounds = isPointerTracking ? readMediaPanBounds() : null
    clampMediaPanToBounds()
  })
}

// Keep the frame stable while another version of the same shot loads.
// Resetting it to 16:9 briefly resizes the mobile sidebar and loses its scroll position.
watch(() => props.currentMedia?._trackerShotId || props.currentMedia?.path, () => {
  imageAspect.value = 0
})

watch([() => props.currentMedia?.path, () => props.currentMedia?.version_id], () => {
  resetMediaTransform()
})

watch(() => props.isViewingImage, (viewingImage) => {
  props.setImageStageRef(viewingImage ? mediaStageRef.value : null)
  resetMediaTransform()
})

watch(mediaScale, () => {
  if (props.isViewingVideo && colorPreviewActive.value) {
    scheduleColorPreviewResize()
  }
})

watch([() => props.colorPreviewMode, () => props.colorPreviewLut], () => {
  cancelColorPreviewFrame()
  colorPreviewReady.value = false
  if (!colorPreviewActive.value) {
    destroyColorPreviewRenderer()
    return
  }
  scheduleColorPreviewFrame()
}, { flush: 'post' })

watch([() => props.currentMedia?.path, () => props.mediaStreamUrl, colorPreviewCanvasRef], (current, previous) => {
  cancelColorPreviewFrame()
  colorPreviewReady.value = false
  destroyColorPreviewRenderer()
  if (props.isViewingImage || current[2] !== previous[2]) scheduleColorPreviewFrame()
}, { flush: 'post' })

onMounted(() => {
  window.addEventListener('resize', scheduleMediaPanClamp)
  window.addEventListener('resize', scheduleColorPreviewResize)
  window.addEventListener('keydown', handleWindowKeydown)
})

onUnmounted(() => {
  cancelPendingWheelAndGesture()
  stopMediaDrag()
  clearZoomAnimation()
  cancelColorPreviewFrame()
  destroyColorPreviewRenderer()
  colorPreviewResizeObserver?.disconnect()
  colorPreviewResizeObserver = null
  if (mediaResizeFrame) window.cancelAnimationFrame(mediaResizeFrame)
  window.removeEventListener('resize', scheduleMediaPanClamp)
  window.removeEventListener('resize', scheduleColorPreviewResize)
  window.removeEventListener('keydown', handleWindowKeydown)
})
</script>

<style>
.viewer-image,
.viewer-pdf,
.video-container video {
  display: block;
  max-width: 100%;
  max-height: 100%;
  min-width: 0;
  min-height: 0;
}

.media-unavailable {
  width: min(440px, calc(100% - 32px));
  margin: auto;
  text-align: center;
  color: var(--v-text-muted);
}

.media-unavailable .icon {
  width: 32px;
  height: 32px;
  margin-bottom: var(--v-space-3);
}

.media-unavailable h3 {
  margin: 0 0 var(--v-space-2);
  color: var(--v-text);
  font-size: var(--v-text-lg);
}

.media-unavailable p {
  margin: 0;
  line-height: 1.5;
}

.viewer-image {
  /* Container units measure the shell, which has a real size. Percentages
     measured the auto-height stage instead, so tall images overflowed. */
  max-width: 100cqw;
  max-height: 100cqh;
  object-fit: contain;
}

.viewer-image.is-color-previewed {
  opacity: 0;
}

.viewer-image-shell {
  position: relative;
  flex: 1;
  align-self: stretch;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  container-type: size;
}

.viewer-image-shell.is-interactive {
  user-select: none;
  touch-action: pan-y;
}

.viewer-image-shell.is-interactive.is-image-viewer:not(.is-zoomed):not(.is-drawing) {
  cursor: zoom-in;
}

.viewer-image-shell.is-interactive.is-zoomed:not(.is-drawing) {
  cursor: grab;
  touch-action: none;
}

.viewer-image-shell.is-interactive.is-dragging {
  cursor: grabbing;
}

.viewer-image-stage {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  max-width: 100%;
  max-height: 100%;
  transform-origin: center center;
  will-change: transform;
}

.viewer-image-stage.is-video-stage {
  width: 100%;
  height: 100%;
}

.viewer-image-shell.is-zoom-animating:not(.is-dragging) .viewer-image-stage {
  transition: transform var(--v-duration-fast) var(--v-ease-emphasized);
}

.viewer-zoom-controls {
  position: absolute;
  bottom: var(--v-space-3);
  left: var(--v-space-3);
  z-index: 12;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--v-overlay-pill-border);
  border-radius: var(--v-radius-md);
  background: var(--v-overlay-pill-bg);
  color: var(--v-overlay-pill-text);
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--v-transition-fast);
}

.video-container:hover .viewer-zoom-controls,
.viewer-zoom-controls:focus-within,
.viewer-zoom-controls.is-zoomed {
  opacity: 1;
  pointer-events: auto;
}

@media (hover: none) {
  .video-container:hover .viewer-zoom-controls:not(.is-zoomed) {
    opacity: 0;
    pointer-events: none;
  }
}

.viewer-zoom-btn,
.viewer-zoom-readout {
  height: 26px;
  border: 0;
  border-radius: var(--v-radius-sm);
  background: transparent;
  color: var(--v-overlay-pill-text);
  font-family: var(--v-font);
  font-size: var(--v-text-xs);
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background var(--v-transition-fast), color var(--v-transition-fast), opacity var(--v-transition-fast);
}

.viewer-zoom-btn {
  width: 26px;
  padding: 0;
  font-size: 15px;
  line-height: 1;
}

.viewer-zoom-readout {
  min-width: 48px;
  padding: 0 7px;
  font-variant-numeric: tabular-nums;
}

.viewer-zoom-btn:hover:not(:disabled),
.viewer-zoom-readout:hover:not(:disabled) {
  background: color-mix(in srgb, white 14%, transparent);
}

.viewer-zoom-btn:focus-visible,
.viewer-zoom-readout:focus-visible {
  outline: none;
  box-shadow: 0 0 0 2px var(--v-accent);
}

.viewer-zoom-btn:disabled,
.viewer-zoom-readout:disabled {
  opacity: 0.45;
  cursor: default;
}

.viewer-pdf {
  width: 100%;
  height: 100%;
  border: none;
  background: white;
}

.player-main {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: var(--v-viewer-player-main-padding);
  overflow: hidden;
  background: transparent;
}

.video-container {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border: var(--v-viewer-video-border-width) solid var(--v-border);
  border-radius: var(--v-viewer-video-radius);
  box-shadow: none;
  background: var(--v-bg-black);
}

.video-container video {
  width: 100%;
  height: 100%;
  background: transparent;
  object-fit: contain;
  -webkit-transform: translateZ(0);
  transform: translateZ(0);
  -webkit-backface-visibility: hidden;
  backface-visibility: hidden;
}

.video-color-preview-canvas {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  opacity: 0;
  pointer-events: none;
}

.video-color-preview-canvas.is-visible {
  opacity: 1;
}

.image-color-preview-canvas {
  inset: auto;
  top: 50%;
  left: 50%;
  height: auto;
  transform: translate(-50%, -50%);
}

.stream-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--v-surface-overlay);
}

.stream-box {
  text-align: center;
}

.progress-ring {
  position: relative;
  width: 90px;
  height: 90px;
  margin: 0 auto 20px;
}

.progress-ring svg {
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
}

.progress-ring circle {
  fill: none;
  stroke-width: 6;
}

.progress-ring .bg {
  stroke: var(--v-border);
}

.progress-ring .fg {
  stroke: var(--v-accent);
  stroke-dasharray: 283;
  transition: stroke-dashoffset var(--v-duration-normal) var(--v-ease-emphasized);
}

.progress-text {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--v-text-2xl);
  font-weight: 600;
}

.v-attachment-lightbox {
  --v-attachment-lightbox-padding: clamp(18px, 4vw, 52px);

  position: fixed;
  inset: 0;
  z-index: 5000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--v-attachment-lightbox-padding);
  background: color-mix(in srgb, var(--v-bg-base) 90%, transparent);
}

.v-attachment-lightbox-panel {
  width: min(1040px, 100%);
  height: min(760px, calc(100vh - (var(--v-attachment-lightbox-padding) * 2)));
  max-width: calc(100vw - (var(--v-attachment-lightbox-padding) * 2));
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--v-border-hover);
  border-radius: var(--v-radius-xl);
  background: var(--v-surface-panel);
  box-shadow: var(--v-shadow-lg);
}

.v-attachment-lightbox-header {
  position: relative;
  z-index: 2;
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--v-space-3);
  min-height: 52px;
  padding: 10px 12px 10px 16px;
  border-bottom: 1px solid var(--v-border);
}

.v-attachment-lightbox-title {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--v-text);
  font-size: var(--v-text-sm);
  font-weight: 650;
}

.v-attachment-lightbox-title .icon {
  width: 16px;
  height: 16px;
  color: var(--v-accent);
}

.v-attachment-lightbox-body {
  position: relative;
  z-index: 1;
  min-height: 0;
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--v-space-4);
  overflow: hidden;
  background: var(--v-bg-black);
}

.v-attachment-lightbox-media {
  display: block;
  width: auto;
  height: auto;
  max-width: 100%;
  max-height: 100%;
  min-width: 0;
  min-height: 0;
  object-fit: contain;
  border-radius: var(--v-radius-md);
}

video.v-attachment-lightbox-media {
  width: 100%;
  height: 100%;
}

.v-attachment-lightbox-fade-enter-active,
.v-attachment-lightbox-fade-leave-active {
  transition: opacity var(--v-duration-fast) var(--v-ease-emphasized);
}

.v-attachment-lightbox-fade-enter-from,
.v-attachment-lightbox-fade-leave-to {
  opacity: 0;
}

.annotation-canvas,
.annotation-preview-canvas {
  position: absolute;
  top: 50%;
  left: 50%;
  opacity: 0;
  pointer-events: none;
  transform: translate(-50%, -50%);
  transition: opacity var(--v-duration-fast) var(--v-ease-emphasized);
}

.annotation-canvas.drawing-mode {
  z-index: 10;
  opacity: 1;
  cursor: crosshair;
  pointer-events: auto;
  touch-action: none;
}

.annotation-preview-canvas.visible {
  opacity: 1;
}

.annotation-preview-canvas {
  z-index: 5;
}

</style>
