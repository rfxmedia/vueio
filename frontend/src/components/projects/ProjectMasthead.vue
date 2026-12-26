<template>
  <div class="project-header-bar">
    <div
      v-if="thumbnail"
      class="project-header-art"
      aria-hidden="true"
    >
      <VMediaThumbnail :src="thumbnail" :model="model" class="project-header-thumbnail" />
    </div>

    <div class="project-header-info">
      <div class="project-title-row">
        <h2 class="project-title-readonly" :title="title">{{ title }}</h2>
        <slot name="badge" />
      </div>
      <slot />
    </div>
    <div class="project-header-actions">
      <div class="project-header-action-row">
        <slot name="actions" />
      </div>
    </div>
    <slot name="notices" />
  </div>
</template>

<script setup>
import VMediaThumbnail from '../media/VMediaThumbnail.vue'

defineProps({
  title: { type: String, required: true },
  thumbnail: String,
  model: Boolean,
})
</script>

<style>
/* ── Project Header Bar ───────────────────────────────────────────── */
.project-header-bar {
  --project-header-surface: var(--v-bg-base);
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0 18px;
  align-items: center;
  padding: 14px 18px;
  border-bottom: 1px solid color-mix(in srgb, var(--v-surface-panel) 91%, white);
  background: var(--project-header-surface);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.025);
  min-height: 78px;
}

.project-header-bar.is-tracker {
  --project-header-surface: var(
    --v-tracker-masthead-bg,
    color-mix(in srgb, var(--v-surface-panel) 36%, var(--v-shell-topbar-bg))
  );
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0 16px;
  min-height: 72px;
  padding: 10px var(--tracker-page-gutter, 18px);
  border-bottom-color: var(--v-tracker-masthead-divider, var(--v-divider));
  background: var(--project-header-surface);
  box-shadow: none;
}

/* Project artwork lives behind the masthead content. The right-side wash keeps
   titles and controls legible while letting the image read at full banner scale. */
.project-header-art {
  position: absolute;
  inset: 0 auto 0 0;
  z-index: 0;
  width: 72%;
  pointer-events: none;
}

.project-header-thumbnail {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: saturate(0.84) contrast(1.06);
}

.project-header-thumbnail .v-media-thumb-status { display: none; }

.project-header-art::after {
  content: '';
  position: absolute;
  inset: 0;
  background:
    linear-gradient(
      90deg,
      color-mix(in srgb, var(--project-header-surface) 74%, transparent) 0%,
      color-mix(in srgb, var(--project-header-surface) 52%, transparent) 42%,
      color-mix(in srgb, var(--project-header-surface) 36%, transparent) 68%,
      var(--project-header-surface) 100%
    ),
    linear-gradient(
      180deg,
      color-mix(in srgb, var(--project-header-surface) 16%, transparent) 0%,
      color-mix(in srgb, var(--project-header-surface) 54%, transparent) 100%
    );
}

.project-header-info,
.project-header-actions,
.project-header-notices {
  position: relative;
  z-index: 1;
}

/* Keeps copy readable on any artwork without a heavier wash. */
.project-header-art ~ .project-header-info,
.project-header-art ~ .project-header-notices .project-header-notice__copy {
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.45);
}

.project-header-bar.is-tracker .project-header-info {
  gap: 6px;
}

.project-header-bar.is-tracker .project-title-readonly {
  font-size: var(--v-text-2xl);
  letter-spacing: -0.015em;
}

/* ── Info block ───────────────────────────────────────────────────── */
.project-header-info {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.project-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.project-title-readonly {
  margin: 0;
  font-size: var(--v-text-2xl);
  font-weight: 720;
  line-height: 1.2;
  letter-spacing: 0;
  color: var(--v-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.project-storage-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  flex: 0 0 auto;
  border: 1px solid color-mix(in srgb, var(--v-accent) 24%, var(--v-control-border));
  border-radius: var(--v-radius-full);
  color: var(--v-accent);
  background: color-mix(in srgb, var(--v-accent) 7%, var(--v-surface-inline));
  font-size: var(--v-text-2xs);
  font-weight: 700;
}

.project-storage-badge .icon { width: 11px; height: 11px; }
.project-storage-badge__info { opacity: 0.72; }

.project-header-notices {
  grid-column: 1 / -1;
  grid-row: 2;
  display: flex;
  gap: var(--v-space-3);
  flex-wrap: wrap;
  align-items: flex-start;
  min-width: 0;
  margin-top: var(--v-space-2);
}

.project-header-notice {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1 1 320px;
  padding: 0;
  border: none;
  border-radius: 0;
  background: transparent;
}

.project-header-notice__icon {
  display: grid;
  place-items: center;
  color: var(--v-warning);
  opacity: 0.9;
}
.project-header-notice__icon .icon { width: 13px; height: 13px; }
.project-header-notice__copy {
  min-width: 0;
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
}
.project-header-notice__copy strong {
  flex: 0 0 auto;
  color: var(--v-text-secondary);
  font-size: var(--v-text-xs);
  font-weight: 600;
}
.project-header-notice__copy span {
  min-width: 0;
  overflow: hidden;
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  text-overflow: ellipsis;
}
.project-header-notice.is-offline .project-header-notice__copy {
  flex-wrap: wrap;
  gap: 0 8px;
  white-space: normal;
}
.project-header-notice.is-offline .project-header-notice__copy span { overflow: visible; }
.project-header-notice .v-btn {
  min-height: 28px;
  height: 28px;
  padding: 0 8px;
  font-size: var(--v-text-xs);
  font-weight: 600;
}
.project-header-notice.is-expanded { flex-basis: 100%; }
.project-header-notice__actions { display: flex; align-items: center; gap: 2px; }
.project-header-notice__actions .icon { width: 11px; height: 11px; }
.project-header-notice__dismiss { color: var(--v-text-muted); }
.project-header-notice__dismiss:hover { color: var(--v-text); }
.project-header-notice__chevron { transition: transform var(--v-transition-fast); }
.project-header-notice__chevron.is-open { transform: rotate(180deg); }

.project-offline-details {
  grid-column: 1 / -1;
  min-width: 0;
  margin-top: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--v-divider-subtle);
}
.project-offline-details__list { display: grid; gap: 2px; max-height: 230px; overflow-y: auto; }
.project-offline-item {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr);
  align-items: start;
  gap: 8px;
  padding: 6px 2px;
  border: none;
  border-radius: 0;
  background: transparent;
}
.project-offline-item + .project-offline-item {
  border-top: 1px solid var(--v-divider-subtle);
}
.project-offline-item__icon {
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  color: var(--v-text-muted);
  background: transparent;
}
.project-offline-item__icon .icon { width: 12px; height: 12px; }
.project-offline-item__copy {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: baseline;
  gap: 1px 8px;
}
.project-offline-item__copy strong {
  overflow: hidden;
  color: var(--v-text-secondary);
  font-size: var(--v-text-xs);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.project-offline-item__copy span {
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
}
.project-offline-item__references { color: var(--v-text-secondary); font-size: var(--v-text-sm); }
.project-offline-item__references summary { width: fit-content; min-height: 24px; padding: var(--v-space-1) 0; cursor: pointer; }
.project-offline-item__references summary:focus-visible { outline: 2px solid var(--v-border-focus); outline-offset: 2px; }
.project-offline-item__references ul { margin: var(--v-space-1) 0; padding-left: var(--v-space-4); overflow-wrap: anywhere; }
.project-offline-item__copy small {
  grid-column: 1 / -1;
  overflow: hidden;
  color: var(--v-text-dim);
  font-size: var(--v-text-2xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.project-offline-details__state {
  min-height: 32px;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: var(--v-space-2);
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
}
.project-offline-details__state.is-error { color: var(--v-danger); }
.project-offline-details__more {
  margin: 6px 0 0;
  color: var(--v-text-muted);
  font-size: var(--v-text-2xs);
}

.project-header-notice.is-storage-hint .project-header-notice__icon {
  color: var(--v-accent);
}

.project-meta-row {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: var(--v-space-2);
  min-width: 0;
  overflow: hidden;
}

/* ── Tracker stats (in-tracker mode only) ─────────────────────────── */
.tracker-header-context {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.tracker-stats-tag {
  display: flex;
  align-items: center;
  flex: 0 0 auto;
  min-width: 0;
  margin: 0;
  font-size: var(--v-text-sm);
  color: var(--v-text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.tracker-header-stat {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.tracker-header-stat + .tracker-header-stat {
  margin-left: 12px;
  padding-left: 12px;
  border-left: 1px solid var(--v-divider-subtle);
}

.tracker-header-stat dt,
.tracker-header-stat dd {
  margin: 0;
}

.tracker-header-stat dt {
  color: var(--v-text-muted);
  font-size: var(--v-text-xs);
  font-weight: 550;
  text-transform: lowercase;
}

.tracker-header-stat dd {
  color: var(--v-text);
  font-size: var(--v-text-base);
  font-weight: 720;
  letter-spacing: -0.01em;
}

/* ── Description ─────────────────────────────────────────────────── */
.project-desc-text {
  min-width: 0;
  margin: 0;
  color: var(--v-text-muted);
  font-size: var(--v-text-sm);
  font-weight: 500;
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tracker-header-context .project-desc-text {
  padding-left: 16px;
  border-left: 1px solid var(--v-divider-subtle);
}

.project-desc-text.is-standalone {
  flex: 1;
}

/* ── Actions (shared shell) ──────────────────────────────────────── */
.project-header-actions {
  grid-column: 2;
  grid-row: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.project-header-action-row {
  display: flex;
  align-items: center;
  gap: var(--v-space-2);
}

.project-header-action-slot {
  flex-shrink: 0;
}

/* Unify primary + settings buttons so they share the same compact shape */
.project-header-action-row .v-btn {
  min-height: 32px;
  height: 32px;
  gap: 6px;
  font-size: var(--v-text-sm);
  font-weight: 650;
  letter-spacing: 0;
  background: color-mix(in srgb, var(--v-surface-inset) 86%, var(--v-surface-panel));
  border: 1px solid var(--v-control-border);
  color: var(--v-text-secondary);
  box-shadow: var(--v-surface-shadow-inset);
  transition:
    background var(--v-transition-fast),
    border-color var(--v-transition-fast),
    color var(--v-transition-fast),
    transform var(--v-transition-fast);
}

.project-header-action-row .v-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  background: var(--v-control-bg-hover);
  border-color: var(--v-control-border-hover);
  color: var(--v-text);
}

.project-header-action-row .v-btn .icon {
  width: 14px;
  height: 14px;
  opacity: 0.9;
}

.project-header-action-row .v-btn-primary {
  padding: 0 14px 0 12px;
  background: color-mix(in srgb, var(--v-accent) 72%, var(--v-surface-panel));
  border-color: color-mix(in srgb, var(--v-accent) 52%, white);
  color: var(--v-on-accent);
  box-shadow: none;
}

.project-header-action-row .v-btn-primary:hover:not(:disabled) {
  background: var(--v-accent-hover);
  color: var(--v-on-accent);
}

.project-header-bar.is-tracker .project-header-settings-btn {
  min-height: var(--v-btn-height);
  height: var(--v-btn-height);
  border-color: transparent;
  background: transparent;
  box-shadow: none;
}

/* ── Mobile ───────────────────────────────────────────────────────── */
@media (max-width: 768px) {
  .project-header-bar {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0 12px;
    padding: 10px 12px;
    min-height: 0;
  }

  .project-header-bar.is-tracker {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 0 12px;
    padding: 10px 12px;
    min-height: 0;
  }

  .project-header-bar.is-tracker .project-header-info {
    gap: 5px;
  }

  .project-header-bar.is-tracker .project-title-readonly {
    font-size: var(--v-text-md);
    letter-spacing: -0.01em;
  }

  .project-title-readonly {
    font-size: var(--v-text-md);
  }

  .project-meta-row {
    margin-top: 2px;
    gap: 6px;
  }

  .tracker-stats-tag {
    font-size: var(--v-text-xs);
  }

  .tracker-header-context {
    gap: 0;
  }

  .tracker-header-stat {
    gap: 3px;
  }

  .tracker-header-stat + .tracker-header-stat {
    margin-left: 7px;
    padding-left: 7px;
  }

  .tracker-header-stat dt,
  .tracker-header-stat dd {
    font-size: var(--v-text-2xs);
  }

  .project-desc-text {
    display: none;
  }

  /* Actions sit inline next to the title, compact and right-aligned */
  .project-header-actions {
    grid-column: 2;
    grid-row: 1;
    flex-direction: row;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
    margin-top: 0;
  }

  .project-header-action-row {
    gap: 6px;
  }

  .project-header-action-row .v-btn {
    min-height: 30px;
    height: 30px;
    padding: 0 10px;
  }

  /* Settings becomes icon-only on mobile to save horizontal room */
  .project-header-action-row .project-header-settings-btn,
  .project-header-bar.is-tracker .project-header-settings-btn {
    width: var(--v-btn-height-lg);
    min-width: var(--v-btn-height-lg);
    height: var(--v-btn-height-lg);
    min-height: var(--v-btn-height-lg);
    padding: 0;
    justify-content: center;
  }

  .project-header-action-row .project-header-settings-btn .project-header-btn-label {
    display: none;
  }

  .project-header-notices {
    grid-column: 1 / -1;
    flex-direction: column;
    gap: 6px;
    margin-top: var(--v-space-2);
  }

  .project-header-notice { width: 100%; flex-basis: auto; }
}

@media (max-width: 430px) {
  .project-header-notice__copy { display: grid; gap: 0; }
}
</style>
