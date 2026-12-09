import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

const DEFAULT_THRESHOLD = 40
const GRID_MIN_CARD_WIDTH = 360
const DEFAULT_DESKTOP_CARD_HEIGHT = 178
const DEFAULT_DESKTOP_EXTRAS_DELTA = 30
const DEFAULT_MOBILE_BASE_OVERHEAD = 224
const DEFAULT_MOBILE_EXTRAS_DELTA = 54
const DEFAULT_HEADING_HEIGHT = 34
const OVERSCAN_MIN_PX = 1200
const OVERSCAN_VIEWPORT_FACTOR = 1.5
const BUFFER_MIN_PX = 400
const BUFFER_VIEWPORT_FACTOR = 0.5

function findScrollParent(node) {
  let current = node?.parentElement
  while (current) {
    const overflowY = getComputedStyle(current).overflowY
    if (overflowY === 'auto' || overflowY === 'scroll') return current
    current = current.parentElement
  }
  return typeof window !== 'undefined' ? window : null
}

function getScrollerMetrics(scroller) {
  if (!scroller || scroller === window) {
    return {
      top: 0,
      height: typeof window !== 'undefined' ? window.innerHeight : 900,
      scrollTop: typeof window !== 'undefined' ? window.scrollY : 0,
    }
  }
  const rect = scroller.getBoundingClientRect()
  return {
    top: rect.top,
    height: rect.height || scroller.clientHeight || 900,
    scrollTop: scroller.scrollTop,
  }
}

function setScrollerScrollTop(scroller, nextScrollTop) {
  if (!scroller) return
  const clamped = Math.max(0, nextScrollTop)
  if (scroller === window) {
    window.scrollTo({ top: clamped, behavior: 'instant' })
  } else {
    scroller.scrollTop = clamped
  }
}

function binarySearchFirstBottomGte(bottoms, target) {
  let low = 0
  let high = bottoms.length - 1
  let result = bottoms.length
  while (low <= high) {
    const mid = (low + high) >>> 1
    if (bottoms[mid] >= target) {
      result = mid
      high = mid - 1
    } else {
      low = mid + 1
    }
  }
  return result
}

function binarySearchLastTopLte(tops, target) {
  let low = 0
  let high = tops.length - 1
  let result = -1
  while (low <= high) {
    const mid = (low + high) >>> 1
    if (tops[mid] <= target) {
      result = mid
      low = mid + 1
    } else {
      high = mid - 1
    }
  }
  return result
}

export function useTrackerVirtualList({
  containerRef,
  groups,
  showGroups,
  displayMode,
  isMobile,
  enabled,
  getItemKey,
  hasShotExtras,
  layoutSignature,
  pinnedItemIndex = computed(() => null),
  isArchive = false,
  threshold = DEFAULT_THRESHOLD,
}) {
  const containerWidth = ref(0)
  const viewportHeight = ref(typeof window !== 'undefined' ? window.innerHeight : 900)
  const windowRange = ref({ top: 0, bottom: 2600 })
  const measurementVersion = ref(0)

  // Keyed by stable shot key -> { height, hasExtras } so sorting/filtering keeps measured heights.
  const measuredCardHeights = new Map()
  // Track running averages for unmeasured cards (plain vs has-extras).
  let plainHeightSum = 0
  let plainHeightCount = 0
  let extrasHeightSum = 0
  let extrasHeightCount = 0
  let measuredFirstHeadingOuter = 0
  let measuredNextHeadingOuter = 0

  const observedElements = new Map() // HTMLElement -> { kind: 'card' | 'heading', key, hasExtras, isFirstHeading }
  const elementByCardKey = new Map()
  const elementByHeadingKey = new Map()
  const cardRefBinders = new Map() // key -> { fn, hasExtras }
  const headingRefBinders = new Map() // groupKey -> { fn, groupIndex }

  let scroller = null
  let scrollRafId = 0
  let containerResizeObserver = null
  let itemResizeObserver = null

  const isVirtualized = computed(() => {
    if (enabled && !enabled.value) return false
    let total = 0
    for (const group of groups.value || []) {
      total += group.items.length
      if (total > threshold) return true
    }
    return false
  })

  const isGridMode = computed(() => displayMode.value === 'grid' && !isMobile.value)

  const rowGap = computed(() => {
    if (isGridMode.value) return isArchive ? 18 : 20
    if (isMobile.value && isArchive) return 14
    return 10
  })

  const gridColumns = computed(() => {
    if (!isGridMode.value) return 1
    const width = containerWidth.value
    if (width <= 0) return 1
    const gap = rowGap.value
    return Math.max(1, Math.floor((width + gap) / (GRID_MIN_CARD_WIDTH + gap)))
  })

  function estimateCardHeight(hasExtras) {
    if (hasExtras && extrasHeightCount > 0) {
      return Math.round(extrasHeightSum / extrasHeightCount)
    }
    if (!hasExtras && plainHeightCount > 0) {
      return Math.round(plainHeightSum / plainHeightCount)
    }
    if (plainHeightCount > 0) {
      const delta = (isMobile.value || isGridMode.value)
        ? DEFAULT_MOBILE_EXTRAS_DELTA
        : DEFAULT_DESKTOP_EXTRAS_DELTA
      return Math.round(plainHeightSum / plainHeightCount) + (hasExtras ? delta : 0)
    }
    if (isGridMode.value || isMobile.value) {
      const cols = gridColumns.value
      const gap = rowGap.value
      const width = containerWidth.value > 0
        ? containerWidth.value
        : (typeof window !== 'undefined' ? window.innerWidth - 36 : 900)
      const cardWidth = cols > 1 ? (width - (cols - 1) * gap) / cols : width
      const thumbHeight = Math.max(120, ((cardWidth - 28) * 9) / 16 + 14)
      return Math.round(thumbHeight + DEFAULT_MOBILE_BASE_OVERHEAD + (hasExtras ? DEFAULT_MOBILE_EXTRAS_DELTA : 0))
    }
    return DEFAULT_DESKTOP_CARD_HEIGHT + (hasExtras ? DEFAULT_DESKTOP_EXTRAS_DELTA : 0)
  }

  function getCardHeight(item) {
    const key = getItemKey(item)
    const measured = measuredCardHeights.get(key)
    if (measured !== undefined) return measured.height
    return estimateCardHeight(Boolean(hasShotExtras?.(item.shot)))
  }

  function getHeadingOuterHeight(groupIndex) {
    if (!showGroups.value) return 0
    if (groupIndex === 0) {
      if (measuredFirstHeadingOuter > 0) return measuredFirstHeadingOuter
      return DEFAULT_HEADING_HEIGHT + (isMobile.value ? 14 : 2)
    }
    if (measuredNextHeadingOuter > 0) return measuredNextHeadingOuter
    return DEFAULT_HEADING_HEIGHT + (isMobile.value ? 14 : 16)
  }

  // Full vertical layout of all groups and visual rows. Recomputes on data, column, or measurement changes.
  const layout = computed(() => {
    // Establish dependency on batched measurement revisions.
    void measurementVersion.value

    const listGroups = groups.value || []
    const cols = gridColumns.value
    const gap = rowGap.value
    const includeHeading = Boolean(showGroups.value)

    const groupLayouts = []
    let cursorY = 0

    for (let g = 0; g < listGroups.length; g += 1) {
      const group = listGroups[g]
      const items = group.items || []
      const rowCount = Math.ceil(items.length / cols)
      const groupTop = cursorY
      const headingOuter = includeHeading ? getHeadingOuterHeight(g) : 0
      const bodyTop = includeHeading ? groupTop + headingOuter + gap : groupTop

      const rowTops = new Float64Array(rowCount)
      const rowBottoms = new Float64Array(rowCount)
      let rowCursor = 0

      for (let r = 0; r < rowCount; r += 1) {
        const startIdx = r * cols
        const endIdx = Math.min(items.length, startIdx + cols)
        let rowHeight = 0
        for (let i = startIdx; i < endIdx; i += 1) {
          const h = getCardHeight(items[i])
          if (h > rowHeight) rowHeight = h
        }
        rowTops[r] = rowCursor
        rowBottoms[r] = rowCursor + rowHeight
        rowCursor += rowHeight + (r < rowCount - 1 ? gap : 0)
      }

      const bodyTotalHeight = rowCursor
      const bodyBottom = bodyTop + bodyTotalHeight

      groupLayouts.push({
        group,
        groupIndex: g,
        groupTop,
        bodyTop,
        bodyBottom,
        bodyTotalHeight,
        rowCount,
        rowTops,
        rowBottoms,
        columns: cols,
      })

      cursorY = bodyBottom + (g < listGroups.length - 1 ? gap : 0)
    }

    return {
      groups: groupLayouts,
      totalHeight: cursorY,
      columns: cols,
      gap,
    }
  })

  const virtualGroups = computed(() => {
    const currentLayout = layout.value
    const { top: winTop, bottom: winBottom } = windowRange.value
    const pinnedIdx = pinnedItemIndex.value

    return currentLayout.groups.map((gl) => {
      const items = gl.group.items
      if (winTop > winBottom || gl.rowCount === 0 || gl.bodyBottom < winTop || gl.bodyTop > winBottom) {
        const pinnedItems = pinnedIdx !== null && pinnedIdx !== undefined
          ? items.filter(item => item.index === pinnedIdx).map(item => ({ item, pinnedOffscreen: true }))
          : []
        return {
          group: gl.group,
          groupIndex: gl.groupIndex,
          renderedEntries: pinnedItems,
          bodyStyle: { height: `${gl.bodyTotalHeight}px` },
          hasVisibleRows: false,
        }
      }

      const localTop = Math.max(0, winTop - gl.bodyTop)
      const localBottom = Math.min(gl.bodyTotalHeight, winBottom - gl.bodyTop)

      let startRow = binarySearchFirstBottomGte(gl.rowBottoms, localTop)
      let endRow = binarySearchLastTopLte(gl.rowTops, localBottom)

      if (startRow >= gl.rowCount || endRow < 0 || startRow > endRow) {
        const pinnedItems = pinnedIdx !== null && pinnedIdx !== undefined
          ? items.filter(item => item.index === pinnedIdx).map(item => ({ item, pinnedOffscreen: true }))
          : []
        return {
          group: gl.group,
          groupIndex: gl.groupIndex,
          renderedEntries: pinnedItems,
          bodyStyle: { height: `${gl.bodyTotalHeight}px` },
          hasVisibleRows: false,
        }
      }

      startRow = Math.max(0, startRow)
      endRow = Math.min(gl.rowCount - 1, endRow)

      const startItem = startRow * gl.columns
      const endItemExclusive = Math.min(items.length, (endRow + 1) * gl.columns)
      const renderedEntries = []
      let pinnedIncluded = false

      for (let i = startItem; i < endItemExclusive; i += 1) {
        const item = items[i]
        if (pinnedIdx !== null && pinnedIdx !== undefined && item.index === pinnedIdx) {
          pinnedIncluded = true
        }
        renderedEntries.push({ item, pinnedOffscreen: false })
      }

      if (pinnedIdx !== null && pinnedIdx !== undefined && !pinnedIncluded) {
        const pinnedItem = items.find(item => item.index === pinnedIdx)
        if (pinnedItem) {
          renderedEntries.push({ item: pinnedItem, pinnedOffscreen: true })
        }
      }

      const paddingTop = gl.rowTops[startRow]
      const paddingBottom = Math.max(0, gl.bodyTotalHeight - gl.rowBottoms[endRow])

      return {
        group: gl.group,
        groupIndex: gl.groupIndex,
        renderedEntries,
        bodyStyle: {
          paddingTop: paddingTop > 0 ? `${paddingTop}px` : undefined,
          paddingBottom: paddingBottom > 0 ? `${paddingBottom}px` : undefined,
        },
        hasVisibleRows: true,
      }
    })
  })

  function findAnchorRow(currentLayout, relViewTop) {
    if (relViewTop <= 0) return null
    for (let g = 0; g < currentLayout.groups.length; g += 1) {
      const gl = currentLayout.groups[g]
      if (gl.rowCount === 0) continue
      if (gl.bodyBottom < relViewTop) continue
      if (gl.bodyTop >= relViewTop) {
        return { groupIndex: g, rowIndex: 0, absoluteTop: gl.bodyTop }
      }
      const localY = relViewTop - gl.bodyTop
      const r = binarySearchFirstBottomGte(gl.rowBottoms, localY)
      if (r < gl.rowCount) {
        return { groupIndex: g, rowIndex: r, absoluteTop: gl.bodyTop + gl.rowTops[r] }
      }
    }
    return null
  }

  function updateWindow({ force = false } = {}) {
    if (!isVirtualized.value) return
    const containerEl = containerRef.value
    if (!containerEl) return

    const listRect = containerEl.getBoundingClientRect()
    // Ignore updates while hidden (e.g., MediaViewer open via v-show="false").
    if (listRect.width <= 0) return

    const metrics = getScrollerMetrics(scroller)
    if (metrics.height <= 0) return

    viewportHeight.value = metrics.height
    const relViewTop = metrics.top - listRect.top
    const relViewBottom = relViewTop + metrics.height
    const totalHeight = layout.value.totalHeight

    const overscanPx = Math.max(OVERSCAN_MIN_PX, Math.round(metrics.height * OVERSCAN_VIEWPORT_FACTOR))
    const minBufferPx = Math.max(BUFFER_MIN_PX, Math.round(metrics.height * BUFFER_VIEWPORT_FACTOR))

    if (!force) {
      const current = windowRange.value
      const listOffscreen = (relViewBottom + minBufferPx < 0) || (relViewTop - minBufferPx > totalHeight)
      if (listOffscreen) {
        if (current.top > current.bottom) return
      } else {
        const needTop = Math.max(0, relViewTop - minBufferPx)
        const needBottom = Math.min(totalHeight, relViewBottom + minBufferPx)
        const withinSizeBound = (current.bottom - current.top) <= (metrics.height + overscanPx * 2.5)
        if (current.top <= current.bottom && current.top <= needTop && current.bottom >= needBottom && withinSizeBound) {
          return
        }
      }
    }

    const rawTop = Math.floor(relViewTop - overscanPx)
    const rawBottom = Math.ceil(relViewBottom + overscanPx)
    const nextTop = Math.max(0, rawTop)
    const nextBottom = Math.min(totalHeight, rawBottom)
    if (
      windowRange.value.top !== nextTop
      || windowRange.value.bottom !== nextBottom
    ) {
      windowRange.value = { top: nextTop, bottom: nextBottom }
    }
  }

  function scheduleWindowUpdate({ force = false } = {}) {
    if (force) {
      if (scrollRafId) {
        cancelAnimationFrame(scrollRafId)
        scrollRafId = 0
      }
      updateWindow({ force: true })
      return
    }
    if (scrollRafId) return
    scrollRafId = requestAnimationFrame(() => {
      scrollRafId = 0
      updateWindow({ force: false })
    })
  }

  function handleScroll() {
    scheduleWindowUpdate({ force: false })
  }

  function clearMeasurements() {
    measuredCardHeights.clear()
    plainHeightSum = 0
    plainHeightCount = 0
    extrasHeightSum = 0
    extrasHeightCount = 0
    measuredFirstHeadingOuter = 0
    measuredNextHeadingOuter = 0
    measurementVersion.value += 1
  }

  function handleItemResizes(entries) {
    if (!isVirtualized.value || !entries.length) return
    const containerEl = containerRef.value
    if (!containerEl) return
    const listRect = containerEl.getBoundingClientRect()
    if (listRect.width <= 0) return

    const metrics = getScrollerMetrics(scroller)
    const relViewTop = metrics.top - listRect.top
    const anchorBefore = metrics.scrollTop > 0 ? findAnchorRow(layout.value, relViewTop) : null

    let changed = false

    for (const entry of entries) {
      const target = entry.target
      const meta = observedElements.get(target)
      if (!meta) continue

      const boxSize = Array.isArray(entry.borderBoxSize)
        ? entry.borderBoxSize[0]?.blockSize
        : entry.borderBoxSize?.blockSize
      const rawHeight = boxSize || entry.contentRect?.height || target.offsetHeight
      if (!rawHeight || rawHeight <= 0) continue

      if (meta.kind === 'heading') {
        const style = getComputedStyle(target)
        const outer = Math.round(
          rawHeight
          + (parseFloat(style.marginTop) || 0)
          + (parseFloat(style.marginBottom) || 0),
        )
        if (meta.isFirstHeading) {
          if (Math.abs(outer - measuredFirstHeadingOuter) >= 1) {
            measuredFirstHeadingOuter = outer
            changed = true
          }
        } else if (Math.abs(outer - measuredNextHeadingOuter) >= 1) {
          measuredNextHeadingOuter = outer
          changed = true
        }
        continue
      }

      const nextHeight = Math.round(rawHeight)
      const prev = measuredCardHeights.get(meta.key)
      if (prev !== undefined && Math.abs(nextHeight - prev.height) < 1 && prev.hasExtras === meta.hasExtras) {
        continue
      }

      if (prev !== undefined) {
        if (prev.hasExtras) {
          extrasHeightSum -= prev.height
          extrasHeightCount = Math.max(0, extrasHeightCount - 1)
        } else {
          plainHeightSum -= prev.height
          plainHeightCount = Math.max(0, plainHeightCount - 1)
        }
      }
      if (meta.hasExtras) {
        extrasHeightSum += nextHeight
        extrasHeightCount += 1
      } else {
        plainHeightSum += nextHeight
        plainHeightCount += 1
      }

      measuredCardHeights.set(meta.key, { height: nextHeight, hasExtras: meta.hasExtras })
      changed = true
    }

    if (!changed) return

    measurementVersion.value += 1

    if (anchorBefore) {
      const afterLayout = layout.value
      const gl = afterLayout.groups[anchorBefore.groupIndex]
      if (gl && anchorBefore.rowIndex < gl.rowCount) {
        const afterTop = gl.bodyTop + gl.rowTops[anchorBefore.rowIndex]
        const delta = Math.round(afterTop - anchorBefore.absoluteTop)
        if (delta !== 0) {
          setScrollerScrollTop(scroller, metrics.scrollTop + delta)
          windowRange.value = {
            top: Math.max(0, windowRange.value.top + delta),
            bottom: Math.min(afterLayout.totalHeight, Math.max(0, windowRange.value.bottom + delta)),
          }
        }
      }
    }
  }

  function ensureItemResizeObserver() {
    if (itemResizeObserver || typeof ResizeObserver === 'undefined') return itemResizeObserver
    itemResizeObserver = new ResizeObserver(handleItemResizes)
    return itemResizeObserver
  }

  function bindCardByKey(key, hasExtras, elementOrComponent) {
    const el = elementOrComponent?.$el || elementOrComponent
    const prevEl = elementByCardKey.get(key)
    const isOffscreenPinned = Boolean(el instanceof HTMLElement && el.classList.contains('is-virtual-pinned-offscreen'))

    if (!el || !(el instanceof HTMLElement) || isOffscreenPinned) {
      if (prevEl) {
        itemResizeObserver?.unobserve(prevEl)
        observedElements.delete(prevEl)
        elementByCardKey.delete(key)
      }
      return
    }

    if (prevEl === el) {
      const meta = observedElements.get(el)
      if (meta) {
        meta.hasExtras = hasExtras
      } else {
        observedElements.set(el, { kind: 'card', key, hasExtras })
        ensureItemResizeObserver()?.observe(el)
      }
      return
    }

    if (prevEl) {
      itemResizeObserver?.unobserve(prevEl)
      observedElements.delete(prevEl)
      elementByCardKey.delete(key)
    }

    elementByCardKey.set(key, el)
    observedElements.set(el, {
      kind: 'card',
      key,
      hasExtras,
    })
    ensureItemResizeObserver()?.observe(el)
  }

  function bindCardElement(item, elementOrComponent) {
    bindCardByKey(getItemKey(item), Boolean(hasShotExtras?.(item.shot)), elementOrComponent)
  }

  function getCardRefBinder(item) {
    const key = getItemKey(item)
    const hasExtras = Boolean(hasShotExtras?.(item.shot))
    let entry = cardRefBinders.get(key)
    if (entry) {
      entry.hasExtras = hasExtras
      const el = elementByCardKey.get(key)
      const meta = el ? observedElements.get(el) : null
      if (meta) meta.hasExtras = hasExtras
      return entry.fn
    }
    entry = {
      hasExtras,
      fn: (el) => {
        bindCardByKey(key, entry.hasExtras, el)
        if (!el) cardRefBinders.delete(key)
      },
    }
    cardRefBinders.set(key, entry)
    return entry.fn
  }

  function bindHeadingElement(groupKey, groupIndex, el) {
    const prevEl = elementByHeadingKey.get(groupKey)
    if (!el || !(el instanceof HTMLElement)) {
      if (prevEl) {
        itemResizeObserver?.unobserve(prevEl)
        observedElements.delete(prevEl)
        elementByHeadingKey.delete(groupKey)
      }
      return
    }

    const isFirstHeading = groupIndex === 0
    if (prevEl === el) {
      const meta = observedElements.get(el)
      if (meta) {
        meta.isFirstHeading = isFirstHeading
      } else {
        observedElements.set(el, { kind: 'heading', key: groupKey, isFirstHeading })
        ensureItemResizeObserver()?.observe(el)
      }
      return
    }

    if (prevEl) {
      itemResizeObserver?.unobserve(prevEl)
      observedElements.delete(prevEl)
      elementByHeadingKey.delete(groupKey)
    }
    elementByHeadingKey.set(groupKey, el)
    observedElements.set(el, {
      kind: 'heading',
      key: groupKey,
      isFirstHeading,
    })
    ensureItemResizeObserver()?.observe(el)
  }

  function getHeadingRefBinder(groupKey, groupIndex) {
    let entry = headingRefBinders.get(groupKey)
    if (entry) {
      entry.groupIndex = groupIndex
      const el = elementByHeadingKey.get(groupKey)
      const meta = el ? observedElements.get(el) : null
      if (meta) meta.isFirstHeading = groupIndex === 0
      return entry.fn
    }
    entry = {
      groupIndex,
      fn: (el) => {
        bindHeadingElement(groupKey, entry.groupIndex, el)
        if (!el) headingRefBinders.delete(groupKey)
      },
    }
    headingRefBinders.set(groupKey, entry)
    return entry.fn
  }

  function detachScroller() {
    if (scroller) {
      scroller.removeEventListener('scroll', handleScroll)
      scroller = null
    }
    if (typeof window !== 'undefined') {
      window.removeEventListener('resize', handleScroll)
    }
    if (scrollRafId) {
      cancelAnimationFrame(scrollRafId)
      scrollRafId = 0
    }
  }

  function attachContainer(containerEl) {
    detachScroller()
    containerResizeObserver?.disconnect()
    containerResizeObserver = null

    if (!containerEl) return

    const initialRect = containerEl.getBoundingClientRect()
    if (initialRect.width > 0) {
      containerWidth.value = Math.round(initialRect.width)
    }

    scroller = findScrollParent(containerEl)
    scroller?.addEventListener('scroll', handleScroll, { passive: true })
    if (typeof window !== 'undefined') {
      window.addEventListener('resize', handleScroll, { passive: true })
    }

    if (typeof ResizeObserver !== 'undefined') {
      containerResizeObserver = new ResizeObserver((entries) => {
        const entry = entries[0]
        const nextWidth = Math.round(
          (Array.isArray(entry?.borderBoxSize) ? entry.borderBoxSize[0]?.inlineSize : entry?.contentRect?.width)
          || containerEl.getBoundingClientRect().width
          || 0,
        )
        // Hidden container (e.g. MediaViewer open): preserve current metrics and measurements.
        if (nextWidth <= 0) return
        if (Math.abs(nextWidth - containerWidth.value) >= 1) {
          containerWidth.value = nextWidth
          clearMeasurements()
        }
        scheduleWindowUpdate({ force: true })
      })
      containerResizeObserver.observe(containerEl)
    }

    updateWindow({ force: true })
  }

  async function scrollToItem(predicate) {
    const containerEl = containerRef.value
    if (!containerEl) return false

    const currentLayout = layout.value
    let match = null
    for (const gl of currentLayout.groups) {
      const idx = gl.group.items.findIndex(predicate)
      if (idx >= 0) {
        const rowIndex = Math.floor(idx / gl.columns)
        const top = gl.bodyTop + gl.rowTops[rowIndex]
        const bottom = gl.bodyTop + gl.rowBottoms[rowIndex]
        match = { top, bottom, height: bottom - top }
        break
      }
    }
    if (!match) return false

    const activeScroller = scroller || findScrollParent(containerEl)
    const metrics = getScrollerMetrics(activeScroller)
    const listRect = containerEl.getBoundingClientRect()
    const listOffsetInScroller = listRect.top - metrics.top + metrics.scrollTop
    const targetCenterTop = listOffsetInScroller + match.top - Math.max(0, (metrics.height - match.height) / 2)

    setScrollerScrollTop(activeScroller, targetCenterTop)
    updateWindow({ force: true })
    await nextTick()
    return true
  }

  watch(
    [containerRef, isVirtualized],
    ([el, active]) => {
      if (el && active) {
        attachContainer(el)
      } else {
        detachScroller()
        containerResizeObserver?.disconnect()
        containerResizeObserver = null
      }
    },
    { flush: 'post', immediate: true },
  )

  watch(layoutSignature, () => {
    clearMeasurements()
    nextTick(() => updateWindow({ force: true }))
  })

  watch(groups, () => {
    if (!isVirtualized.value) return
    nextTick(() => updateWindow({ force: true }))
  })

  onBeforeUnmount(() => {
    detachScroller()
    containerResizeObserver?.disconnect()
    containerResizeObserver = null
    itemResizeObserver?.disconnect()
    itemResizeObserver = null
    observedElements.clear()
    elementByCardKey.clear()
    elementByHeadingKey.clear()
    cardRefBinders.clear()
    headingRefBinders.clear()
  })

  return {
    isVirtualized,
    gridColumns,
    virtualGroups,
    bindCardElement,
    bindHeadingElement,
    getCardRefBinder,
    getHeadingRefBinder,
    scrollToItem,
    refreshWindow: () => updateWindow({ force: true }),
  }
}
