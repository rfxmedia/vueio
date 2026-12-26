export function fileCount(count) {
  return count + (count === 1 ? ' file' : ' files')
}

export function reviewCover(entry, getThumbnailUrl) {
  const preview = entry.preview
  if (!preview?.path || !(preview.is_video || preview.is_image || preview.is_model)) return ''
  return getThumbnailUrl({
    ...preview,
    _reviewBase: `/api/reviews/${entry.id}/versions/${preview.version_id}`,
    _projectId: preview.source_project_id || null,
  })
}

export function reviewVersion(reviewId, item) {
  return {
    ...item,
    label: String(item.number),
    shot_id: item.item_id,
    _reviewBase: `/api/reviews/${reviewId}/versions/${item.id}`,
    _projectId: item.source_project_id,
    _projectFile: !!item.source_project_id,
    _commentProjectId: null,
  }
}

export function previewable(item) {
  return item.exists && (item.is_video || item.is_image || item.is_pdf || item.is_model)
}
