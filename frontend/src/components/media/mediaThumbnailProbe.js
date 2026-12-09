import api from '../../lib/api'

const MAX_THUMBNAIL_CACHE_ENTRIES = 800

const thumbnailStateCache = new Map()
const thumbnailProbeRequests = new Map()
const observedThumbnails = new Map()
const visibilitySubscribers = new Set()
let thumbnailObserver = null

export function getThumbnailState(src) {
  if (!thumbnailStateCache.has(src)) return undefined
  const state = thumbnailStateCache.get(src)
  thumbnailStateCache.delete(src)
  thumbnailStateCache.set(src, state)
  return state
}

export function setThumbnailState(src, state) {
  thumbnailStateCache.delete(src)
  thumbnailStateCache.set(src, state)
  while (thumbnailStateCache.size > MAX_THUMBNAIL_CACHE_ENTRIES) {
    thumbnailStateCache.delete(thumbnailStateCache.keys().next().value)
  }
}

export function clearThumbnailState(src) {
  thumbnailStateCache.delete(src)
}

function createAbortError() {
  const error = new Error('Thumbnail probe aborted')
  error.name = 'AbortError'
  return error
}

export function probeThumbnail(src, { signal } = {}) {
  if (signal?.aborted) return Promise.reject(createAbortError())

  let entry = thumbnailProbeRequests.get(src)
  if (!entry) {
    const controller = new AbortController()
    const promise = api.head(src, {
      skipConnectionRecovery: true,
      signal: controller.signal,
      validateStatus: status => (status >= 200 && status < 300) || status === 404 || status === 415,
    })
      .then((response) => {
        const status = Number(response?.status || 0)
        const contentType = String(response?.headers?.['content-type'] || '').toLowerCase()
        if (status === 202 || contentType.includes('image/svg+xml')) {
          setThumbnailState(src, 'pending')
          return { state: 'pending', status }
        }
        if (status >= 200 && status < 300) {
          setThumbnailState(src, 'ready')
          return { state: 'ready', status }
        }
        setThumbnailState(src, 'unavailable')
        return { state: 'unavailable', status }
      })
      .finally(() => {
        if (thumbnailProbeRequests.get(src) === entry) thumbnailProbeRequests.delete(src)
      })
    entry = { controller, promise, waiters: 0 }
    thumbnailProbeRequests.set(src, entry)
  }

  entry.waiters += 1
  let released = false
  const release = () => {
    if (released) return
    released = true
    entry.waiters -= 1
    if (entry.waiters <= 0) entry.controller.abort()
  }

  if (!signal) {
    return entry.promise.finally(release)
  }

  return new Promise((resolve, reject) => {
    const onAbort = () => {
      release()
      reject(createAbortError())
    }
    signal.addEventListener('abort', onAbort, { once: true })
    entry.promise.then(
      (result) => {
        signal.removeEventListener('abort', onAbort)
        release()
        resolve(result)
      },
      (error) => {
        signal.removeEventListener('abort', onAbort)
        release()
        reject(error)
      },
    )
  })
}

function getThumbnailObserver() {
  if (thumbnailObserver || typeof IntersectionObserver === 'undefined') return thumbnailObserver
  thumbnailObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => observedThumbnails.get(entry.target)?.(entry.isIntersecting))
  }, { rootMargin: '400px 0px' })
  return thumbnailObserver
}

export function observeThumbnail(element, callback) {
  const observer = getThumbnailObserver()
  if (!observer) {
    callback(true)
    return () => {}
  }
  observedThumbnails.set(element, callback)
  observer.observe(element)
  return () => {
    observer.unobserve(element)
    observedThumbnails.delete(element)
    if (observedThumbnails.size === 0) {
      observer.disconnect()
      thumbnailObserver = null
    }
  }
}

function notifyVisibilitySubscribers() {
  const visible = document.visibilityState !== 'hidden'
  visibilitySubscribers.forEach((callback) => callback(visible))
}

export function subscribeToThumbnailVisibility(callback) {
  if (typeof document === 'undefined') return () => {}
  if (visibilitySubscribers.size === 0) {
    document.addEventListener('visibilitychange', notifyVisibilitySubscribers)
  }
  visibilitySubscribers.add(callback)
  return () => {
    visibilitySubscribers.delete(callback)
    if (visibilitySubscribers.size === 0) {
      document.removeEventListener('visibilitychange', notifyVisibilitySubscribers)
    }
  }
}
