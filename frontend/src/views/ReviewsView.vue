<template>
  <div class="projects-list reviews-view">
    <!-- ═══ REVIEWS INDEX ══════════════════════════════════════════════════ -->
    <template v-if="!reviewId">
      <header class="v-page-header v-page-header-compact reviews-header">
        <div class="reviews-heading">
          <h1 class="v-page-title">Reviews</h1>
          <p class="reviews-summary">
            <span class="reviews-summary__item">
              <svg class="icon" aria-hidden="true"><use href="#icon-lock" /></svg>
              Private to your account
            </span>
            <template v-if="filteredRows.length">
              <span class="reviews-summary__divider" aria-hidden="true"></span>
              <span>{{ filteredRows.length }} {{ archived ? 'archived' : 'active' }}</span>
            </template>
            <template v-if="totalOpenNotes">
              <span class="reviews-summary__divider" aria-hidden="true"></span>
              <span class="reviews-summary__accent">{{ totalOpenNotes }} open {{ totalOpenNotes === 1 ? 'note' : 'notes' }}</span>
            </template>
          </p>
        </div>

        <div class="v-page-actions reviews-toolbar">
          <label class="reviews-search" aria-label="Filter reviews">
            <svg class="icon" aria-hidden="true"><use href="#icon-search" /></svg>
            <input
              v-model.trim="searchQuery"
              type="search"
              placeholder="Filter reviews…"
              autocomplete="off"
            >
            <button
              v-if="searchQuery"
              type="button"
              class="reviews-search__clear"
              aria-label="Clear filter"
              @click="searchQuery = ''"
            >
              <svg class="icon" aria-hidden="true"><use href="#icon-close" /></svg>
            </button>
          </label>

          <VMenu
            v-if="projects.length"
            :open="projectFilterMenuOpen"
            align="end"
            teleport
            :min-width="220"
            @update:open="open => !open && (projectFilterMenuOpen = false)"
          >
            <template #trigger="{ triggerProps }">
              <button
                type="button"
                class="v-btn v-btn-secondary reviews-filter-btn"
                :class="{ 'is-filtered': Boolean(projectFilter) }"
                v-bind="triggerProps"
                @click="projectFilterMenuOpen = !projectFilterMenuOpen"
              >
                <svg class="icon" aria-hidden="true"><use href="#icon-project" /></svg>
                <span class="v-truncate reviews-filter-label">{{ projectFilter ? (projectTitle(projectFilter) || 'Project') : 'All projects' }}</span>
                <svg class="icon" aria-hidden="true"><use href="#icon-chevron-down" /></svg>
              </button>
            </template>
            <div class="v-section-label v-dropdown-label">Filter by project</div>
            <button
              type="button"
              class="v-dropdown-item reviews-menu-option"
              role="menuitemradio"
              :aria-checked="!projectFilter"
              @click="selectProjectFilter('')"
            >
              <span>All projects</span>
              <svg v-if="!projectFilter" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
            </button>
            <div class="v-dropdown-divider"></div>
            <button
              v-for="p in projects"
              :key="p.id"
              type="button"
              class="v-dropdown-item reviews-menu-option"
              role="menuitemradio"
              :aria-checked="projectFilter === p.id"
              @click="selectProjectFilter(p.id)"
            >
              <span class="v-truncate">{{ p.title }}</span>
              <svg v-if="projectFilter === p.id" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
            </button>
          </VMenu>

          <div class="project-view-toggle" role="group" aria-label="Review state">
            <button type="button" :aria-pressed="!archived" @click="archived = false">Active</button>
            <button type="button" :aria-pressed="archived" @click="archived = true">Archived</button>
          </div>

          <div class="project-view-toggle" role="group" aria-label="Review layout">
            <button type="button" title="Grid view" aria-label="Grid view" :aria-pressed="viewMode === 'grid'" @click="setViewMode('grid')">
              <svg class="icon" aria-hidden="true"><use href="#icon-grid" /></svg>
            </button>
            <button type="button" title="List view" aria-label="List view" :aria-pressed="viewMode === 'list'" @click="setViewMode('list')">
              <svg class="icon" aria-hidden="true"><use href="#icon-list" /></svg>
            </button>
          </div>
        </div>
      </header>

      <div v-if="error" class="v-empty-state" role="alert">
        <svg class="icon v-empty-state-icon"><use href="#icon-alert" /></svg>
        <p class="v-empty-state-title">Could not load reviews</p>
        <p class="v-empty-state-hint">{{ error }}</p>
        <button type="button" class="v-btn v-btn-secondary v-btn-sm" @click="load()">Retry</button>
      </div>

      <div v-else-if="busy && !rows.length" class="reviews-skeleton-grid" aria-label="Loading reviews">
        <div v-for="i in 6" :key="i" class="v-card reviews-skeleton-card">
          <div class="reviews-skeleton-thumb"></div>
          <div class="reviews-skeleton-body">
            <span class="reviews-skeleton-bar is-title"></span>
            <span class="reviews-skeleton-bar is-meta"></span>
          </div>
        </div>
      </div>

      <div v-else-if="!filteredRows.length" class="v-empty-state" role="status">
        <svg class="icon v-empty-state-icon"><use href="#icon-video" /></svg>
        <p class="v-empty-state-title">
          {{ searchQuery || projectFilter ? 'No matching reviews' : archived ? 'No archived reviews' : 'No active reviews yet' }}
        </p>
        <p class="v-empty-state-hint">
          {{
            searchQuery || projectFilter
              ? 'Try clearing the search or project filter.'
              : archived
                ? 'Inactive reviews move here after 30 days and keep their links working.'
                : 'When an agent sends previews or files for quick review, they appear here without cluttering your projects.'
          }}
        </p>
        <button
          v-if="searchQuery || projectFilter"
          type="button"
          class="v-btn v-btn-secondary v-btn-sm"
          @click="clearFilters"
        >
          Clear filters
        </button>
      </div>

      <!-- Index Grid -->
      <div v-else-if="viewMode === 'grid'" class="file-grid v-projects-grid reviews-index-grid">
        <article
          v-for="entry in filteredRows"
          :key="entry.id"
          class="v-card v-card-interactive file-card v-project-card review-index-card"
          :class="{ 'has-open-menu': indexMenuOpen === entry.id }"
          role="link"
          tabindex="0"
          :aria-label="`Open review ${entry.title}`"
          @click="openReview(entry.id)"
          @keydown.enter.self="openReview(entry.id)"
          @keydown.space.prevent.self="openReview(entry.id)"
        >
          <div class="v-project-thumb review-index-thumb">
            <div class="v-project-thumb-blank" :style="identityColorStyle(entry.id)">
              <span class="v-project-thumb-initials">{{ reviewInitials(entry.title) }}</span>
            </div>
            <VMediaThumbnail
              v-if="coverThumb(entry)"
              :src="coverThumb(entry)"
              :model="Boolean(entry.preview?.is_model)"
              class="v-project-cover"
            />
            <span class="review-pill review-pill--bottom-left">
              R{{ entry.latest_round }}
              <template v-if="entry.item_count"> · {{ entry.item_count }} {{ entry.item_count === 1 ? 'file' : 'files' }}</template>
            </span>
            <span v-if="entry.open_note_count" class="review-pill review-pill--accent review-pill--top-right">
              <svg class="icon" aria-hidden="true"><use href="#icon-comment" /></svg>
              {{ entry.open_note_count }}
            </span>
            <div class="v-card-overflow" :class="{ 'is-open': indexMenuOpen === entry.id }" @click.stop>
              <VMenu
                :open="indexMenuOpen === entry.id"
                align="end"
                teleport
                @update:open="open => !open && (indexMenuOpen = '')"
              >
                <template #trigger="{ triggerProps }">
                  <VOverflowButton
                    floating
                    v-bind="triggerProps"
                    :active="indexMenuOpen === entry.id"
                    @click="indexMenuOpen = indexMenuOpen === entry.id ? '' : entry.id"
                  />
                </template>
                <button type="button" class="v-dropdown-item" @click="indexMenuOpen = ''; openReview(entry.id)">
                  <svg class="icon" aria-hidden="true"><use href="#icon-play" /></svg>
                  Open review
                </button>
                <button type="button" class="v-dropdown-item" @click="indexMenuOpen = ''; copyUrl(entry.url || `${originUrl}/reviews/${entry.id}`)">
                  <svg class="icon" aria-hidden="true"><use href="#icon-copy" /></svg>
                  Copy link
                </button>
                <div class="v-dropdown-divider"></div>
                <button type="button" class="v-dropdown-item" @click="indexMenuOpen = ''; toggleArchiveEntry(entry)">
                  <svg class="icon" aria-hidden="true"><use href="#icon-folder" /></svg>
                  {{ entry.archived ? 'Restore review' : 'Archive review' }}
                </button>
              </VMenu>
            </div>
          </div>

          <div class="v-project-body">
            <div class="v-project-title" :title="entry.title">{{ entry.title }}</div>
            <div class="v-project-meta">
              <span v-if="entry.project_id" class="v-project-meta-item v-truncate">
                <svg class="icon" aria-hidden="true"><use href="#icon-project" /></svg>
                {{ projectTitle(entry.project_id) || 'Project' }}
              </span>
              <span v-else class="v-project-meta-item">
                <svg class="icon" aria-hidden="true"><use href="#icon-lock" /></svg>
                Private
              </span>
              <time class="v-project-meta-item review-meta-time" :datetime="isoTime(entry.updated_at)">
                {{ formatActivityRelativeTimestamp(entry.updated_at) }}
              </time>
            </div>
          </div>
        </article>
      </div>

      <!-- Index List -->
      <div v-else class="v-surface-panel reviews-list-table">
        <div
          v-for="entry in filteredRows"
          :key="entry.id"
          class="review-list-row"
          role="link"
          tabindex="0"
          :aria-label="`Open review ${entry.title}`"
          @click="openReview(entry.id)"
          @keydown.enter.self="openReview(entry.id)"
          @keydown.space.prevent.self="openReview(entry.id)"
        >
          <div class="review-list-thumb" :style="identityColorStyle(entry.id)">
            <VMediaThumbnail v-if="coverThumb(entry)" :src="coverThumb(entry)" :model="Boolean(entry.preview?.is_model)" />
            <svg v-else class="icon" aria-hidden="true"><use href="#icon-video" /></svg>
          </div>
          <div class="review-list-main">
            <strong class="v-truncate">{{ entry.title }}</strong>
            <span class="review-list-sub">
              {{ entry.project_id ? (projectTitle(entry.project_id) || 'Unavailable project') : 'No project' }}
              · {{ entry.item_count || 0 }} {{ entry.item_count === 1 ? 'file' : 'files' }}
              · Round {{ entry.latest_round }}
            </span>
          </div>
          <span v-if="entry.open_note_count" class="v-status v-status-review">
            {{ entry.open_note_count }} open {{ entry.open_note_count === 1 ? 'note' : 'notes' }}
          </span>
          <time class="review-list-time" :datetime="isoTime(entry.updated_at)">
            {{ formatActivityRelativeTimestamp(entry.updated_at) }}
          </time>
          <div class="review-list-actions" @click.stop>
            <button type="button" class="v-btn v-btn-quiet v-btn-icon" aria-label="Copy private link" title="Copy link" @click="copyUrl(entry.url || `${originUrl}/reviews/${entry.id}`)">
              <svg class="icon" aria-hidden="true"><use href="#icon-copy" /></svg>
            </button>
          </div>
        </div>
      </div>

      <button v-if="nextOffset != null" type="button" class="v-btn v-btn-secondary review-more" :disabled="busy" @click="load(nextOffset)">
        Load more
      </button>
    </template>

    <!-- ═══ REVIEW DETAIL ══════════════════════════════════════════════════ -->
    <template v-else>
      <header class="v-page-header v-page-header-compact reviews-detail-header">
        <div class="reviews-heading">
          <RouterLink to="/reviews" class="review-breadcrumb">
            <svg class="icon" aria-hidden="true"><use href="#icon-back" /></svg>
            <span>Reviews</span>
          </RouterLink>

          <div v-if="renaming" class="review-rename-form">
            <input
              ref="renameInput"
              v-model.trim="renameDraft"
              type="text"
              maxlength="160"
              class="review-rename-input"
              aria-label="Review title"
              @keydown.enter.prevent="commitRename"
              @keydown.esc.prevent="renaming = false"
            >
            <button type="button" class="v-btn v-btn-primary v-btn-sm" :disabled="saving || !renameDraft" @click="commitRename">Save</button>
            <button type="button" class="v-btn v-btn-quiet v-btn-sm" @click="renaming = false">Cancel</button>
          </div>
          <h1 v-else class="v-page-title">{{ review?.title || 'Review' }}</h1>

          <p class="reviews-summary">
            <span class="reviews-summary__item">
              <svg class="icon" aria-hidden="true"><use href="#icon-lock" /></svg>
              Private
            </span>
            <template v-if="review">
              <span class="reviews-summary__divider" aria-hidden="true"></span>
              <span>{{ review.count }} {{ review.count === 1 ? 'file' : 'files' }}</span>
              <span class="reviews-summary__divider" aria-hidden="true"></span>
              <span>{{ round ? `Round ${round}` : `Round ${review.latest_round} (latest)` }}</span>
              <template v-if="detailOpenNotes">
                <span class="reviews-summary__divider" aria-hidden="true"></span>
                <span class="reviews-summary__accent">{{ detailOpenNotes }} open {{ detailOpenNotes === 1 ? 'note' : 'notes' }}</span>
              </template>
              <template v-if="review.updated_at">
                <span class="reviews-summary__divider" aria-hidden="true"></span>
                <time :datetime="isoTime(review.updated_at)">Updated {{ formatActivityRelativeTimestamp(review.updated_at) }}</time>
              </template>
            </template>
          </p>
        </div>

        <div v-if="review" class="v-page-actions reviews-toolbar">
          <button
            v-if="sequence.length"
            type="button"
            class="v-btn v-btn-primary"
            @click="open(sequence[0])"
          >
            <svg class="icon" aria-hidden="true"><use href="#icon-play" /></svg>
            <span>{{ sequence.length === 1 ? 'Open viewer' : 'Start review' }}</span>
          </button>

          <VMenu
            v-if="projects.length || review.project_id"
            :open="projectMenuOpen"
            align="end"
            teleport
            :min-width="220"
            @update:open="open => !open && (projectMenuOpen = false)"
          >
            <template #trigger="{ triggerProps }">
              <button
                type="button"
                class="v-btn v-btn-secondary reviews-filter-btn"
                :disabled="saving"
                v-bind="triggerProps"
                @click="projectMenuOpen = !projectMenuOpen"
              >
                <svg class="icon" aria-hidden="true"><use href="#icon-project" /></svg>
                <span class="v-truncate reviews-filter-label">
                  {{ review.project_id ? (projectTitle(review.project_id) || 'Unavailable project') : 'No project' }}
                </span>
                <svg class="icon" aria-hidden="true"><use href="#icon-chevron-down" /></svg>
              </button>
            </template>
            <div class="v-section-label v-dropdown-label">Associate with project</div>
            <button
              type="button"
              class="v-dropdown-item reviews-menu-option"
              role="menuitemradio"
              :aria-checked="!review.project_id"
              @click="associateProject(null)"
            >
              <span>No project</span>
              <svg v-if="!review.project_id" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
            </button>
            <div class="v-dropdown-divider"></div>
            <button
              v-for="p in projects"
              :key="p.id"
              type="button"
              class="v-dropdown-item reviews-menu-option"
              role="menuitemradio"
              :aria-checked="review.project_id === p.id"
              @click="associateProject(p.id)"
            >
              <span class="v-truncate">{{ p.title }}</span>
              <svg v-if="review.project_id === p.id" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
            </button>
          </VMenu>

          <div v-if="rows.length > 1" class="project-view-toggle" role="group" aria-label="Items layout">
            <button type="button" title="Grid view" aria-label="Grid view" :aria-pressed="viewMode === 'grid'" @click="setViewMode('grid')">
              <svg class="icon" aria-hidden="true"><use href="#icon-grid" /></svg>
            </button>
            <button type="button" title="List view" aria-label="List view" :aria-pressed="viewMode === 'list'" @click="setViewMode('list')">
              <svg class="icon" aria-hidden="true"><use href="#icon-list" /></svg>
            </button>
          </div>

          <VMenu
            :open="detailMenuOpen"
            align="end"
            teleport
            :min-width="200"
            @update:open="open => !open && (detailMenuOpen = false)"
          >
            <template #trigger="{ triggerProps }">
              <VOverflowButton v-bind="triggerProps" :active="detailMenuOpen" @click="detailMenuOpen = !detailMenuOpen" />
            </template>
            <button type="button" class="v-dropdown-item" @click="detailMenuOpen = false; copyLink()">
              <svg class="icon" aria-hidden="true"><use href="#icon-copy" /></svg>
              Copy private link
            </button>
            <button type="button" class="v-dropdown-item" @click="detailMenuOpen = false; beginRename()">
              <svg class="icon" aria-hidden="true"><use href="#icon-edit" /></svg>
              Rename review
            </button>
            <a
              v-if="rows.length && !hasOfflineItems"
              class="v-dropdown-item"
              :href="base + '/download' + (round ? '?round_number=' + round : '')"
              download
              @click="detailMenuOpen = false"
            >
              <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>
              Download all
            </a>
            <button type="button" class="v-dropdown-item" @click="detailMenuOpen = false; load()">
              <svg class="icon" aria-hidden="true"><use href="#icon-refresh" /></svg>
              Refresh availability
            </button>
            <div class="v-dropdown-divider"></div>
            <button type="button" class="v-dropdown-item" :disabled="saving" @click="detailMenuOpen = false; archive()">
              <svg class="icon" aria-hidden="true"><use href="#icon-folder" /></svg>
              {{ review.archived ? 'Restore review' : 'Archive review' }}
            </button>
          </VMenu>
        </div>
      </header>

      <!-- Round Strip -->
      <div v-if="review && review.latest_round > 1" class="reviews-round-bar">
        <div v-if="review.latest_round <= 6" class="reviews-round-pills" role="tablist" aria-label="Review rounds">
          <button
            type="button"
            class="reviews-round-pill"
            :class="{ 'is-active': !round }"
            :aria-selected="!round"
            @click="chooseRound('')"
          >
            All latest
          </button>
          <button
            v-for="r in roundOptions"
            :key="r.round_number"
            type="button"
            class="reviews-round-pill"
            :class="{ 'is-active': round === String(r.round_number) }"
            :aria-selected="round === String(r.round_number)"
            @click="chooseRound(String(r.round_number))"
          >
            <span>Round {{ r.round_number }}</span>
            <small v-if="r.count">{{ r.count }}</small>
          </button>
        </div>
        <VMenu
          v-else
          :open="roundMenuOpen"
          align="start"
          teleport
          :min-width="200"
          @update:open="open => !open && (roundMenuOpen = false)"
        >
          <template #trigger="{ triggerProps }">
            <button type="button" class="v-btn v-btn-secondary v-btn-sm" v-bind="triggerProps" @click="roundMenuOpen = !roundMenuOpen">
              <span>{{ round ? `Round ${round}` : 'All latest' }}</span>
              <svg class="icon" aria-hidden="true"><use href="#icon-chevron-down" /></svg>
            </button>
          </template>
          <button type="button" class="v-dropdown-item reviews-menu-option" @click="roundMenuOpen = false; chooseRound('')">
            <span>All latest</span>
            <svg v-if="!round" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
          </button>
          <div class="v-dropdown-divider"></div>
          <button
            v-for="r in roundOptions"
            :key="r.round_number"
            type="button"
            class="v-dropdown-item reviews-menu-option"
            @click="roundMenuOpen = false; chooseRound(String(r.round_number))"
          >
            <span>Round {{ r.round_number }} <small v-if="r.count">({{ r.count }})</small></span>
            <svg v-if="round === String(r.round_number)" class="icon" aria-hidden="true"><use href="#icon-check" /></svg>
          </button>
        </VMenu>
      </div>

      <!-- Offline Notice -->
      <div v-if="hasOfflineItems" class="reviews-offline-banner" role="status">
        <svg class="icon" aria-hidden="true"><use href="#icon-alert" /></svg>
        <div class="reviews-offline-banner__copy">
          <strong>{{ offlineCount }} {{ offlineCount === 1 ? 'file is' : 'files are' }} currently unavailable</strong>
          <span>The source file may have moved or its drive may be reconnecting. Past notes remain intact.</span>
        </div>
        <button type="button" class="v-btn v-btn-secondary v-btn-sm" :disabled="busy" @click="load()">
          <svg class="icon" aria-hidden="true"><use href="#icon-refresh" /></svg>
          Recheck
        </button>
      </div>

      <div v-if="error" class="v-empty-state" role="alert">
        <svg class="icon v-empty-state-icon"><use href="#icon-alert" /></svg>
        <p class="v-empty-state-title">Could not load review</p>
        <p class="v-empty-state-hint">{{ error }}</p>
        <button type="button" class="v-btn v-btn-secondary v-btn-sm" @click="load()">Retry</button>
      </div>

      <div v-else-if="busy && !rows.length" class="reviews-skeleton-grid" aria-label="Loading files">
        <div v-for="i in 3" :key="i" class="v-card reviews-skeleton-card">
          <div class="reviews-skeleton-thumb"></div>
          <div class="reviews-skeleton-body">
            <span class="reviews-skeleton-bar is-title"></span>
            <span class="reviews-skeleton-bar is-meta"></span>
          </div>
        </div>
      </div>

      <div v-else-if="!rows.length" class="v-empty-state" role="status">
        <svg class="icon v-empty-state-icon"><use href="#icon-file" /></svg>
        <p class="v-empty-state-title">No files in this selection</p>
      </div>

      <!-- Single-File Featured Hero (Fast Quick Review!) -->
      <div v-else-if="isSingleFeatured" class="review-hero-wrap">
        <article class="v-card review-hero-card">
          <button
            type="button"
            class="review-hero-media"
            :aria-label="'Open ' + rows[0].name + ' in viewer'"
            :disabled="!previewable(rows[0])"
            @click="open(rows[0])"
          >
            <VMediaThumbnail
              v-if="previewable(rows[0])"
              :src="thumbnail(rows[0])"
              :model="rows[0].is_model"
              class="review-hero-thumb"
            />
            <VFileTypeGlyph v-else :visual="fileTypeVisual(rows[0])" />
            <span v-if="previewable(rows[0])" class="review-play-overlay" aria-hidden="true">
              <svg class="icon"><use href="#icon-play" /></svg>
            </span>
            <span class="review-pill review-pill--bottom-left">
              V{{ rows[0].number }}
              <template v-if="rows[0].version_count > 1"> of {{ rows[0].version_count }}</template>
            </span>
            <span v-if="!rows[0].exists" class="review-pill review-pill--danger review-pill--top-right">Offline</span>
            <span v-else-if="rows[0].open_note_count" class="review-pill review-pill--accent review-pill--top-right">
              <svg class="icon" aria-hidden="true"><use href="#icon-comment" /></svg>
              {{ rows[0].open_note_count }} open
            </span>
          </button>

          <div class="review-hero-body">
            <div class="review-hero-meta">
              <h2>{{ rows[0].name }}</h2>
              <p class="reviews-summary">
                <span>Round {{ rows[0].round_number }}</span>
                <template v-if="rows[0].size">
                  <span class="reviews-summary__divider" aria-hidden="true"></span>
                  <span>{{ formatSizeBytes(rows[0].size) }}</span>
                </template>
                <template v-if="rows[0].extension">
                  <span class="reviews-summary__divider" aria-hidden="true"></span>
                  <span>{{ rows[0].extension.toUpperCase() }}</span>
                </template>
              </p>
              <p v-if="rows[0].path" class="review-hero-path v-truncate" :title="rows[0].path">{{ rows[0].path }}</p>
            </div>

            <div class="review-hero-actions">
              <button v-if="previewable(rows[0])" type="button" class="v-btn v-btn-primary" @click="open(rows[0])">
                <svg class="icon" aria-hidden="true"><use href="#icon-play" /></svg>
                Review in player
              </button>
              <button
                v-if="canQuickCompare(rows[0])"
                type="button"
                class="v-btn v-btn-secondary"
                @click="openCompare(rows[0])"
              >
                Compare V{{ Math.max(1, rows[0].number - 1) }} vs V{{ rows[0].number }}
              </button>
              <button
                v-if="rows[0].comment_count"
                type="button"
                class="v-btn v-btn-secondary"
                :aria-expanded="!!rows[0].notes"
                :disabled="rows[0].loadingNotes"
                @click="toggleNotes(rows[0])"
              >
                <svg class="icon" aria-hidden="true"><use href="#icon-comment" /></svg>
                {{ rows[0].notes ? 'Hide notes' : `${rows[0].comment_count} ${rows[0].comment_count === 1 ? 'note' : 'notes'}` }}
              </button>
              <a v-if="rows[0].exists" class="v-btn v-btn-secondary" :href="rows[0]._reviewBase + '/download'" download>
                <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>
                Download
              </a>
            </div>
          </div>

          <ol v-if="rows[0].notes" class="review-notes review-notes--hero">
            <li v-for="note in rows[0].notes" :key="note.id">
              <div class="review-note-head">
                <span class="review-note-tc">{{ formatDurationHMS(note.timestamp) }}</span>
                <span v-if="note.user_name" class="review-note-author">{{ note.user_name }}</span>
                <span v-if="note.resolved" class="v-status v-status-done">Resolved</span>
              </div>
              <p v-if="note.text">{{ note.text }}</p>
              <div class="review-note-links">
                <a v-if="note.annotation_url" :href="note.annotation_url" target="_blank" rel="noopener">View drawing</a>
                <template v-for="attachment in note.attachments_data" :key="attachment.id">
                  <p v-if="attachment.transcription" class="review-note-transcript">{{ attachment.transcription }}</p>
                  <a :href="rows[0]._reviewBase + '/notes/' + note.id + '/attachments/' + attachment.id" download>{{ attachment.name }}</a>
                </template>
              </div>
            </li>
          </ol>
        </article>
      </div>

      <!-- Multi-File Grid -->
      <div v-else-if="viewMode === 'grid'" class="file-grid reviews-item-grid">
        <article v-for="item in rows" :key="item.id" class="v-card v-card-interactive review-item-card" :class="{ 'is-offline': !item.exists }">
          <button
            type="button"
            class="review-item-trigger"
            :aria-label="'Review ' + item.name"
            :disabled="!previewable(item)"
            @click="open(item)"
          >
            <div class="review-poster">
              <VMediaThumbnail v-if="previewable(item)" :src="thumbnail(item)" :model="item.is_model" />
              <VFileTypeGlyph v-else :visual="fileTypeVisual(item)" />
              <span v-if="previewable(item)" class="review-play-overlay is-compact" aria-hidden="true">
                <svg class="icon"><use href="#icon-play" /></svg>
              </span>
              <span class="review-pill review-pill--bottom-left">
                V{{ item.number }}<template v-if="item.version_count > 1"> · {{ item.version_count }}v</template>
              </span>
              <span v-if="!item.exists" class="review-pill review-pill--danger review-pill--top-right">Offline</span>
              <span v-else-if="item.open_note_count" class="review-pill review-pill--accent review-pill--top-right">
                <svg class="icon" aria-hidden="true"><use href="#icon-comment" /></svg>
                {{ item.open_note_count }}
              </span>
            </div>
            <div class="review-item-info">
              <span class="review-item-title v-truncate" :title="item.name">{{ item.name }}</span>
              <span class="review-item-meta">
                <span>{{ !item.exists ? 'Unavailable' : !previewable(item) ? 'Download only' : `Round ${item.round_number}` }}</span>
                <template v-if="item.size"> · {{ formatSizeBytes(item.size) }}</template>
                <template v-if="item.extension"> · {{ item.extension.toUpperCase() }}</template>
              </span>
            </div>
          </button>

          <div class="review-item-foot">
            <button
              v-if="canQuickCompare(item)"
              type="button"
              class="v-btn v-btn-quiet v-btn-sm"
              @click="openCompare(item)"
            >
              Compare
            </button>
            <button
              v-if="item.comment_count"
              type="button"
              class="v-btn v-btn-quiet v-btn-sm"
              :aria-expanded="!!item.notes"
              :disabled="item.loadingNotes"
              @click="toggleNotes(item)"
            >
              <svg class="icon" aria-hidden="true"><use href="#icon-comment" /></svg>
              {{ item.comment_count }}
            </button>
            <a
              v-if="item.exists"
              class="v-btn v-btn-quiet v-btn-icon review-foot-end"
              :href="item._reviewBase + '/download'"
              :aria-label="'Download ' + item.name"
              title="Download"
              download
            >
              <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>
            </a>
          </div>

          <ol v-if="item.notes" class="review-notes">
            <li v-for="note in item.notes" :key="note.id">
              <div class="review-note-head">
                <span class="review-note-tc">{{ formatDurationHMS(note.timestamp) }}</span>
                <span v-if="note.resolved" class="v-status v-status-done">Resolved</span>
              </div>
              <p v-if="note.text">{{ note.text }}</p>
              <div class="review-note-links">
                <a v-if="note.annotation_url" :href="note.annotation_url" target="_blank" rel="noopener">View drawing</a>
                <template v-for="attachment in note.attachments_data" :key="attachment.id">
                  <p v-if="attachment.transcription" class="review-note-transcript">{{ attachment.transcription }}</p>
                  <a :href="item._reviewBase + '/notes/' + note.id + '/attachments/' + attachment.id" download>{{ attachment.name }}</a>
                </template>
              </div>
            </li>
          </ol>
        </article>
      </div>

      <!-- Multi-File List -->
      <div v-else class="v-surface-panel reviews-list-table">
        <div
          v-for="item in rows"
          :key="item.id"
          class="review-list-row"
          :class="{ 'is-disabled': !previewable(item) }"
          :role="previewable(item) ? 'button' : undefined"
          :tabindex="previewable(item) ? 0 : undefined"
          @click="previewable(item) && open(item)"
          @keydown.enter.self="previewable(item) && open(item)"
        >
          <div class="review-list-thumb">
            <VMediaThumbnail v-if="previewable(item)" :src="thumbnail(item)" :model="item.is_model" />
            <VFileTypeGlyph v-else :visual="fileTypeVisual(item)" compact />
          </div>
          <div class="review-list-main">
            <strong class="v-truncate">{{ item.name }}</strong>
            <span class="review-list-sub">
              V{{ item.number }}
              · Round {{ item.round_number }}
              <template v-if="item.size"> · {{ formatSizeBytes(item.size) }}</template>
              <template v-if="!item.exists"> · Offline</template>
            </span>
          </div>
          <span v-if="!item.exists" class="v-status v-status-hold">Offline</span>
          <span v-else-if="item.open_note_count" class="v-status v-status-review">
            {{ item.open_note_count }} open
          </span>
          <div class="review-list-actions" @click.stop>
            <button v-if="canQuickCompare(item)" type="button" class="v-btn v-btn-quiet v-btn-sm" @click="openCompare(item)">Compare</button>
            <a v-if="item.exists" class="v-btn v-btn-quiet v-btn-icon" :href="item._reviewBase + '/download'" :aria-label="'Download ' + item.name" download>
              <svg class="icon" aria-hidden="true"><use href="#icon-download" /></svg>
            </a>
          </div>
        </div>
      </div>

      <button v-if="nextOffset != null" type="button" class="v-btn v-btn-secondary review-more" :disabled="busy" @click="load(nextOffset)">
        Load more
      </button>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api, { getApiErrorMessage } from '../lib/api'
import { formatActivityRelativeTimestamp, formatDurationHMS, formatSizeBytes } from '../utils/formatters'
import { fileTypeVisual } from '../utils/fileBrowserItems'
import { identityColorStyle } from '../utils/semanticColors'
import { notify } from '../utils/toasts'
import VMediaThumbnail from '../components/media/VMediaThumbnail.vue'
import VFileTypeGlyph from '../components/files/VFileTypeGlyph.vue'
import { VMenu, VOverflowButton } from '../components/primitives'

const VIEW_MODE_KEY = 'vueio.reviews.viewMode'

const props = defineProps({
  projects: { type: Array, required: true },
  thumbnail: { type: Function, required: true },
  openVersion: { type: Function, required: true },
  compareVersion: { type: Function, default: null },
  viewerOpen: Boolean,
})

const route = useRoute()
const router = useRouter()
const archived = ref(false)
const projectFilter = ref('')
const searchQuery = ref('')
const viewMode = ref((() => {
  try { return globalThis.localStorage?.getItem(VIEW_MODE_KEY) === 'list' ? 'list' : 'grid' }
  catch { return 'grid' }
})())
const busy = ref(false)
const saving = ref(false)
const error = ref('')
const rows = ref([])
const review = ref(null)
const nextOffset = ref(null)
const projectFilterMenuOpen = ref(false)
const projectMenuOpen = ref(false)
const detailMenuOpen = ref(false)
const roundMenuOpen = ref(false)
const indexMenuOpen = ref('')
const renaming = ref(false)
const renameDraft = ref('')
const renameInput = ref(null)

const reviewId = computed(() => route.params.reviewId || '')
const round = computed(() => route.params.round || '')
const base = computed(() => '/api/reviews' + (reviewId.value ? '/' + reviewId.value : ''))
const originUrl = computed(() => (typeof location !== 'undefined' ? location.origin : ''))
const projectTitle = id => props.projects.find(p => p.id === id)?.title
const previewable = item => item.exists && (item.is_video || item.is_image || item.is_pdf || item.is_model)
const canQuickCompare = item => Boolean(
  props.compareVersion && item?.exists && (item.version_count || item.number) >= 2 && (item.is_video || item.is_image),
)
const sequence = computed(() => rows.value.filter(previewable))
const hasOfflineItems = computed(() => rows.value.some(item => !item.exists))
const offlineCount = computed(() => rows.value.filter(item => !item.exists).length)
const isSingleFeatured = computed(() => Boolean(reviewId.value && rows.value.length === 1 && nextOffset.value == null))
const totalOpenNotes = computed(() => filteredRows.value.reduce((sum, entry) => sum + Number(entry.open_note_count || 0), 0))
const detailOpenNotes = computed(() => rows.value.reduce((sum, item) => sum + Number(item.open_note_count || 0), 0))

const roundOptions = computed(() => {
  if (Array.isArray(review.value?.rounds) && review.value.rounds.length) return review.value.rounds
  const max = Number(review.value?.latest_round || 0)
  return Array.from({ length: max }, (_, idx) => ({ round_number: max - idx, count: 0 }))
})

const filteredRows = computed(() => {
  if (reviewId.value) return rows.value
  const needle = searchQuery.value.toLowerCase()
  return rows.value.filter((entry) => {
    if (projectFilter.value && entry.project_id !== projectFilter.value) return false
    if (!needle) return true
    const title = String(entry.title || '').toLowerCase()
    const proj = String(projectTitle(entry.project_id) || '').toLowerCase()
    return title.includes(needle) || proj.includes(needle)
  })
})

let request, opening

function setViewMode(mode) {
  viewMode.value = mode
  try { globalThis.localStorage?.setItem(VIEW_MODE_KEY, mode) } catch { /* best effort */ }
}

function selectProjectFilter(id) {
  projectFilter.value = id
  projectFilterMenuOpen.value = false
}

function clearFilters() {
  searchQuery.value = ''
  projectFilter.value = ''
}

function isoTime(ts) {
  const numeric = Number(ts)
  return Number.isFinite(numeric) ? new Date(numeric * 1000).toISOString() : ''
}

function reviewInitials(title) {
  const words = String(title || 'R').trim().split(/\s+/).filter(Boolean)
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase()
  return String(words[0] || 'R').slice(0, 2).toUpperCase()
}

function coverThumb(entry) {
  const p = entry?.preview
  if (!p?.path || (!p.is_video && !p.is_image && !p.is_model)) return ''
  return props.thumbnail({
    ...p,
    _reviewBase: `/api/reviews/${entry.id}/versions/${p.version_id}`,
    _projectId: p.source_project_id || null,
  })
}

function version(item) {
  return {
    ...item,
    label: String(item.number),
    shot_id: item.item_id,
    _reviewBase: base.value + '/versions/' + item.id,
    _projectId: item.source_project_id,
    _projectFile: !!item.source_project_id,
    _commentProjectId: null,
  }
}

function emitReviewsChanged() {
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('vueio:reviews-changed'))
}

async function load(offset = 0) {
  request?.abort()
  const { signal } = request = new AbortController()
  error.value = ''
  busy.value = true
  try {
    const params = reviewId.value
      ? { round_number: round.value || undefined, offset }
      : { archived: archived.value, project_id: projectFilter.value || undefined, offset }
    const { data } = await api.get(base.value, { params, signal })
    if (signal.aborted) return
    if (reviewId.value) review.value = data
    const page = reviewId.value ? data.items.map(version) : data.reviews
    rows.value = offset ? rows.value.slice(0, offset).concat(page) : page
    nextOffset.value = data.next_offset
  } catch (e) {
    if (!signal.aborted) error.value = getApiErrorMessage(e)
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function reset() {
  opening?.abort()
  renaming.value = false
  projectMenuOpen.value = false
  detailMenuOpen.value = false
  roundMenuOpen.value = false
  indexMenuOpen.value = ''
  review.value = null
  rows.value = []
  nextOffset.value = null
  if (route.name === 'reviews') void load()
}

watch([reviewId, round, archived], reset, { immediate: true })
watch(projectFilter, () => {
  if (!reviewId.value && route.name === 'reviews') void load(0)
})
onBeforeUnmount(() => { request?.abort(); opening?.abort() })
watch(() => props.viewerOpen, visible => {
  if (!visible) opening?.abort()
})

function openReview(id) {
  router.push('/reviews/' + id)
}

async function toggleNotes(item) {
  if (item.notes) {
    item.notes = null
    return
  }
  item.loadingNotes = true
  try {
    const { data } = await api.get(item._reviewBase + '/notes')
    item.notes = data
    item.comment_count = data.length
    item.open_note_count = data.filter(n => !n.resolved).length
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { item.loadingNotes = false }
}

async function fetchItemContext(item, signal) {
  const versions = []
  let offset = 0
  do {
    const { data } = await api.get(base.value, { params: { item_id: item.item_id, limit: 100, offset }, signal })
    if (signal.aborted) return null
    versions.push(...data.items.map(version))
    offset = data.next_offset
  } while (offset != null)
  const selected = versions.find(v => v.id === item.id)
  if (!selected?.exists) {
    item.exists = false
    notify('This version is currently offline.')
    return null
  }
  if (nextOffset.value != null && !busy.value && sequence.value.slice(-2).includes(item)) {
    void load(nextOffset.value)
  }
  const shot = {
    _review: true,
    shot_id: item.item_id,
    versions: versions.reverse(),
    get sequence() { return sequence.value },
    get hasMore() { return nextOffset.value != null },
    open,
    onActivity() { if (review.value) review.value.archived = false },
    updateNotes(id, notes) {
      if (item.id !== id) return
      item.comment_count = notes.length
      item.open_note_count = notes.filter(n => !n.resolved).length
      if (item.notes) item.notes = notes
    },
  }
  return { shot, selected }
}

async function open(item) {
  opening?.abort()
  const { signal } = opening = new AbortController()
  try {
    const ctx = await fetchItemContext(item, signal)
    if (!ctx || signal.aborted) return
    props.openVersion(ctx.shot, ctx.selected)
  } catch (e) {
    if (!signal.aborted) notify(getApiErrorMessage(e))
  }
}

async function openCompare(item) {
  if (!props.compareVersion) return open(item)
  opening?.abort()
  const { signal } = opening = new AbortController()
  try {
    const ctx = await fetchItemContext(item, signal)
    if (!ctx || signal.aborted) return
    props.openVersion(ctx.shot, ctx.selected)
    await nextTick()
    await props.compareVersion(ctx.shot)
  } catch (e) {
    if (!signal.aborted) notify(getApiErrorMessage(e))
  }
}

function chooseRound(number) {
  router.push('/reviews/' + reviewId.value + (number ? '/' + number : ''))
}

async function beginRename() {
  if (!review.value) return
  renameDraft.value = review.value.title || ''
  renaming.value = true
  await nextTick()
  renameInput.value?.focus()
  renameInput.value?.select()
}

async function commitRename() {
  const current = review.value
  const nextTitle = renameDraft.value.trim()
  if (!current || !nextTitle || nextTitle === current.title) {
    renaming.value = false
    return
  }
  saving.value = true
  try {
    const { data } = await api.put(base.value, { title: nextTitle })
    current.title = data.title
    renaming.value = false
    emitReviewsChanged()
    notify('Review renamed.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function associateProject(projectId) {
  projectMenuOpen.value = false
  const current = review.value
  if (!current || current.project_id === projectId) return
  saving.value = true
  try {
    const { data } = await api.put(base.value + '/project', { project_id: projectId })
    current.project_id = data.project_id
    emitReviewsChanged()
    notify(projectId ? 'Project associated.' : 'Project removed.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function archive() {
  const current = review.value
  saving.value = true
  try {
    const { data } = await api.post(base.value + '/archive', null, { params: { archived: !current.archived } })
    current.archived = data.archived
    emitReviewsChanged()
    notify(current.archived ? 'Review archived.' : 'Review restored.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function toggleArchiveEntry(entry) {
  saving.value = true
  try {
    const { data } = await api.post(`/api/reviews/${entry.id}/archive`, null, { params: { archived: !entry.archived } })
    rows.value = rows.value.filter(r => r.id !== entry.id)
    emitReviewsChanged()
    notify(data.archived ? 'Review archived.' : 'Review restored.')
  } catch (e) { notify(getApiErrorMessage(e)) }
  finally { saving.value = false }
}

async function copyUrl(url) {
  try {
    await navigator.clipboard.writeText(url)
    notify('Private link copied.')
  } catch { notify('Copy the address from your browser.') }
}

function copyLink() {
  return copyUrl(location.href)
}
</script>

<style scoped>
.reviews-view {
  padding-bottom: 56px;
}

.reviews-heading {
  min-width: 0;
}

.reviews-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 6px 0 0;
  color: var(--v-text-muted, var(--v-text-dim));
  font-size: 13px;
}

.reviews-summary__item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.reviews-summary__item .icon {
  width: 13px;
  height: 13px;
}

.reviews-summary__divider {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--v-text-dim);
  opacity: 0.6;
}

.reviews-summary__accent {
  color: var(--v-accent);
  font-weight: 500;
}

.reviews-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.reviews-search {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--v-surface-panel);
  border: 1px solid var(--v-divider);
  border-radius: var(--v-radius-md);
  padding: 0 10px;
  height: 34px;
  min-width: 170px;
  max-width: 240px;
  color: var(--v-text-dim);
}

.reviews-search:focus-within {
  border-color: var(--v-accent);
}

.reviews-search .icon {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
}

.reviews-search input {
  background: transparent;
  border: none;
  outline: none;
  color: var(--v-text);
  font-size: 13px;
  width: 100%;
  min-width: 0;
}

.reviews-search__clear {
  border: none;
  background: transparent;
  color: var(--v-text-dim);
  padding: 2px;
  cursor: pointer;
  display: inline-flex;
}

.reviews-filter-btn {
  max-width: 210px;
}

.reviews-filter-btn.is-filtered {
  border-color: var(--v-accent);
}

.reviews-filter-label {
  max-width: 135px;
}

.reviews-menu-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.reviews-menu-option .icon {
  width: 14px;
  height: 14px;
  color: var(--v-accent);
  flex-shrink: 0;
}

.review-breadcrumb {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  text-decoration: none;
  color: var(--v-text-dim);
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 8px;
  transition: color 120ms ease;
}

.review-breadcrumb:hover {
  color: var(--v-accent);
}

.review-breadcrumb .icon {
  width: 14px;
  height: 14px;
}

.review-rename-form {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.review-rename-input {
  background: var(--v-surface-panel);
  color: var(--v-text);
  border: 1px solid var(--v-accent);
  border-radius: var(--v-radius-md);
  padding: 6px 10px;
  font-size: 18px;
  font-weight: 600;
  min-width: min(100%, 280px);
}

.reviews-round-bar {
  margin: 0 20px 16px;
}

.reviews-round-pills {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.reviews-round-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--v-divider);
  background: var(--v-surface-panel);
  color: var(--v-text-dim);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 120ms ease, color 120ms ease, background 120ms ease;
}

.reviews-round-pill:hover {
  color: var(--v-text);
  border-color: var(--v-text-dim);
}

.reviews-round-pill.is-active {
  background: var(--v-accent);
  border-color: var(--v-accent);
  color: #fff;
}

.reviews-round-pill small {
  opacity: 0.8;
  font-size: 11px;
}

.reviews-offline-banner {
  margin: 0 20px 18px;
  padding: 12px 16px;
  border-radius: var(--v-radius-md);
  border: 1px solid color-mix(in srgb, var(--v-warning, #e5a93b) 45%, var(--v-divider));
  background: color-mix(in srgb, var(--v-warning, #e5a93b) 10%, var(--v-surface-panel));
  display: flex;
  align-items: center;
  gap: 12px;
}

.reviews-offline-banner > .icon {
  width: 18px;
  height: 18px;
  color: var(--v-warning, #e5a93b);
  flex-shrink: 0;
}

.reviews-offline-banner__copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 13px;
}

.reviews-offline-banner__copy span {
  color: var(--v-text-dim);
}

/* Cards & pills */
.reviews-index-grid,
.reviews-item-grid,
.reviews-list-table,
.reviews-skeleton-grid {
  margin-inline: 20px;
}

.review-pill {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
  background: color-mix(in srgb, var(--v-bg-base) 86%, transparent);
  color: var(--v-text);
  backdrop-filter: blur(8px);
  pointer-events: none;
}

.review-pill .icon {
  width: 11px;
  height: 11px;
}

.review-pill--bottom-left {
  bottom: 10px;
  left: 10px;
}

.review-pill--top-right {
  top: 10px;
  right: 10px;
}

.review-pill--accent {
  background: var(--v-accent);
  color: #fff;
}

.review-pill--danger {
  background: var(--v-danger, #d9534f);
  color: #fff;
}

.review-meta-time {
  margin-left: auto;
}

/* Single-file featured hero */
.review-hero-wrap {
  margin: 4px 20px 0;
  max-width: 880px;
}

.review-hero-card {
  overflow: hidden;
  border: 1px solid var(--v-divider);
  background: var(--v-surface-panel);
}

.review-hero-media {
  position: relative;
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 16 / 9;
  border: none;
  padding: 0;
  background: var(--v-bg-base);
  overflow: hidden;
}

.review-hero-media:enabled {
  cursor: pointer;
}

.review-hero-thumb {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.review-play-overlay {
  position: absolute;
  width: 60px;
  height: 60px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--v-bg-base) 76%, transparent);
  color: #fff;
  backdrop-filter: blur(8px);
  transition: transform 140ms ease, background 140ms ease;
}

.review-play-overlay .icon {
  width: 24px;
  height: 24px;
  margin-left: 3px;
}

.review-play-overlay.is-compact {
  width: 44px;
  height: 44px;
  opacity: 0;
}

.review-play-overlay.is-compact .icon {
  width: 18px;
  height: 18px;
}

.review-hero-media:enabled:hover .review-play-overlay {
  transform: scale(1.06);
  background: var(--v-accent);
}

.review-item-trigger:enabled:hover .review-play-overlay.is-compact {
  opacity: 1;
}

.review-hero-body {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  padding: 18px 20px;
}

.review-hero-meta {
  min-width: 0;
  flex: 1;
}

.review-hero-meta h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: var(--v-text);
  overflow-wrap: anywhere;
}

.review-hero-path {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--v-text-dim);
  font-family: var(--v-font-mono, monospace);
}

.review-hero-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

/* Multi-file cards */
.review-item-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.review-item-card.is-offline {
  opacity: 0.82;
}

.review-item-trigger {
  display: flex;
  flex-direction: column;
  width: 100%;
  padding: 0;
  border: none;
  background: transparent;
  text-align: left;
}

.review-item-trigger:enabled {
  cursor: pointer;
}

.review-poster {
  aspect-ratio: 16 / 9;
  position: relative;
  background: var(--v-bg-base);
  display: grid;
  place-items: center;
  overflow: hidden;
}

.review-item-info {
  padding: 12px 14px 4px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.review-item-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--v-text);
}

.review-item-trigger:enabled:hover .review-item-title {
  color: var(--v-accent);
}

.review-item-meta {
  font-size: 12px;
  color: var(--v-text-dim);
}

.review-item-foot {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px 10px 10px;
  margin-top: auto;
}

.review-foot-end {
  margin-left: auto;
}

/* List view */
.reviews-list-table {
  border-radius: var(--v-radius-md);
  overflow: hidden;
}

.review-list-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--v-divider);
  cursor: pointer;
  transition: background 120ms ease;
}

.review-list-row:last-child {
  border-bottom: none;
}

.review-list-row:hover {
  background: color-mix(in srgb, var(--v-text) 4%, transparent);
}

.review-list-row.is-disabled {
  cursor: default;
}

.review-list-thumb {
  width: 68px;
  height: 38px;
  border-radius: var(--v-radius-sm, 6px);
  overflow: hidden;
  flex-shrink: 0;
  background: var(--v-bg-base);
  display: grid;
  place-items: center;
  color: var(--v-text-dim);
}

.review-list-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.review-list-main strong {
  font-size: 14px;
  color: var(--v-text);
}

.review-list-sub,
.review-list-time {
  font-size: 12px;
  color: var(--v-text-dim);
}

.review-list-time {
  white-space: nowrap;
}

.review-list-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

/* Expandable notes */
.review-notes {
  padding: 0 14px 12px;
  list-style: none;
  margin: 0;
  overflow-wrap: anywhere;
}

.review-notes--hero {
  padding: 0 20px 16px;
}

.review-notes li {
  border-top: 1px solid var(--v-divider);
  padding: 10px 0;
}

.review-note-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--v-text-dim);
}

.review-note-tc {
  font-family: var(--v-font-mono, monospace);
  color: var(--v-accent);
  font-weight: 600;
}

.review-notes p {
  margin: 5px 0 0;
  font-size: 13px;
  white-space: pre-wrap;
  color: var(--v-text);
}

.review-note-transcript {
  color: var(--v-text-dim);
  font-style: italic;
}

.review-note-links {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 6px;
  font-size: 12px;
}

.review-note-links a {
  color: var(--v-accent);
}

.review-more {
  display: flex;
  margin: 22px auto 0;
}

/* Skeletons */
.reviews-skeleton-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr));
  gap: 18px;
}

.reviews-skeleton-card {
  overflow: hidden;
}

.reviews-skeleton-thumb {
  aspect-ratio: 16 / 9;
  background: color-mix(in srgb, var(--v-text) 7%, transparent);
}

.reviews-skeleton-body {
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reviews-skeleton-bar {
  display: block;
  height: 12px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--v-text) 8%, transparent);
}

.reviews-skeleton-bar.is-title {
  width: 72%;
}

.reviews-skeleton-bar.is-meta {
  width: 44%;
}

@media (max-width: 767px) {
  .reviews-view .v-page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: 12px;
  }

  .reviews-index-grid,
  .reviews-item-grid,
  .reviews-list-table,
  .reviews-skeleton-grid,
  .reviews-round-bar,
  .reviews-offline-banner,
  .review-hero-wrap {
    margin-inline: 12px;
  }

  .review-list-time {
    display: none;
  }
}
</style>
