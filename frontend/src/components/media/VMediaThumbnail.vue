<template>
  <div ref="thumbnailRoot" class="v-media-thumb" :class="{ 'is-pending': isPending, 'is-ready': isReady, 'is-failed': isFailed }">
    <img
      v-if="resolvedSrc"
      class="v-media-thumb-image"
      :class="{ 'is-visible': isReady }"
      :src="resolvedSrc"
      :alt="alt"
      loading="lazy"
      decoding="async"
      fetchpriority="low"
      @load="handleImageLoad"
      @error="handleImageError"
    />
    <div v-if="!isReady && $slots.fallback" class="v-media-thumb-fallback">
      <slot name="fallback" />
    </div>
    <div v-else-if="isPending" class="v-media-thumb-status" aria-hidden="true">
      <span class="v-media-thumb-spinner"></span>
    </div>
    <div v-else-if="isFailed || !resolvedSrc" class="v-media-thumb-status is-failed" aria-hidden="true">
      <svg class="icon"><use :href="fallbackIcon" /></svg>
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { isCanceledRequest } from '../../lib/api'
import {
  clearThumbnailState,
  getThumbnailState,
  observeThumbnail,
  probeThumbnail,
  setThumbnailState,
  subscribeToThumbnailVisibility,
} from './mediaThumbnailProbe'
import { modelThumbnailSource, requestModelThumbnail, watchModelThumbnails } from '../../lib/modelThumbnails'

const RETRY_DELAYS_MS = [1500, 2500, 4000, 6000, 10000, 15000, 15000, 15000]
const MAX_IMAGE_RELOADS = 2

const props = defineProps({
  src: { type: String, default: '' },
  alt: { type: String, default: '' },
  fallbackIcon: { type: String, default: '#icon-image' },
  pollMs: { type: Number, default: 1500 },
  pollPending: { type: Boolean, default: true },
  // A missing model thumbnail asks a publisher's browser to render one.
  model: { type: Boolean, default: false },
})

const emit = defineEmits(['visible'])

const resolvedSrc = ref('')
const isPending = ref(false)
const isReady = ref(false)
const isFailed = ref(false)
const thumbnailRoot = ref(null)
let refreshTimer = null
let probeController = null
let requestToken = 0
let isObserved = false
let isDocumentVisible = typeof document === 'undefined' || document.visibilityState !== 'hidden'
let retryCount = 0
let imgReloadToken = 0
let visibleEmittedSrc = ''
let stopObserving = null
let stopVisibilitySubscription = null
let releaseModelThumbnail = () => {}
let stopWatchingModels = null

function clearRefreshTimer() {
  if (!refreshTimer) return
  clearTimeout(refreshTimer)
  refreshTimer = null
}

function abortActiveProbe() {
  if (!probeController) return
  probeController.abort()
  probeController = null
}

function canLoad() {
  return isObserved && isDocumentVisible
}

function withRetryToken(src, attempt) {
  if (!src || !attempt) return src
  const separator = src.includes('?') ? '&' : '?'
  return `${src}${separator}_r=${attempt}`
}

function handleUnavailable(src) {
  isPending.value = false
  isReady.value = false
  resolvedSrc.value = ''
  if (props.model) {
    isFailed.value = false
    releaseModelThumbnail()
    releaseModelThumbnail = requestModelThumbnail(src)
    return
  }
  isFailed.value = true
}

function scheduleRetry() {
  clearRefreshTimer()
  if (!canLoad() || !props.pollPending) return
  if (retryCount >= RETRY_DELAYS_MS.length) {
    isPending.value = false
    isFailed.value = true
    return
  }
  const baseDelay = RETRY_DELAYS_MS[retryCount]
  const delay = retryCount === 0 && props.pollMs ? Math.max(400, props.pollMs) : baseDelay
  retryCount += 1
  refreshTimer = setTimeout(() => {
    refreshTimer = null
    if (!canLoad() || !props.src) return
    void probeSource(props.src)
  }, delay)
}

async function probeSource(src) {
  clearRefreshTimer()
  abortActiveProbe()
  if (!src || !canLoad()) return

  const token = ++requestToken
  const controller = new AbortController()
  probeController = controller

  try {
    const { state } = await probeThumbnail(src, { signal: controller.signal })
    if (token !== requestToken || controller.signal.aborted) return

    if (state === 'pending') {
      resolvedSrc.value = ''
      isReady.value = false
      isFailed.value = false
      isPending.value = props.pollPending
      if (props.pollPending) scheduleRetry()
      return
    }

    if (state === 'ready') {
      if (imgReloadToken >= MAX_IMAGE_RELOADS) {
        setThumbnailState(src, 'unavailable')
        handleUnavailable(src)
        return
      }
      isPending.value = false
      isFailed.value = false
      imgReloadToken += 1
      resolvedSrc.value = withRetryToken(src, imgReloadToken)
      return
    }

    handleUnavailable(src)
  } catch (error) {
    if (token !== requestToken || isCanceledRequest(error, controller.signal)) return
    handleUnavailable(src)
  } finally {
    if (probeController === controller) probeController = null
  }
}

function refreshSource(src, { forceReload = false } = {}) {
  clearRefreshTimer()
  abortActiveProbe()
  requestToken += 1

  if (!src) {
    resolvedSrc.value = ''
    isPending.value = false
    isReady.value = false
    isFailed.value = false
    return
  }

  const cachedState = forceReload ? undefined : getThumbnailState(src)
  if (cachedState === 'ready') {
    isFailed.value = false
    isPending.value = false
    isReady.value = true
    resolvedSrc.value = src
    return
  }

  if (cachedState === 'unavailable') {
    if (props.model) {
      isPending.value = false
      isReady.value = false
      isFailed.value = false
      resolvedSrc.value = ''
      if (canLoad()) {
        releaseModelThumbnail()
        releaseModelThumbnail = requestModelThumbnail(src)
      }
      return
    }
    resolvedSrc.value = ''
    isPending.value = false
    isReady.value = false
    isFailed.value = true
    return
  }

  // Do not assign an image URL until the thumbnail is near the viewport.
  // Native lazy loading is retained as a second browser-level safeguard.
  if (!canLoad()) {
    resolvedSrc.value = ''
    isPending.value = false
    isReady.value = false
    isFailed.value = false
    return
  }

  if (cachedState === 'pending') {
    resolvedSrc.value = ''
    isFailed.value = false
    isReady.value = false
    isPending.value = props.pollPending
    if (props.pollPending) scheduleRetry()
    return
  }

  isFailed.value = false
  isPending.value = false
  isReady.value = false
  if (forceReload) {
    imgReloadToken += 1
    resolvedSrc.value = withRetryToken(src, imgReloadToken)
  } else {
    resolvedSrc.value = src
  }
}

// A published source refreshes only its own thumbnails, not every waiting one.
function modelThumbnailPublished(source) {
  if (isReady.value || !props.src || (source && source !== modelThumbnailSource(props.src))) return
  clearThumbnailState(props.src)
  retryCount = 0
  refreshSource(props.src, { forceReload: true })
}

function handleIntersection(intersecting) {
  isObserved = intersecting
  if (!intersecting) {
    clearRefreshTimer()
    abortActiveProbe()
    releaseModelThumbnail()
    return
  }
  if (props.src && visibleEmittedSrc !== props.src) {
    visibleEmittedSrc = props.src
    emit('visible', props.src)
  }
  if (isReady.value && resolvedSrc.value) return
  refreshSource(props.src)
}

function handleVisibilityChange(visible) {
  isDocumentVisible = visible
  if (!visible) {
    clearRefreshTimer()
    abortActiveProbe()
    return
  }
  if (isObserved && !isReady.value && !isFailed.value && props.src) {
    if (getThumbnailState(props.src) === 'pending') void probeSource(props.src)
    else refreshSource(props.src)
  }
}

function handleImageLoad() {
  if (!props.src) return
  setThumbnailState(props.src, 'ready')
  retryCount = 0
  isPending.value = false
  isReady.value = true
  isFailed.value = false
}

function handleImageError() {
  if (!props.src) return
  clearThumbnailState(props.src)
  resolvedSrc.value = ''
  isReady.value = false
  if (!canLoad()) return
  void probeSource(props.src)
}

watch(() => props.src, (next) => {
  releaseModelThumbnail()
  requestToken += 1
  clearRefreshTimer()
  abortActiveProbe()
  retryCount = 0
  imgReloadToken = 0
  visibleEmittedSrc = ''
  isReady.value = false
  refreshSource(next)
}, { immediate: true })

onMounted(() => {
  stopVisibilitySubscription = subscribeToThumbnailVisibility(handleVisibilityChange)
  stopObserving = observeThumbnail(thumbnailRoot.value, handleIntersection)
  if (props.model) stopWatchingModels = watchModelThumbnails(modelThumbnailPublished)
})

onBeforeUnmount(() => {
  requestToken += 1
  clearRefreshTimer()
  abortActiveProbe()
  stopObserving?.()
  stopVisibilitySubscription?.()
  stopWatchingModels?.()
  releaseModelThumbnail()
})
</script>

<style scoped>
.v-media-thumb {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border-radius: inherit;
  background: var(--v-surface-panel-soft);
}

.v-media-thumb-image {
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0;
  transition: opacity var(--v-duration-normal) var(--v-ease-emphasized), filter var(--v-duration-normal) var(--v-ease-emphasized), transform var(--v-duration-normal) var(--v-ease-emphasized);
}

.v-media-thumb-image.is-visible {
  opacity: 1;
}

.v-media-thumb.is-pending .v-media-thumb-image {
  opacity: 0.28;
  filter: saturate(0.8);
}

.v-media-thumb-fallback {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

.v-media-thumb-status {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(180deg, rgba(21, 24, 26, 0.18), rgba(16, 18, 20, 0.34));
  pointer-events: none;
}

.v-media-thumb-status.is-failed {
  color: var(--v-text-muted);
}

.v-media-thumb-status .icon {
  width: 20px;
  height: 20px;
  opacity: 0.65;
}

.v-media-thumb-spinner {
  width: 22px;
  height: 22px;
  border-radius: var(--v-radius-full);
  border: 2px solid var(--v-border);
  border-top-color: var(--v-border-hover);
  animation: v-spin 0.8s linear infinite;
  box-shadow: var(--v-shadow-glow);
}
</style>
