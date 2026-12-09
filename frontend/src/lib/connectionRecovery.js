import { readonly, ref } from 'vue'
import { isCanceledRequest } from './api'

const RETRY_DELAYS_MS = [2000, 4000, 8000, 15000, 30000]
const PROBE_TIMEOUT_MS = 5000

const connectionLost = ref(false)
let retryTimer = null
let retryAttempt = 0
let probeInFlight = false
let probeController = null
let listenersAttached = false
let interceptorInstalled = false
let updateRecoveryActive = false
let observedVersion = null
let observedBootId = null

function isConnectionFailure(error) {
  const status = Number(error?.response?.status || 0)
  return !isCanceledRequest(error) && (!error?.response || [502, 503, 504].includes(status))
}

function isOffline() {
  return typeof navigator !== 'undefined' && navigator.onLine === false
}

function isHidden() {
  return typeof document !== 'undefined' && document.hidden === true
}

function canProbeNow() {
  return !updateRecoveryActive && connectionLost.value && !isHidden() && !isOffline()
}

function jitterDelay(baseMs) {
  return Math.round(baseMs * (0.85 + Math.random() * 0.3))
}

function clearRetryTimer() {
  if (retryTimer !== null) {
    window.clearTimeout(retryTimer)
    retryTimer = null
  }
}

function abortActiveProbe() {
  if (probeController) {
    probeController.abort()
    probeController = null
  }
}

function observeServerIdentity(payload) {
  const nextVersion = typeof payload?.version === 'string' && payload.version.trim()
    ? payload.version.trim()
    : null
  const nextBootId = typeof payload?.boot_id === 'string' && payload.boot_id.trim()
    ? payload.boot_id.trim()
    : null
  const versionChanged = Boolean(observedVersion && nextVersion && nextVersion !== observedVersion)
  if (nextVersion) observedVersion = nextVersion
  if (nextBootId) observedBootId = nextBootId
  return versionChanged
}

function handleResumeEvent() {
  if (!canProbeNow()) return
  retryAttempt = 0
  clearRetryTimer()
  void checkReadiness()
}

function attachResumeListeners() {
  if (listenersAttached || typeof window === 'undefined') return
  listenersAttached = true
  window.addEventListener('online', handleResumeEvent)
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleResumeEvent)
  }
}

function detachResumeListeners() {
  if (!listenersAttached || typeof window === 'undefined') return
  listenersAttached = false
  window.removeEventListener('online', handleResumeEvent)
  if (typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', handleResumeEvent)
  }
}

function scheduleNextProbe() {
  clearRetryTimer()
  if (!canProbeNow()) return
  const baseDelay = RETRY_DELAYS_MS[Math.min(retryAttempt, RETRY_DELAYS_MS.length - 1)]
  retryAttempt += 1
  retryTimer = window.setTimeout(() => {
    retryTimer = null
    void checkReadiness()
  }, jitterDelay(baseDelay))
}

async function checkReadiness() {
  clearRetryTimer()
  if (!canProbeNow() || probeInFlight) return

  probeInFlight = true
  const controller = new AbortController()
  probeController = controller
  const timeoutTimer = window.setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS)

  try {
    const response = await fetch('/api/health/ready', {
      cache: 'no-store',
      credentials: 'same-origin',
      signal: controller.signal,
    })
    if (updateRecoveryActive) return
    if (response.ok) {
      const payload = await response.json().catch(() => null)
      const versionChanged = observeServerIdentity(payload)
      retryAttempt = 0
      clearRetryTimer()
      detachResumeListeners()
      if (versionChanged) {
        window.location.reload()
        return
      }
      connectionLost.value = false
      return
    }
  } catch {
    // The service is unreachable or restarting. Back off before checking again.
  } finally {
    window.clearTimeout(timeoutTimer)
    if (probeController === controller) probeController = null
    probeInFlight = false
  }

  scheduleNextProbe()
}

function beginConnectionRecovery() {
  if (connectionLost.value || updateRecoveryActive) return
  connectionLost.value = true
  retryAttempt = 0
  attachResumeListeners()
  void checkReadiness()
}

export function requestConnectionCheck() {
  if (updateRecoveryActive || !connectionLost.value) return
  retryAttempt = 0
  clearRetryTimer()
  void checkReadiness()
}

export function installConnectionRecovery(api) {
  if (interceptorInstalled) return
  interceptorInstalled = true
  api.interceptors.response.use(
    (response) => {
      if (response?.config?.url?.includes('/api/health/ready') && response?.data) {
        observeServerIdentity(response.data)
      }
      return response
    },
    (error) => {
      if (!error?.config?.skipConnectionRecovery && isConnectionFailure(error)) beginConnectionRecovery()
      return Promise.reject(error)
    },
  )
}

export function useConnectionRecovery() {
  return {
    connectionLost: readonly(connectionLost),
    requestConnectionCheck,
  }
}

// The Updates page owns recovery until the host confirms the new version is healthy.
export function setUpdateRecoveryActive(active) {
  updateRecoveryActive = active
  if (active) {
    clearRetryTimer()
    abortActiveProbe()
    detachResumeListeners()
    retryAttempt = 0
    connectionLost.value = false
  }
}
