const MAX_CACHE_ENTRIES = 48
const DEFAULT_STALE_TIME_MS = 20_000

const payloads = new Map()
const keyAliases = new Map()
const inFlightRequests = new Map()

function clonePayload(value) {
  if (value === undefined) return undefined
  if (typeof structuredClone === 'function') return structuredClone(value)
  return JSON.parse(JSON.stringify(value))
}

function resolveCanonicalKey(key) {
  return keyAliases.get(key) || key
}

function deleteEntry(canonicalKey) {
  const existing = payloads.get(canonicalKey)
  if (!existing) return
  for (const alias of existing.aliases) {
    if (keyAliases.get(alias) === canonicalKey) keyAliases.delete(alias)
  }
  payloads.delete(canonicalKey)
}

function detachAlias(alias) {
  const previousCanonical = keyAliases.get(alias)
  if (!previousCanonical) return
  keyAliases.delete(alias)
  payloads.get(previousCanonical)?.aliases?.delete(alias)
}

function touch(canonicalKey, entry) {
  payloads.delete(canonicalKey)
  payloads.set(canonicalKey, entry)
  while (payloads.size > MAX_CACHE_ENTRIES) {
    deleteEntry(payloads.keys().next().value)
  }
}

function scopedPart(value) {
  return encodeURIComponent(String(value ?? ''))
}

export function workspaceCacheKey(kind, scope, ...parts) {
  return [kind, scope || 'session', ...parts].map(scopedPart).join(':')
}

export function readWorkspacePayload(key) {
  const canonicalKey = resolveCanonicalKey(key)
  if (!payloads.has(canonicalKey)) return undefined
  const entry = payloads.get(canonicalKey)
  touch(canonicalKey, entry)
  return clonePayload(entry.value)
}

export function isWorkspacePayloadFresh(key, maxAgeMs = DEFAULT_STALE_TIME_MS) {
  const canonicalKey = resolveCanonicalKey(key)
  const entry = payloads.get(canonicalKey)
  if (!entry) return false
  return (Date.now() - entry.updatedAt) < maxAgeMs
}

export const isFresh = isWorkspacePayloadFresh

export function writeWorkspacePayload(key, value, { aliases = [] } = {}) {
  detachAlias(key)
  deleteEntry(key)

  const aliasSet = new Set()
  for (const alias of aliases) {
    if (!alias || alias === key) continue
    detachAlias(alias)
    if (payloads.has(alias)) deleteEntry(alias)
    keyAliases.set(alias, key)
    aliasSet.add(alias)
  }

  touch(key, {
    value: clonePayload(value),
    updatedAt: Date.now(),
    aliases: aliasSet,
  })
  return value
}

export function invalidateWorkspacePayload(prefix) {
  const toDelete = new Set()
  for (const key of payloads.keys()) {
    if (key.startsWith(prefix)) toDelete.add(key)
  }
  for (const [alias, canonicalKey] of keyAliases.entries()) {
    if (alias.startsWith(prefix) || canonicalKey.startsWith(prefix)) {
      toDelete.add(canonicalKey)
    }
  }
  for (const canonicalKey of toDelete) {
    deleteEntry(canonicalKey)
  }
  // A refresh after an edit must not reuse a snapshot requested before the edit.
  for (const key of inFlightRequests.keys()) {
    if (key.startsWith(prefix)) inFlightRequests.delete(key)
  }
}

export function invalidateTrackerPayloads(scope, projectId) {
  invalidateWorkspacePayload(workspaceCacheKey('tracker', scope, projectId))
}

export function requestWorkspacePayload(key, loader) {
  const existing = inFlightRequests.get(key)
  if (existing) return existing

  const request = Promise.resolve()
    .then(loader)
    .finally(() => {
      if (inFlightRequests.get(key) === request) inFlightRequests.delete(key)
    })
  inFlightRequests.set(key, request)
  return request
}

export function resetWorkspacePayloadCache() {
  payloads.clear()
  keyAliases.clear()
  inFlightRequests.clear()
}
