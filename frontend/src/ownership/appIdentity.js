import { inject, provide, ref } from 'vue'
import api from '../lib/api'
import { normalizeExternalHttpUrl } from '../utils/textSanitization'

export const appIdentityStoreKey = Symbol('vueio.appIdentityStore')

function normalizeIdentity(value = {}) {
  return {
    team_name: String(value?.team_name || '').trim() || 'Vue',
    website_url: normalizeExternalHttpUrl(value?.website_url),
    logo_upload_name: String(value?.logo_upload_name || '').trim(),
    logo_url: String(value?.logo_url || '').trim(),
  }
}

const IDENTITY_STORAGE_KEY = 'vueio.appIdentity.v1'

function readCachedIdentity() {
  try {
    const raw = globalThis.localStorage?.getItem(IDENTITY_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

function writeCachedIdentity(value) {
  try {
    globalThis.localStorage?.setItem(IDENTITY_STORAGE_KEY, JSON.stringify(value))
  } catch {
    // Storage may be unavailable or full.
  }
}

export function createAppIdentityStore({ client = api, logger = console } = {}) {
  const identity = ref(normalizeIdentity(readCachedIdentity() || {}))

  function update(value) {
    const normalized = normalizeIdentity(value)
    identity.value = normalized
    writeCachedIdentity(normalized)
  }

  async function load() {
    try {
      const { data } = await client.get('/api/identity')
      update(data)
    } catch (error) {
      logger.warn('Failed to load app identity:', error)
    }
  }

  return { identity, update, load }
}

export function provideAppIdentityStore(store) {
  provide(appIdentityStoreKey, store)
  return store
}

export function useAppIdentityStore() {
  const store = inject(appIdentityStoreKey, null)
  if (!store) throw new Error('App identity store has not been provided')
  return store
}
