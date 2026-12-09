<template>
  <div class="pdf-viewer" @click.stop>
    <div class="pdf-toolbar">
      <div class="pdf-toolbar-title">
        <svg class="icon"><use href="#icon-pdf" /></svg>
        <span class="v-truncate">{{ fileName || 'PDF' }}</span>
      </div>
      <div class="pdf-toolbar-actions">
        <span v-if="pageCount" class="pdf-page-status">Page {{ currentPage }} / {{ pageCount }}</span>
        <button
          type="button"
          class="v-btn v-btn-secondary v-btn-icon pdf-download-button"
          :disabled="!canDownload"
          title="Download PDF"
          aria-label="Download PDF"
          @click.stop="downloadCurrentPdf"
        >
          <svg class="icon"><use href="#icon-download" /></svg>
        </button>
      </div>
    </div>

    <div ref="scrollEl" class="pdf-scroll" @scroll="handleScroll">
      <div v-if="loading" class="pdf-state">
        <svg class="icon pdf-state-spinner"><use href="#icon-loader" /></svg>
        <span>Loading PDF...</span>
      </div>
      <div v-else-if="errorMessage" class="pdf-state is-error">
        <svg class="icon"><use href="#icon-pdf" /></svg>
        <span>{{ errorMessage }}</span>
      </div>
      <div v-else class="pdf-pages">
        <section
          v-for="page in pages"
          :key="page.pageNumber"
          :ref="(el) => setPageShellRef(page.pageNumber, el)"
          class="pdf-page-shell"
          :class="{ 'is-focused': focusedPage === page.pageNumber }"
          :data-page-number="page.pageNumber"
        >
          <div class="pdf-page-label">Page {{ page.pageNumber }}</div>
          <div class="pdf-page-canvas-wrap" :style="pageCanvasWrapStyle(page)">
            <canvas
              v-if="shouldRenderPage(page.pageNumber)"
              :ref="(el) => setPageCanvasRef(page.pageNumber, el)"
              class="pdf-page-canvas"
            ></canvas>
            <canvas
              v-if="shouldRenderPage(page.pageNumber)"
              :ref="(el) => setPreviewCanvasRef(page.pageNumber, el)"
              class="pdf-annotation-preview-canvas"
              :class="{ visible: focusedPage === page.pageNumber && focusedAnnotationData }"
            ></canvas>
            <button
              v-for="marker in markersForPage(page.pageNumber)"
              :key="marker.comment.id"
              type="button"
              class="pdf-annotation-marker"
              :style="markerStyle(marker)"
              :aria-label="markerLabel(marker)"
              :title="markerLabel(marker)"
              @click.stop="selectPdfComment(marker.comment)"
            ></button>
            <canvas
              v-if="shouldRenderPage(page.pageNumber) && isDrawingMode && activeAnnotationPage === page.pageNumber"
              :ref="(el) => setAnnotationCanvasRef(page.pageNumber, el)"
              class="pdf-annotation-canvas drawing-mode"
              @pointerdown.stop.prevent="handleAnnotationPointerDown(page.pageNumber, $event)"
              @pointermove.stop.prevent="movePointerDrawing"
              @pointerup.stop.prevent="finishPointerDrawing"
              @pointercancel.stop.prevent="finishPointerDrawing"
            ></canvas>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { GlobalWorkerOptions, getDocument } from 'pdfjs-dist'
import { getPdfAnnotationTarget, isSafePngDataUrl } from '../../lib/annotations'

GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

const props = defineProps({
  sourceUrl: { type: String, default: '' },
  fileName: { type: String, default: '' },
  comments: { type: Array, default: () => [] },
  isDrawingMode: { type: Boolean, default: false },
  focusRequest: { type: Object, default: null },
  canDownload: { type: Boolean, default: true },
  startPointerDrawing: { type: Function, required: true },
  movePointerDrawing: { type: Function, required: true },
  finishPointerDrawing: { type: Function, required: true },
  onActivateAnnotationCanvas: { type: Function, default: null },
  onAnnotationTargetChange: { type: Function, default: null },
  onLoaded: { type: Function, default: null },
  onDownload: { type: Function, default: null },
  onCommentSelect: { type: Function, default: null },
})

const scrollEl = ref(null)
const pdfDoc = shallowRef(null)
const pages = ref([])
const loading = ref(false)
const errorMessage = ref('')
const currentPage = ref(1)
const activeAnnotationPage = ref(1)
const focusedPage = ref(null)
const focusedAnnotationData = ref('')
const renderedPageNumbers = ref(new Set())

const pageShellRefs = new Map()
const pageCanvasRefs = new Map()
const annotationCanvasRefs = new Map()
const previewCanvasRefs = new Map()

let loadingTask = null
let renderToken = 0
let resizeObserver = null
let pageIntersectionObserver = null
let resizeTimer = 0
let scrollFrame = 0
let lastLayoutWidth = 0
let pageOffsets = []
const pageRenderTasks = new Map()
const EMPTY_MARKERS = Object.freeze([])

const pageCount = computed(() => pages.value.length)
const flatComments = computed(() => flattenComments(props.comments))
const pdfMarkersByPage = computed(() => {
  const map = new Map()
  for (const comment of flatComments.value) {
    const target = getPdfAnnotationTarget(comment)
    if (!target) continue
    let list = map.get(target.page)
    if (!list) {
      list = []
      map.set(target.page, list)
    }
    list.push({ comment, target })
  }
  return map
})

function flattenComments(items) {
  const flat = []
  for (const item of items || []) {
    if (!item) continue
    flat.push(item)
    for (const reply of item.replies || []) flat.push(reply)
  }
  return flat
}

function pageCanvasWrapStyle(page) {
  if (!page.cssWidth || !page.cssHeight) return {}
  return {
    width: `${page.cssWidth}px`,
    height: `${page.cssHeight}px`,
  }
}

function setPageShellRef(pageNumber, el) {
  setMapRef(pageShellRefs, pageNumber, el)
}

function setPageCanvasRef(pageNumber, el) {
  if (!el) releaseCanvas(pageCanvasRefs.get(pageNumber))
  setMapRef(pageCanvasRefs, pageNumber, el)
}

function setAnnotationCanvasRef(pageNumber, el) {
  if (!el) releaseCanvas(annotationCanvasRefs.get(pageNumber))
  setMapRef(annotationCanvasRefs, pageNumber, el)
  if (el && props.isDrawingMode && activeAnnotationPage.value === pageNumber) {
    activateAnnotationPage(pageNumber)
  }
}

function setPreviewCanvasRef(pageNumber, el) {
  if (!el) releaseCanvas(previewCanvasRefs.get(pageNumber))
  setMapRef(previewCanvasRefs, pageNumber, el)
  if (el) syncOverlayCanvas(pageNumber)
}

function setMapRef(map, key, el) {
  if (el) map.set(key, el)
  else map.delete(key)
}

function releaseCanvas(canvas) {
  if (!canvas) return
  canvas.width = 0
  canvas.height = 0
}

function shouldRenderPage(pageNumber) {
  return renderedPageNumbers.value.has(pageNumber)
}

async function loadPdf() {
  cleanupPdf()
  loading.value = false
  pages.value = []
  errorMessage.value = ''
  focusedPage.value = null
  focusedAnnotationData.value = ''
  currentPage.value = 1
  activeAnnotationPage.value = 1

  if (!props.sourceUrl) return

  loading.value = true
  const task = getDocument({
    url: props.sourceUrl,
    withCredentials: true,
    enableScripting: false,
  })
  loadingTask = task

  try {
    const doc = await task.promise
    if (loadingTask !== task) {
      await safeDestroyDocument(doc)
      return
    }
    pdfDoc.value = doc
    const token = ++renderToken
    const availableWidth = getAvailablePageWidth()
    lastLayoutWidth = availableWidth

    // Fetch only page 1 up front for the default aspect ratio so large PDFs
    // open immediately; remaining pages hydrate lazily as they enter the window.
    let defaultBaseWidth = 612
    let defaultBaseHeight = 792
    if (doc.numPages > 0) {
      const firstPage = await doc.getPage(1)
      if (token !== renderToken || loadingTask !== task) return
      const firstViewport = firstPage.getViewport({ scale: 1 })
      if (firstViewport.width > 0 && firstViewport.height > 0) {
        defaultBaseWidth = firstViewport.width
        defaultBaseHeight = firstViewport.height
      }
    }
    const defaultScale = availableWidth / defaultBaseWidth
    const defaultCssWidth = defaultBaseWidth * defaultScale
    const defaultCssHeight = defaultBaseHeight * defaultScale

    pages.value = Array.from({ length: doc.numPages }, (_, index) => ({
      pageNumber: index + 1,
      baseWidth: defaultBaseWidth,
      baseHeight: defaultBaseHeight,
      dimensionsHydrated: index === 0,
      cssWidth: defaultCssWidth,
      cssHeight: defaultCssHeight,
      rendered: false,
      renderedScale: 0,
    }))
    props.onLoaded?.({ pageCount: doc.numPages })
    loading.value = false
    await nextTick()
    if (token !== renderToken) return
    cachePageOffsets()
    setupPageIntersectionObserver()
    setRenderedPageWindow([1])
    handleFocusRequest(props.focusRequest)
  } catch (error) {
    if (loadingTask === task) {
      console.error('Failed to load PDF')
      errorMessage.value = 'Could not load this PDF.'
    }
  } finally {
    if (loadingTask === task) {
      loading.value = false
      loadingTask = null
    }
  }
}

function getTargetRenderScale(pageInfo) {
  const outputScale = Math.max(1, Math.min(2, window.devicePixelRatio || 1))
  const cssScale = pageInfo.baseWidth > 0 ? pageInfo.cssWidth / pageInfo.baseWidth : 1
  return Math.round(cssScale * outputScale * 1000) / 1000
}

function updatePageLayoutSizes(availableWidth) {
  lastLayoutWidth = availableWidth
  for (const page of pages.value) {
    const cssScale = page.baseWidth > 0 ? availableWidth / page.baseWidth : 1
    page.cssWidth = page.baseWidth * cssScale
    page.cssHeight = page.baseHeight * cssScale
    page.rendered = false
    page.renderedScale = 0
  }
}

async function renderActivePages(token = renderToken) {
  const doc = pdfDoc.value
  if (!doc) return
  const tasks = []
  for (const pageNumber of renderedPageNumbers.value) {
    const pageInfo = pages.value[pageNumber - 1]
    const canvas = pageCanvasRefs.get(pageNumber)
    if (!pageInfo || !canvas) continue
    const targetScale = getTargetRenderScale(pageInfo)
    if (pageInfo.rendered && pageInfo.renderedScale === targetScale && canvas.width > 0) {
      continue
    }
    tasks.push(renderPage(doc, pageNumber, token))
  }
  await Promise.all(tasks)
}

async function renderPage(doc, pageNumber, token) {
  const canvas = pageCanvasRefs.get(pageNumber)
  const pageInfo = pages.value[pageNumber - 1]
  if (!canvas || !pageInfo || token !== renderToken || !shouldRenderPage(pageNumber)) return

  const previousTask = pageRenderTasks.get(pageNumber)
  if (previousTask) {
    previousTask.cancel?.()
    pageRenderTasks.delete(pageNumber)
  }

  const page = await doc.getPage(pageNumber)
  if (token !== renderToken || !shouldRenderPage(pageNumber)) return

  const baseViewport = page.getViewport({ scale: 1 })
  if (!pageInfo.dimensionsHydrated && baseViewport.width > 0 && baseViewport.height > 0) {
    const availableWidth = lastLayoutWidth || getAvailablePageWidth()
    const hydratedScale = availableWidth / baseViewport.width
    const nextCssWidth = baseViewport.width * hydratedScale
    const nextCssHeight = baseViewport.height * hydratedScale
    const sizeChanged = Math.abs(nextCssWidth - pageInfo.cssWidth) >= 1
      || Math.abs(nextCssHeight - pageInfo.cssHeight) >= 1
    pageInfo.baseWidth = baseViewport.width
    pageInfo.baseHeight = baseViewport.height
    pageInfo.dimensionsHydrated = true
    if (sizeChanged) {
      pageInfo.cssWidth = nextCssWidth
      pageInfo.cssHeight = nextCssHeight
      void nextTick(cachePageOffsets)
    }
  }

  const cssScale = baseViewport.width > 0 ? pageInfo.cssWidth / baseViewport.width : 1
  const outputScale = Math.max(1, Math.min(2, window.devicePixelRatio || 1))
  const targetScale = Math.round(cssScale * outputScale * 1000) / 1000
  if (pageInfo.rendered && pageInfo.renderedScale === targetScale && canvas.width > 0) {
    return
  }

  const inFlight = pageRenderTasks.get(pageNumber)
  if (inFlight) {
    inFlight.cancel?.()
    pageRenderTasks.delete(pageNumber)
  }

  const displayViewport = page.getViewport({ scale: cssScale })
  const renderViewport = page.getViewport({ scale: cssScale * outputScale })
  pageInfo.rendered = false
  pageInfo.renderedScale = 0

  canvas.width = Math.floor(renderViewport.width)
  canvas.height = Math.floor(renderViewport.height)
  canvas.style.width = `${displayViewport.width}px`
  canvas.style.height = `${displayViewport.height}px`

  const context = canvas.getContext('2d')
  if (!context) return
  context.clearRect(0, 0, canvas.width, canvas.height)

  const renderTask = page.render({ canvasContext: context, viewport: renderViewport })
  pageRenderTasks.set(pageNumber, renderTask)
  try {
    await renderTask.promise
  } catch {
    if (renderTask !== pageRenderTasks.get(pageNumber)) return
    return
  } finally {
    if (pageRenderTasks.get(pageNumber) === renderTask) pageRenderTasks.delete(pageNumber)
  }
  if (token !== renderToken || !shouldRenderPage(pageNumber)) return
  pageInfo.rendered = true
  pageInfo.renderedScale = targetScale
  syncOverlayCanvas(pageNumber)

  if (focusedPage.value === pageNumber && focusedAnnotationData.value) {
    drawPreviewAnnotation(pageNumber, focusedAnnotationData.value)
  }
}

function setRenderedPageWindow(pageNumbers) {
  const next = new Set()
  for (const value of pageNumbers) {
    const pageNumber = Number(value)
    if (!Number.isInteger(pageNumber)) continue
    for (let candidate = pageNumber - 2; candidate <= pageNumber + 2; candidate += 1) {
      if (candidate >= 1 && candidate <= pages.value.length) next.add(candidate)
    }
  }
  if (focusedPage.value) next.add(focusedPage.value)
  if (props.isDrawingMode) next.add(activeAnnotationPage.value)
  if (!next.size && pages.value.length) next.add(1)

  const previous = renderedPageNumbers.value
  if (next.size === previous.size && [...next].every(pageNumber => previous.has(pageNumber))) return
  for (const pageNumber of previous) {
    if (next.has(pageNumber)) continue
    pageRenderTasks.get(pageNumber)?.cancel?.()
    pageRenderTasks.delete(pageNumber)
    const pageInfo = pages.value[pageNumber - 1]
    if (pageInfo) {
      pageInfo.rendered = false
      pageInfo.renderedScale = 0
    }
    releaseCanvas(pageCanvasRefs.get(pageNumber))
    releaseCanvas(annotationCanvasRefs.get(pageNumber))
    releaseCanvas(previewCanvasRefs.get(pageNumber))
  }
  renderedPageNumbers.value = next
  nextTick(() => { void renderActivePages() })
}

function setupPageIntersectionObserver() {
  pageIntersectionObserver?.disconnect?.()
  pageIntersectionObserver = null
  const scroller = scrollEl.value
  if (!scroller || !('IntersectionObserver' in window)) {
    setRenderedPageWindow([currentPage.value || 1])
    return
  }
  const visiblePages = new Set()
  pageIntersectionObserver = new IntersectionObserver(entries => {
    for (const entry of entries) {
      const pageNumber = Number(entry.target?.dataset?.pageNumber)
      if (!pageNumber) continue
      if (entry.isIntersecting) visiblePages.add(pageNumber)
      else visiblePages.delete(pageNumber)
    }
    setRenderedPageWindow(visiblePages.size ? visiblePages : [currentPage.value || 1])
  }, { root: scroller })
  for (const shell of pageShellRefs.values()) pageIntersectionObserver.observe(shell)
}

function cachePageOffsets() {
  pageOffsets = pages.value.map(page => ({
    pageNumber: page.pageNumber,
    top: Number(pageShellRefs.get(page.pageNumber)?.offsetTop || 0),
  }))
}

function getAvailablePageWidth() {
  const scroller = scrollEl.value
  const width = Number(scroller?.clientWidth || 0)
  if (!width) return 860
  return Math.max(280, Math.min(1120, width - 40))
}

function syncOverlayCanvas(pageNumber) {
  const pageCanvas = pageCanvasRefs.get(pageNumber)
  if (!pageCanvas) return
  for (const overlay of [annotationCanvasRefs.get(pageNumber), previewCanvasRefs.get(pageNumber)]) {
    if (!overlay) continue
    overlay.width = pageCanvas.width
    overlay.height = pageCanvas.height
    overlay.style.width = pageCanvas.style.width
    overlay.style.height = pageCanvas.style.height
  }
}

function scheduleRerender() {
  if (!pdfDoc.value) return
  window.clearTimeout(resizeTimer)
  resizeTimer = window.setTimeout(async () => {
    const doc = pdfDoc.value
    if (!doc) return
    const nextWidth = getAvailablePageWidth()
    if (lastLayoutWidth > 0 && Math.abs(nextWidth - lastLayoutWidth) < 1) return
    const token = ++renderToken
    for (const task of pageRenderTasks.values()) task.cancel?.()
    pageRenderTasks.clear()
    updatePageLayoutSizes(nextWidth)
    await nextTick()
    if (token !== renderToken) return
    cachePageOffsets()
    await renderActivePages(token)
  }, 120)
}

function cleanupPdf() {
  renderToken += 1
  pageIntersectionObserver?.disconnect?.()
  pageIntersectionObserver = null
  for (const task of pageRenderTasks.values()) task.cancel?.()
  pageRenderTasks.clear()
  renderedPageNumbers.value = new Set()
  pageOffsets = []
  if (loadingTask) {
    try { loadingTask.destroy() } catch {}
    loadingTask = null
  }
  if (pdfDoc.value) {
    void safeDestroyDocument(pdfDoc.value)
    pdfDoc.value = null
  }
}

async function safeDestroyDocument(doc) {
  try {
    await doc?.destroy?.()
  } catch {}
}

function handleScroll() {
  if (scrollFrame) return
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0
    updateCurrentPageFromScroll()
  })
}

function updateCurrentPageFromScroll() {
  const scroller = scrollEl.value
  if (!scroller || !pages.value.length) return
  const anchor = scroller.scrollTop + scroller.clientHeight * 0.35
  let nextPage = pages.value[0].pageNumber
  for (const page of pageOffsets) {
    if (page.top <= anchor) nextPage = page.pageNumber
    else break
  }
  currentPage.value = nextPage
  if (!props.isDrawingMode) activeAnnotationPage.value = nextPage
  if (!pageIntersectionObserver) setRenderedPageWindow([nextPage])
}

function activateAnnotationPage(pageNumber = activeAnnotationPage.value) {
  const canvas = annotationCanvasRefs.get(pageNumber)
  if (!canvas) return
  syncOverlayCanvas(pageNumber)
  const target = { kind: 'pdf-region', page: pageNumber }
  props.onAnnotationTargetChange?.(target)
  props.onActivateAnnotationCanvas?.(canvas, target)
}

function handleAnnotationPointerDown(pageNumber, event) {
  activeAnnotationPage.value = pageNumber
  activateAnnotationPage(pageNumber)
  props.startPointerDrawing(event)
}

function handleFocusRequest(request) {
  clearPreviewCanvases()
  focusedPage.value = null
  focusedAnnotationData.value = ''

  const target = getPdfAnnotationTarget(request?.annotationTarget)
  if (!target) {
    setRenderedPageWindow([currentPage.value || 1])
    return
  }

  focusedPage.value = target.page
  focusedAnnotationData.value = request?.annotationData || ''
  setRenderedPageWindow([target.page])
  nextTick(() => {
    scrollToTarget(target)
    if (focusedAnnotationData.value) {
      drawPreviewAnnotation(target.page, focusedAnnotationData.value)
    }
  })
}

function scrollToTarget(target) {
  const scroller = scrollEl.value
  const shell = pageShellRefs.get(target.page)
  if (!scroller || !shell) return
  const rect = target.rect || { x: 0, y: 0, width: 1, height: 1 }
  setRenderedPageWindow([target.page])
  const pageInfo = pages.value[target.page - 1]
  const pageTop = pageOffsets[target.page - 1]?.top ?? shell.offsetTop
  const pageHeight = pageInfo?.cssHeight || shell.offsetHeight
  const targetCenter = pageTop + (rect.y + rect.height / 2) * pageHeight
  const nextTop = Math.max(0, targetCenter - scroller.clientHeight * 0.38)
  scroller.scrollTo({ top: nextTop, behavior: 'smooth' })
}

function drawPreviewAnnotation(pageNumber, annotationData) {
  const canvas = previewCanvasRefs.get(pageNumber)
  if (!canvas || !isSafePngDataUrl(annotationData)) return
  syncOverlayCanvas(pageNumber)
  const context = canvas.getContext('2d')
  if (!context) return
  context.clearRect(0, 0, canvas.width, canvas.height)

  const image = new Image()
  image.onload = () => {
    context.clearRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
  }
  image.src = annotationData
}

function clearPreviewCanvases() {
  for (const canvas of previewCanvasRefs.values()) {
    const context = canvas.getContext('2d')
    context?.clearRect(0, 0, canvas.width, canvas.height)
  }
}

function markersForPage(pageNumber) {
  return pdfMarkersByPage.value.get(pageNumber) || EMPTY_MARKERS
}

function markerStyle(marker) {
  const rect = marker.target.rect || { x: 0.5, y: 0.5, width: 0.04, height: 0.04 }
  return {
    left: `${rect.x * 100}%`,
    top: `${rect.y * 100}%`,
    width: `${Math.max(rect.width * 100, 2)}%`,
    height: `${Math.max(rect.height * 100, 2)}%`,
  }
}

function markerLabel(marker) {
  const author = String(marker.comment?.user_name || 'comment').trim()
  return `${author} annotation on page ${marker.target.page}`
}

function selectPdfComment(comment) {
  props.onCommentSelect?.(comment)
}

function downloadCurrentPdf() {
  props.onDownload?.()
}

watch(() => props.sourceUrl, loadPdf, { immediate: true })

watch(() => props.isDrawingMode, (isDrawing) => {
  if (!isDrawing) {
    props.onAnnotationTargetChange?.(null)
    return
  }
  activeAnnotationPage.value = currentPage.value || 1
  nextTick(() => activateAnnotationPage(activeAnnotationPage.value))
})

watch(() => props.focusRequest, (request) => {
  handleFocusRequest(request)
})

onMounted(() => {
  if (scrollEl.value && 'ResizeObserver' in window) {
    resizeObserver = new ResizeObserver(scheduleRerender)
    resizeObserver.observe(scrollEl.value)
  }
})

onBeforeUnmount(() => {
  cleanupPdf()
  clearPreviewCanvases()
  window.clearTimeout(resizeTimer)
  if (scrollFrame) window.cancelAnimationFrame(scrollFrame)
  resizeObserver?.disconnect?.()
})
</script>

<style>
.pdf-viewer {
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--v-bg-black);
}

.pdf-toolbar {
  flex: 0 0 auto;
  min-height: 44px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--v-space-3);
  padding: 8px 10px 8px 14px;
  border-bottom: 1px solid color-mix(in srgb, var(--v-border) 76%, transparent);
  background: color-mix(in srgb, var(--v-bg-black) 88%, var(--v-surface-panel));
}

.pdf-toolbar-title,
.pdf-toolbar-actions {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
}

.pdf-toolbar-title {
  color: var(--v-text);
  font-size: var(--v-text-sm);
  font-weight: 650;
}

.pdf-toolbar-title .icon {
  flex: 0 0 auto;
  width: 17px;
  height: 17px;
  color: var(--v-accent);
}

.pdf-page-status {
  white-space: nowrap;
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  font-weight: 600;
}

.pdf-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--v-bg-black) 88%, var(--v-surface-panel)), var(--v-bg-black) 220px);
}

.pdf-pages {
  min-height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18px;
  padding: var(--v-space-5);
}

.pdf-page-shell {
  width: min-content;
  max-width: 100%;
  display: flex;
  flex-direction: column;
  gap: 7px;
  scroll-margin-block: 36px;
}

.pdf-page-label {
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  font-weight: 650;
}

.pdf-page-canvas-wrap {
  position: relative;
  max-width: 100%;
  overflow: hidden;
  border-radius: var(--v-radius-md);
  background: #fff;
  box-shadow: 0 18px 42px rgba(0, 0, 0, 0.28);
}

.pdf-page-shell.is-focused .pdf-page-canvas-wrap {
  box-shadow:
    0 0 0 2px color-mix(in srgb, var(--v-accent) 56%, transparent),
    0 18px 42px rgba(0, 0, 0, 0.3);
}

.pdf-page-canvas {
  display: block;
  max-width: 100%;
  height: auto;
}

.pdf-annotation-canvas,
.pdf-annotation-preview-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.pdf-annotation-preview-canvas {
  z-index: 2;
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--v-duration-fast) var(--v-ease-emphasized);
}

.pdf-annotation-preview-canvas.visible {
  opacity: 1;
}

.pdf-annotation-canvas {
  z-index: 5;
  cursor: crosshair;
  touch-action: none;
}

.pdf-annotation-marker {
  position: absolute;
  z-index: 3;
  min-width: 16px;
  min-height: 16px;
  border: 2px solid color-mix(in srgb, var(--v-accent) 86%, white);
  border-radius: var(--v-radius-md);
  background: color-mix(in srgb, var(--v-accent) 16%, transparent);
  box-shadow: 0 0 0 1px rgba(6, 10, 14, 0.4), 0 8px 20px rgba(0, 0, 0, 0.18);
  cursor: pointer;
  transition:
    background var(--v-duration-fast) var(--v-ease-emphasized),
    transform var(--v-duration-fast) var(--v-ease-emphasized);
}

.pdf-annotation-marker:hover,
.pdf-annotation-marker:focus-visible {
  background: color-mix(in srgb, var(--v-accent) 28%, transparent);
  outline: none;
  transform: scale(1.04);
}

.pdf-state {
  height: 100%;
  min-height: 260px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--v-space-2);
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  font-weight: 600;
}

.pdf-state.is-error {
  color: var(--v-danger);
}

.pdf-state-spinner {
  animation: v-spin 0.9s linear infinite;
}

@media (max-width: 768px), (pointer: coarse) {
  .pdf-download-button.v-btn {
    width: var(--v-btn-height-lg);
    min-width: var(--v-btn-height-lg);
    height: var(--v-btn-height-lg);
    min-height: var(--v-btn-height-lg);
  }
}

@media (max-width: 720px) {
  .pdf-toolbar {
    min-height: 40px;
    padding: 7px 8px 7px 10px;
  }

  .pdf-page-status {
    display: none;
  }

  .pdf-pages {
    gap: var(--v-space-3);
    padding: var(--v-space-3);
  }

  .pdf-page-canvas-wrap {
    border-radius: var(--v-radius-sm);
  }
}
</style>
