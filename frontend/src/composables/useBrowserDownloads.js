import api, { buildShareCredentialQuery, getApiErrorDetail } from '../lib/api'
import { computed, ref } from 'vue'

import { isPathInsideRoot } from '../lib/browserContext'
import { buildBrowserDownloadUrl } from '../lib/browserDownloadUrls'
import { getBrowserResourceRefs } from '../lib/browserResourceRefs'
import { normalizeMediaEntity } from '../lib/mediaEntity'
import { zipNameFromPath } from '../utils/filenames'
import { notify } from '../utils/toasts'

function hasExtension(name) {
  return typeof name === 'string' && /\.[A-Za-z0-9]{2,8}$/.test(name.trim())
}

export function useBrowserDownloads({
  loading,
  filesError,
  projectContentsReady,
  shareMode,
  pendingShareId,
  shareAllowDownload,
  sharedItemType,
  shareRoot,
  currentPath,
  files,
  currentProject,
  projectPath,
  projectFolderItems,
  projectFileItems,
  isProjectScopedPath,
  getShareCredential,
}) {
  const downloadAllFilesBusy = ref(false)
  const downloadAllProjectFolderBusy = ref(false)

  async function getPackageErrorMessage(error) {
    const detail = getApiErrorDetail(error)
    if (detail) return typeof detail === 'string' ? detail : detail.message || 'Unknown error'
    const data = error?.response?.data
    if (typeof Blob !== 'undefined' && data instanceof Blob) {
      try {
        const text = await data.text()
        if (text) {
          try {
            const parsed = JSON.parse(text)
            return parsed?.detail || text
          } catch (_jsonError) {
            return text
          }
        }
      } catch (_blobError) {
        // Fall through to generic error handling.
      }
    }
    if (error?.response?.status === 413) {
      return 'This package is too large to build inline. Download files individually, request a smaller folder, or use background packaging when available.'
    }
    return error?.message || 'Unknown error'
  }
  function buildDownloadUrl(item, projectId = null) {
    if (item?._reviewBase) return item._reviewBase + '/download'
    const media = normalizeMediaEntity(item)
    const resolvedProjectId = projectId || media?._projectId || (isProjectScopedPath(media?.path || '') ? currentProject.value?.id : null)
    return buildBrowserDownloadUrl({
      item: media,
      projectId: resolvedProjectId,
      shareContext: shareMode.value && pendingShareId.value
        ? { shareId: pendingShareId.value, credential: getShareCredential() }
        : null,
    })
  }

  function triggerBrowserDownload(url, fileName) {
    const link = document.createElement('a')
    link.href = url
    // An empty name still downloads, and keeps the name the server sends.
    link.download = fileName || ''
    document.body.appendChild(link)
    link.click()
    link.remove()
  }

  function getDownloadFilename(item) {
    // The server names shot versions after the tracker, such as "glow shot_V8.mov".
    if (getBrowserResourceRefs(item).shotVersionId) return ''
    const filePath = item?.path || ''
    const pathBase = filePath.split('/').pop() || 'download'
    const name = (item?.name || '').toString().trim()
    return hasExtension(name) ? name : pathBase
  }

  function triggerBlobDownload(blob, fileName) {
    const url = window.URL.createObjectURL(blob)
    triggerBrowserDownload(url, fileName)
    setTimeout(() => window.URL.revokeObjectURL(url), 10_000)
  }

  async function postZip(url, selection, zipName) {
    // Packaging and transferring a folder can exceed the normal API timeout.
    const { data } = await api.post(url, { ...selection, filename: zipName }, { responseType: 'blob', timeout: 0 })
    triggerBlobDownload(data, zipName)
  }

  async function downloadZip(paths, zipName) {
    const url = (shareMode.value && pendingShareId.value)
      ? `/api/projects/shared/${pendingShareId.value}/download-zip${buildShareCredentialQuery({}, getShareCredential())}`
      : '/api/download-zip'
    await postZip(url, { paths }, zipName)
  }

  function downloadFile(item) {
    const projectId = item?._projectId || (item?._projectFile ? currentProject.value?.id : null)
    triggerBrowserDownload(buildDownloadUrl(item, projectId), getDownloadFilename(item))
  }

  function downloadProjectItem(item) {
    if (!item) return
    const downloadPath = item.is_linked && !shareMode.value
      ? (item.source_path || item.full_path || item.path)
      : item.path
    downloadFile({
      ...item,
      path: downloadPath,
      _projectId: currentProject.value?.id || null,
      _projectFile: !item.is_linked,
    })
  }

  function canDownloadFolder(path) {
    if (loading.value || !path?.trim()) return false
    if (!shareMode.value) return true
    if (!pendingShareId.value || !shareAllowDownload.value) return false
    return sharedItemType.value !== 'folder' || Boolean(shareRoot.value && isPathInsideRoot(path, shareRoot.value))
  }

  const canDownloadAllFiles = computed(() => (
    !filesError.value && files.value.length > 0 && canDownloadFolder(currentPath.value)
  ))

  async function downloadAllFilesInCurrentFolder() {
    if (!canDownloadAllFiles.value || downloadAllFilesBusy.value) return
    const targetPath = currentPath.value

    downloadAllFilesBusy.value = true
    try {
      await downloadZip([targetPath], zipNameFromPath(targetPath, 'files'))
    } catch (error) {
      console.error('Failed to download folder package')
      notify('Download All failed: ' + await getPackageErrorMessage(error))
    } finally {
      downloadAllFilesBusy.value = false
    }
  }

  const canDownloadAllProjectFolder = computed(() => (
    projectContentsReady.value && canDownloadFolder(projectPath.value)
    && (projectFolderItems.value.length > 0 || projectFileItems.value.length > 0)
  ))

  function canDownloadProjectFolderItem(item) {
    return item?.type === 'folder' && projectContentsReady.value && canDownloadFolder(item.path)
  }

  async function downloadProjectFolder(targetPath, fallbackName) {
    const projectId = currentProject.value?.id
    if (!projectId || downloadAllProjectFolderBusy.value || !projectContentsReady.value || !canDownloadFolder(targetPath)) return
    if (targetPath !== projectPath.value && !projectFolderItems.value.some(item => item.path === targetPath)) return

    const zipName = zipNameFromPath(targetPath, fallbackName || 'project')
    downloadAllProjectFolderBusy.value = true
    try {
      if (shareMode.value) {
        await downloadZip([targetPath], zipName)
        return
      }

      try {
        await postZip(`/api/horizons/projects/${projectId}/folder-zip`, { path: targetPath }, zipName)
      } catch (error) {
        if (![404, 409].includes(error?.response?.status)) throw error
        await postZip(`/api/projects/${projectId}/folder-zip`, { path: targetPath }, zipName)
      }
    } catch (error) {
      console.error('Failed to download project folder package')
      notify('Download All failed: ' + await getPackageErrorMessage(error))
    } finally {
      downloadAllProjectFolderBusy.value = false
    }
  }

  async function downloadCurrentProjectFolder() {
    if (!canDownloadAllProjectFolder.value) return
    await downloadProjectFolder(projectPath.value, currentProject.value?.title || 'project')
  }

  return {
    getPackageErrorMessage,
    buildDownloadUrl,
    triggerBrowserDownload,
    getDownloadFilename,
    triggerBlobDownload,
    downloadZip,
    downloadFile,
    downloadProjectItem,
    canDownloadAllFiles,
    downloadAllFilesBusy,
    downloadAllFilesInCurrentFolder,
    canDownloadAllProjectFolder,
    canDownloadProjectFolderItem,
    downloadAllProjectFolderBusy,
    downloadProjectFolder,
    downloadCurrentProjectFolder,
  }
}
