import { computed, onBeforeUnmount, ref, watch } from 'vue'

const MENU_QUALITY_MIN_HEIGHT = 360
const AUTO_QUALITY_VALUE = 'auto'
const MAX_NATIVE_MANIFEST_CACHE = 100
const MAX_NETWORK_RECOVERIES = 3
const MAX_MEDIA_RECOVERIES = 2
const NETWORK_RECOVERY_DELAYS_MS = [1000, 2500, 5000]

function supportsMediaSource() {
  return typeof MediaSource !== 'undefined' || typeof ManagedMediaSource !== 'undefined'
}

export function useViewerStreamEngine(ctx) {
  let hls = null
  let attachedManifestUrl = ''
  let streamAttachmentRequestId = 0
  let nativeManifestRequestId = 0
  let nativeQualitySwitchRequestId = 0
  let recoveryTimer = null
  let networkRecoveryCount = 0
  let mediaRecoveryCount = 0

  const nativeManifestCache = new Map()
  const availableQualityOptions = ref([])
  const selectedQuality = ref(AUTO_QUALITY_VALUE)

  const qualityOptions = computed(() => {
    const rungs = availableQualityOptions.value
      .filter((option) => Number(option?.height || 0) >= MENU_QUALITY_MIN_HEIGHT)
      .sort((a, b) => b.height - a.height)
    if (rungs.length <= 1) return rungs
    return [{ value: AUTO_QUALITY_VALUE, label: 'Auto' }, ...rungs]
  })
  const selectedQualityLabel = computed(() => (
    qualityOptions.value.find((option) => option.value === selectedQuality.value)?.label
    || qualityOptions.value[0]?.label
    || ''
  ))
  const scrubPreviewSourceUrl = computed(() => {
    const candidates = availableQualityOptions.value
      .filter((option) => option?.sourceUrl)
      .sort((a, b) => a.height - b.height)
    const lowRung = candidates.find((option) => option.height <= 240) || candidates[0]
    return lowRung?.sourceUrl || ''
  })
  function clearRecoveryTimer() {
    if (recoveryTimer !== null) {
      window.clearTimeout(recoveryTimer)
      recoveryTimer = null
    }
  }

  function clearVideoElement(video) {
    if (!video) return
    try { video.pause() } catch {}
    try {
      video.removeAttribute('src')
      video.load()
    } catch {}
  }

  function resolveSourceUrl(rawUrl, manifestUrl) {
    if (!rawUrl) return ''
    try {
      return new URL(rawUrl, manifestUrl || attachedManifestUrl || window.location.href).toString()
    } catch {
      return String(rawUrl)
    }
  }

  function normalizeQualityOptions(entries = []) {
    const dedupedByHeight = new Map()
    entries.forEach((entry) => {
      const height = Number(entry?.height || 0)
      if (!height || dedupedByHeight.has(height)) return
      dedupedByHeight.set(height, {
        value: String(height),
        label: `${height}p`,
        width: Number(entry?.width || 0),
        height,
        index: Number.isInteger(entry?.index) ? entry.index : null,
        sourceUrl: entry?.sourceUrl || '',
      })
    })
    return [...dedupedByHeight.values()].sort((a, b) => b.height - a.height)
  }

  function setAvailableQualityOptions(options = []) {
    availableQualityOptions.value = normalizeQualityOptions(options)
    const menuRungs = availableQualityOptions.value.filter((option) => Number(option?.height || 0) >= MENU_QUALITY_MIN_HEIGHT)
    if (menuRungs.length <= 1) {
      selectedQuality.value = menuRungs[0]?.value || ''
      return
    }
    if (selectedQuality.value !== AUTO_QUALITY_VALUE && !getSelectedQualityOption(selectedQuality.value)) {
      selectedQuality.value = AUTO_QUALITY_VALUE
    }
  }

  function resetQualityState() {
    availableQualityOptions.value = []
    selectedQuality.value = AUTO_QUALITY_VALUE
  }

  function cacheNativeManifestOptions(manifestUrl, options = []) {
    if (!manifestUrl || !options.length) return
    nativeManifestCache.delete(manifestUrl)
    nativeManifestCache.set(manifestUrl, options.map((option) => ({ ...option })))
    while (nativeManifestCache.size > MAX_NATIVE_MANIFEST_CACHE) {
      nativeManifestCache.delete(nativeManifestCache.keys().next().value)
    }
  }

  function applyCachedNativeManifestOptions(manifestUrl) {
    const cachedOptions = nativeManifestCache.get(manifestUrl)
    if (!cachedOptions?.length) return false
    setAvailableQualityOptions(cachedOptions)
    return true
  }

  function parseNativeManifestOptions(manifestText, manifestUrl) {
    const entries = []
    const lines = String(manifestText || '')
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)

    for (let index = 0; index < lines.length; index += 1) {
      const line = lines[index]
      if (!line.startsWith('#EXT-X-STREAM-INF:')) continue
      const nextLine = lines[index + 1]
      if (!nextLine || nextLine.startsWith('#')) continue

      const resolutionMatch = line.match(/RESOLUTION=(\d+)x(\d+)/i)
      const width = Number(resolutionMatch?.[1] || 0)
      const height = Number(resolutionMatch?.[2] || 0)
      if (!height) continue

      entries.push({
        width,
        height,
        sourceUrl: resolveSourceUrl(nextLine, manifestUrl),
      })
    }

    return normalizeQualityOptions(entries)
  }

  function getSelectedQualityOption(value) {
    return availableQualityOptions.value.find((option) => option.value === value) || null
  }

  async function loadNativeManifestQualityOptions(manifestUrl) {
    const requestId = ++nativeManifestRequestId
    try {
      const response = await fetch(manifestUrl, { credentials: 'same-origin' })
      if (!response.ok || requestId !== nativeManifestRequestId) return

      const manifestText = await response.text()
      if (requestId !== nativeManifestRequestId) return

      const options = parseNativeManifestOptions(manifestText, manifestUrl)
      if (!options.length) {
        applyCachedNativeManifestOptions(manifestUrl)
        return
      }

      cacheNativeManifestOptions(manifestUrl, options)
      setAvailableQualityOptions(options)
    } catch {
      if (requestId !== nativeManifestRequestId) return
      applyCachedNativeManifestOptions(manifestUrl)
    }
  }

  function destroyEngine({ resetElement = true } = {}) {
    streamAttachmentRequestId += 1
    clearRecoveryTimer()
    networkRecoveryCount = 0
    mediaRecoveryCount = 0
    const video = ctx.videoEl.value
    if (hls) {
      try { hls.destroy() } catch {}
      hls = null
    }
    attachedManifestUrl = ''
    nativeManifestRequestId += 1
    nativeQualitySwitchRequestId += 1
    resetQualityState()
    if (resetElement) clearVideoElement(video)
  }

  function shouldAttachStream() {
    return !!ctx.videoEl.value
      && !!ctx.videoManifestUrl.value
      && !!ctx.isViewingVideo.value
      && !ctx.mediaUnavailable?.value
      && !ctx.streamPreparing.value
      && ctx.streamProgress.value === 100
  }

  function switchNativeQuality(value) {
    const video = ctx.videoEl.value
    if (!video || !attachedManifestUrl) return

    const useAuto = !value || value === AUTO_QUALITY_VALUE
    const targetOption = useAuto ? null : getSelectedQualityOption(value)
    const targetUrl = useAuto ? attachedManifestUrl : (targetOption?.sourceUrl || attachedManifestUrl)
    if (!targetUrl || video.getAttribute('src') === targetUrl) {
      selectedQuality.value = useAuto ? AUTO_QUALITY_VALUE : (targetOption?.value || value || '')
      return
    }
    selectedQuality.value = useAuto ? AUTO_QUALITY_VALUE : (targetOption?.value || value || '')

    const resumeTime = Number(video.currentTime || 0)
    const shouldResume = !video.paused && !video.ended
    const requestId = ++nativeQualitySwitchRequestId
    ctx.suppressViewerAutoplay.value = true

    const cleanupNativeSwitchListeners = () => {
      video.removeEventListener('seeked', finalizeQualitySwitch)
      video.removeEventListener('canplay', handleCanPlayFallback)
    }
    const finalizeQualitySwitch = () => {
      cleanupNativeSwitchListeners()
      if (requestId !== nativeQualitySwitchRequestId) return
      if (shouldResume) video.play().catch(() => {})
      else video.pause()
    }
    const handleCanPlayFallback = () => {
      if (resumeTime > 0.05) return
      finalizeQualitySwitch()
    }
    const restorePlaybackPosition = () => {
      if (requestId !== nativeQualitySwitchRequestId) return
      try {
        if (resumeTime > 0.05) {
          video.currentTime = resumeTime
          return
        }
      } catch {
        finalizeQualitySwitch()
        return
      }
      finalizeQualitySwitch()
    }

    video.addEventListener('loadedmetadata', restorePlaybackPosition, { once: true })
    video.addEventListener('seeked', finalizeQualitySwitch, { once: true })
    video.addEventListener('canplay', handleCanPlayFallback, { once: true })
    try { video.pause() } catch {}
    video.src = targetUrl
    video.load()
  }

  function switchHlsQuality(value) {
    if (!hls) return
    if (!value || value === AUTO_QUALITY_VALUE) {
      selectedQuality.value = AUTO_QUALITY_VALUE
      try { hls.startLevel = -1 } catch {}
      try { hls.currentLevel = -1 } catch {}
      hls.nextLevel = -1
      hls.loadLevel = -1
      return
    }
    const targetOption = getSelectedQualityOption(value)
    if (!targetOption || targetOption.index == null) return
    selectedQuality.value = targetOption.value
    try { hls.startLevel = targetOption.index } catch {}
    try { hls.currentLevel = targetOption.index } catch {}
    hls.nextLevel = targetOption.index
    hls.loadLevel = targetOption.index
  }

  function applyQualitySelection(value) {
    if (hls) {
      switchHlsQuality(value)
      return
    }
    switchNativeQuality(value)
  }

  function attachNativeHls(video, manifestUrl) {
    if (attachedManifestUrl === manifestUrl && video.getAttribute('src')) return
    destroyEngine({ resetElement: true })
    attachedManifestUrl = manifestUrl
    selectedQuality.value = AUTO_QUALITY_VALUE
    // Let Safari play master.m3u8 natively with full ABR instead of forcing a single rung.
    video.src = manifestUrl
    video.load()
    if (!applyCachedNativeManifestOptions(manifestUrl)) {
      void loadNativeManifestQualityOptions(manifestUrl)
    }
  }

  function attachHlsJs(Hls, video, manifestUrl) {
    if (attachedManifestUrl === manifestUrl && hls) return
    destroyEngine({ resetElement: true })
    attachedManifestUrl = manifestUrl

    const instance = new Hls({
      enableWorker: true,
      lowLatencyMode: false,
      preferManagedMediaSource: false,
      startLevel: -1,
      // Review sessions are short-look dominant: cap how far ahead we buffer
      // (defaults are 600s/60MB) without touching rendition quality.
      maxBufferLength: 20,
      maxMaxBufferLength: 60,
      maxBufferSize: 20 * 1000 * 1000,
      backBufferLength: 30,
      autoStartLoad: false,
      startFragPrefetch: true,
    })
    hls = instance
    instance.on(Hls.Events.MANIFEST_PARSED, (_event, data) => {
      if (hls !== instance) return
      const levelEntries = (data?.levels || instance.levels || []).map((level, index) => ({
        width: Number(level?.width || 0),
        height: Number(level?.height || 0),
        index,
        sourceUrl: resolveSourceUrl(Array.isArray(level?.url) ? level.url[0] : level?.url, manifestUrl),
      }))
      setAvailableQualityOptions(levelEntries)
      try { instance.startLoad(0) } catch {}
    })
    instance.on(Hls.Events.FRAG_LOADED, () => {
      if (hls !== instance) return
      networkRecoveryCount = 0
    })
    instance.on(Hls.Events.ERROR, (_event, data) => {
      if (hls !== instance || !data?.fatal) return
      if (data.type === Hls.ErrorTypes.NETWORK_ERROR && networkRecoveryCount < MAX_NETWORK_RECOVERIES) {
        const delay = NETWORK_RECOVERY_DELAYS_MS[Math.min(networkRecoveryCount, NETWORK_RECOVERY_DELAYS_MS.length - 1)]
        networkRecoveryCount += 1
        clearRecoveryTimer()
        recoveryTimer = window.setTimeout(() => {
          recoveryTimer = null
          if (hls !== instance) return
          try { instance.startLoad() } catch {
            ctx.handleStreamError?.(data)
            destroyEngine()
          }
        }, delay)
        return
      }
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && mediaRecoveryCount < MAX_MEDIA_RECOVERIES) {
        mediaRecoveryCount += 1
        try {
          instance.recoverMediaError()
          return
        } catch {
          // Fall through to terminal teardown.
        }
      }
      ctx.handleStreamError?.(data)
      destroyEngine()
    })
    instance.attachMedia(video)
    instance.on(Hls.Events.MEDIA_ATTACHED, () => {
      if (hls === instance) instance.loadSource(manifestUrl)
    })
  }

  async function syncStreamAttachment() {
    const requestId = ++streamAttachmentRequestId
    const video = ctx.videoEl.value
    const manifestUrl = ctx.videoManifestUrl.value
    if (!shouldAttachStream() || !video || !manifestUrl) {
      destroyEngine()
      return
    }

    if (!supportsMediaSource()) {
      if (video.canPlayType('application/vnd.apple.mpegurl')) {
        attachNativeHls(video, manifestUrl)
        return
      }
      ctx.handleStreamError?.(new Error('HLS playback is not supported in this browser'))
      destroyEngine()
      return
    }

    let Hls
    try {
      const hlsModule = await import('hls.js')
      Hls = hlsModule.default
    } catch (error) {
      if (requestId === streamAttachmentRequestId) ctx.handleStreamError?.(error)
      return
    }
    if (
      requestId !== streamAttachmentRequestId
      || video !== ctx.videoEl.value
      || manifestUrl !== ctx.videoManifestUrl.value
      || !shouldAttachStream()
    ) return

    if (Hls.isSupported()) {
      attachHlsJs(Hls, video, manifestUrl)
      return
    }
    if (video.canPlayType('application/vnd.apple.mpegurl')) {
      attachNativeHls(video, manifestUrl)
      return
    }
    ctx.handleStreamError?.(new Error('HLS playback is not supported in this browser'))
    destroyEngine()
  }

  // Fetch the playback engine alongside the viewer UI and stream-status request, not
  // after both finish. Playback still attaches only when the stream is ready.
  watch(() => ctx.isViewingVideo.value, (viewingVideo) => {
    if (viewingVideo && !ctx.mediaUnavailable?.value && supportsMediaSource()) {
      void import('hls.js').catch(() => {})
    }
  }, { immediate: true })

  watch(
    [
      () => ctx.videoEl.value,
      () => ctx.videoManifestUrl.value,
      () => ctx.streamPreparing.value,
      () => ctx.streamProgress.value === 100,
      () => ctx.isViewingVideo.value,
      () => ctx.mediaUnavailable?.value,
    ],
    () => { void syncStreamAttachment() },
    { immediate: true },
  )

  onBeforeUnmount(() => { destroyEngine() })

  return {
    destroyStreamEngine: destroyEngine,
    qualityOptions,
    selectedQuality,
    selectedQualityLabel,
    scrubPreviewSourceUrl,
    setStreamQuality: applyQualitySelection,
  }
}
