import { computed, getCurrentScope, onScopeDispose, ref, watch } from 'vue'
import api, { isCanceledRequest } from '../lib/api'
import { useDocumentVisible } from './useDocumentVisible'

const ACTIVITY_POLL_DELAYS_MS = [15_000, 30_000, 60_000]
const ACTIVITY_LIMIT = 25
const INITIAL_ACTIVITY_DAYS = 2
const LOAD_MORE_ACTIVITY_DAYS = 1

export function useGlobalTrackerActivity({ currentUser, shareMode }) {
  const documentVisible = useDocumentVisible()
  const items = ref([])
  const loading = ref(false)
  const loadError = ref(false)
  const open = ref(false)
  const nextCursor = ref(null)
  const unreadCount = ref(0)
  const readStatus = ref('unread')
  const loadedCalendarDays = ref(INITIAL_ACTIVITY_DAYS)
  let pollTimer = null
  let pollErrorCount = 0
  let activeRequest = null

  const activityUserId = computed(() => !shareMode.value ? currentUser.value?.id : null)
  const hasMore = computed(() => nextCursor.value !== null)

  function cancelActivityLoad() {
    activeRequest?.abort()
    activeRequest = null
    loading.value = false
  }

  async function loadActivity({
    append = false,
    before = null,
    silent = false,
    calendarDays = loadedCalendarDays.value,
    lightweight = false,
  } = {}) {
    if (!activityUserId.value || activeRequest) return false

    const controller = new AbortController()
    activeRequest = controller
    loading.value = !silent
    try {
      const params = {
        limit: lightweight ? 1 : ACTIVITY_LIMIT,
        calendar_days: Math.max(1, calendarDays),
        read_status: readStatus.value,
      }
      if (before !== null) {
        params.before_created_at = before.createdAt
        params.before_id = before.id
      }
      const { data } = await api.get('/api/notifications/feed', {
        params,
        signal: controller.signal,
        ...(silent ? { skipConnectionRecovery: true } : {}),
      })
      if (controller.signal.aborted) return false

      const nextUnread = Number(data?.unread_count || 0)
      const nextItems = Array.isArray(data?.items) ? data.items : []
      unreadCount.value = nextUnread
      loadError.value = false
      pollErrorCount = 0

      if (!lightweight) {
        const nextNextCursor = data?.next_before_created_at && data?.next_before_id
          ? { createdAt: data.next_before_created_at, id: data.next_before_id }
          : null
        const unchanged = !append
          && items.value.length === nextItems.length
          && items.value[0]?.id === nextItems[0]?.id
          && nextCursor.value?.id === nextNextCursor?.id
          && nextCursor.value?.createdAt === nextNextCursor?.createdAt
        if (!unchanged) {
          items.value = append ? [...items.value, ...nextItems] : nextItems
          nextCursor.value = nextNextCursor
        }
      }
      return true
    } catch (error) {
      if (isCanceledRequest(error, controller.signal)) return false
      if (silent) {
        pollErrorCount = Math.min(pollErrorCount + 1, ACTIVITY_POLL_DELAYS_MS.length - 1)
      } else {
        console.error('Failed to load global tracker activity')
      }
      if (!append && !silent) {
        items.value = []
        nextCursor.value = null
        loadError.value = true
      }
      return false
    } finally {
      if (activeRequest === controller) {
        activeRequest = null
        loading.value = false
      }
    }
  }

  async function refreshActivity({ silent = false, lightweight = false } = {}) {
    return loadActivity({ silent, lightweight, calendarDays: loadedCalendarDays.value })
  }

  async function loadMoreActivity() {
    if (!hasMore.value || loading.value) return
    const loaded = await loadActivity({ append: true, before: nextCursor.value, calendarDays: LOAD_MORE_ACTIVITY_DAYS })
    if (loaded) loadedCalendarDays.value += LOAD_MORE_ACTIVITY_DAYS
  }

  async function setActivityReadStatus(nextStatus) {
    const normalized = nextStatus === 'read' ? 'read' : 'unread'
    if (readStatus.value === normalized) return
    cancelActivityLoad()
    readStatus.value = normalized
    items.value = []
    nextCursor.value = null
    loadedCalendarDays.value = INITIAL_ACTIVITY_DAYS
    await loadActivity({ silent: false })
  }

  async function markActivitySeen() {
    const latest = items.value[0]
    if (!latest?.id) return
    const userId = activityUserId.value
    try {
      await api.post('/api/notifications/read', {
        event_id: latest.id,
        scope: 'default',
        filter: 'all',
      })
      if (activityUserId.value !== userId) return
      cancelActivityLoad()
      unreadCount.value = 0
      loadError.value = false
      if (readStatus.value === 'unread') {
        items.value = []
        nextCursor.value = null
        loadedCalendarDays.value = INITIAL_ACTIVITY_DAYS
      } else {
        await refreshActivity({ silent: true })
      }
    } catch (error) {
      console.error('Failed to mark notifications read')
    }
  }

  function toggleActivityTray() {
    open.value = !open.value
    if (open.value) {
      pollErrorCount = 0
      cancelActivityLoad()
      void refreshActivity({ silent: items.value.length > 0, lightweight: false })
    }
  }

  function closeActivityTray() {
    open.value = false
  }

  function stopPolling() {
    if (pollTimer !== null) {
      window.clearTimeout(pollTimer)
      pollTimer = null
    }
  }

  function scheduleNextPoll() {
    stopPolling()
    if (!activityUserId.value || !documentVisible.value || typeof window === 'undefined') return
    const delay = ACTIVITY_POLL_DELAYS_MS[Math.min(pollErrorCount, ACTIVITY_POLL_DELAYS_MS.length - 1)]
    pollTimer = window.setTimeout(async () => {
      pollTimer = null
      if (!activityUserId.value || !documentVisible.value) return
      await refreshActivity({ silent: true, lightweight: !open.value })
      scheduleNextPoll()
    }, delay)
  }

  watch([activityUserId, documentVisible], ([userId, visible], previous = []) => {
    const [previousUserId, wasVisible] = previous
    if (userId !== previousUserId || !userId) {
      cancelActivityLoad()
      pollErrorCount = 0
      items.value = []
      nextCursor.value = null
      unreadCount.value = 0
      loadError.value = false
      readStatus.value = 'unread'
      loadedCalendarDays.value = INITIAL_ACTIVITY_DAYS
      closeActivityTray()
    }

    if (!userId || !visible) {
      stopPolling()
      return
    }

    const isInitialLoad = userId !== previousUserId
    const resumed = wasVisible === false
    if (isInitialLoad || resumed) {
      pollErrorCount = 0
      void refreshActivity({ silent: true, lightweight: !open.value }).finally(() => {
        scheduleNextPoll()
      })
      return
    }
    scheduleNextPoll()
  }, { immediate: true })

  if (getCurrentScope()) onScopeDispose(() => {
    stopPolling()
    cancelActivityLoad()
  })

  return {
    globalActivityItems: items,
    globalActivityLoading: loading,
    globalActivityError: loadError,
    globalActivityOpen: open,
    globalActivityHasMore: hasMore,
    globalActivityUnreadCount: unreadCount,
    globalActivityReadStatus: readStatus,
    setGlobalActivityReadStatus: setActivityReadStatus,
    toggleGlobalActivityTray: toggleActivityTray,
    closeGlobalActivityTray: closeActivityTray,
    refreshGlobalActivity: refreshActivity,
    loadMoreGlobalActivity: loadMoreActivity,
    markGlobalActivitySeen: markActivitySeen,
    stopGlobalActivityPolling: stopPolling,
  }
}
