from __future__ import annotations

import hashlib
import shutil
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.config import get_settings
from app.models import HorizonShot, HorizonShotVersion, HorizonTracker, MediaAsset
from app.services.auth import require_admin, require_auth
from app.services.host_updates import host_request_json, require_host_admin, require_host_origin
from app.services.horizons.projects import get_horizon_project, serialize_horizon_project
from app.services.media_resolution import resolve_media_asset_path
from app.services.missing_media_relink import commit_missing_media_relink, plan_missing_media_relink
from app.services.network_paths import NETWORK_PATH_MAX_LENGTH, network_paths_by_root, set_network_path
from app.services.project_relocation import (
    commit_project_relocation,
    get_project_migration_job,
    get_project_storage_job,
    plan_internal_storage_migration,
    plan_project_relocation,
    run_project_migration,
    run_project_storage_job,
    start_project_migration,
    start_project_storage_job,
    summarize_relocation_result,
)
from app.services.projects import (
    configured_project_storage_catalog,
    configured_project_storage_roots,
    normalize_project_storage_path,
    resolve_storage_location,
    storage_location_is_read_only,
    storage_root_is_available,
)
from app.services.user_access import has_app_access

router = APIRouter(tags=['project-storage'])


def _require_project_creator(vueio_session: str | None) -> dict:
    user = require_auth(vueio_session)
    if not has_app_access(user, 'create_projects'):
        raise HTTPException(status_code=403, detail='Project creation access required')
    return user


class StorageFolderCreate(BaseModel):
    root: str = Field(description='A location id from list_storage_roots.')
    path: str = Field('', description='The parent folder, relative to the location. Empty for the top folder.')
    name: str


class StorageConnectRequest(BaseModel):
    action: Literal['add', 'reconnect']
    id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    label: str | None = Field(default=None, min_length=1, max_length=80, pattern=r'^[A-Za-z0-9][A-Za-z0-9 ._-]*$')
    mode: Literal['ro', 'rw'] | None = None


@router.get('/api/admin/storage/data')
def data_storage_location(response: Response, vueio_session: str = Cookie(None)):
    require_host_admin(vueio_session)
    response.headers['Cache-Control'] = 'no-store'
    settings = get_settings()
    # These are descriptive host paths, not a browser file-access capability.
    # Never infer a host location from a path inside a container.
    state = settings.VUEIO_HOST_STATE_PATH.rstrip('/')
    return {
        'folder': state or None,
        'database': f'{state}/postgres' if state else None,
        'database_volume': None if state else settings.VUEIO_HOST_POSTGRES_VOLUME or None,
        'app_files': settings.VUEIO_HOST_DATA_PATH or None,
        'configuration': settings.VUEIO_HOST_CONFIG_PATH or None,
        'backups': f'{state}/backups' if state else None,
    }


@router.get('/api/admin/storage/devices')
def list_storage_devices(response: Response, vueio_session: str = Cookie(None)):
    require_host_admin(vueio_session)
    response.headers['Cache-Control'] = 'no-store'
    try:
        return host_request_json('GET', '/storage', max_bytes=64 * 1024)
    except HTTPException as exc:
        return {'supported': False, 'drives': [], 'message': exc.detail, 'operation': {'state': 'idle'}}


@router.post('/api/admin/storage/devices', status_code=202)
def connect_storage_device(data: StorageConnectRequest, request: Request, vueio_session: str = Cookie(None)):
    require_host_admin(vueio_session)
    require_host_origin(request)
    if data.action == 'add' and (not data.id or not data.label or not data.mode):
        raise HTTPException(status_code=400, detail='Select a drive, a name and an access mode.')
    payload = data.model_dump(exclude_none=True) if data.action == 'add' else {'action': 'reconnect'}
    return host_request_json('POST', '/storage', payload)


class StorageNetworkPathUpdate(BaseModel):
    network_path: str = Field('', max_length=NETWORK_PATH_MAX_LENGTH, description='Such as \\\\nas\\Media or smb://nas/Media. Empty clears it.')


@router.put('/api/admin/storage/{root_id}/network-path')
def update_storage_network_path(root_id: str, data: StorageNetworkPathUpdate, vueio_session: str = Cookie(None), db: Session = Depends(get_db)):
    user = require_admin(vueio_session)
    root_id = root_id.strip().lower()
    if root_id not in configured_project_storage_catalog():
        raise HTTPException(status_code=404, detail='Storage location not found')
    try:
        network_path = set_network_path(db, root_id, data.network_path, user.get('username'))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {'id': root_id, 'network_path': network_path}


class ProjectRelocateRequest(BaseModel):
    root: str = Field(description='data or a location id from list_storage_roots.')
    path: str = Field(description='The project folder, relative to the storage location.')
    dry_run: bool = Field(True, description='True returns a plan and changes nothing.')
    revoke_shares: bool = Field(False, description='True turns off all share links of the project.')
    plan_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$', description='The plan_id from the dry run. If anything changed since then, nothing is applied.')
    summary_only: bool = Field(False, description='True omits the full matched list and returns counts, plan_id and any missing items.')
    async_job: bool = Field(False, description='True runs the check or commit in the background and returns a job_id to poll with project_storage_job_status.')


class ProjectMigrateStorageRequest(BaseModel):
    root: str = Field('projects', description='A location id from list_storage_roots.')
    path: str = Field(description='The new project folder, relative to the storage location.')
    dry_run: bool = Field(True, description='True returns a plan and changes nothing.')
    plan_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$', description='The plan_id from the dry run. If anything changed since then, nothing is applied.')


class MissingMediaRelinkRequest(BaseModel):
    root: str = Field(description="The project's current storage_root.")
    path: str = Field(description="The project's storage_path, or a subfolder of it.")
    dry_run: bool = Field(True, description='True returns a plan and changes nothing.')
    plan_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$', description='The plan_id from the dry run. If anything changed since then, nothing is applied.')
    summary_only: bool = Field(False, description='True omits the full matched list and returns counts, plan_id and any missing items.')
    async_job: bool = Field(False, description='True runs the search or relink in the background and returns a job_id to poll with project_storage_job_status.')


def _root_payload(name: str, item: dict, network_path: str | None = None) -> dict:
    path = item['path']
    available = storage_root_is_available(item)
    total_bytes = None
    free_bytes = None
    if available:
        try:
            usage = shutil.disk_usage(path)
            total_bytes = usage.total
            free_bytes = usage.free
        except OSError:
            pass
    return {
        'id': name,
        'label': item['label'],
        'read_only': storage_location_is_read_only(path),
        'available': available,
        'total_bytes': total_bytes,
        'free_bytes': free_bytes,
        'network_path': network_path,
    }


@router.get('/api/storage/roots', summary='List storage locations')
def list_storage_roots(vueio_session: str = Cookie(None), db: Session = Depends(get_db)):
    """List the external storage locations that can hold project folders.

    Each location has its `id`, label, free space, and whether it is available
    and read-only. Use the `id` as `storage_root` in create_project. The app's
    own storage, `data`, is not in this list. `network_path` is how computers
    on the network reach the location, if an administrator entered it.
    """
    _require_project_creator(vueio_session)
    network_paths = network_paths_by_root(db)
    return [_root_payload(name, item, network_paths.get(name)) for name, item in configured_project_storage_catalog().items()]


@router.get('/api/storage/browse', summary='Browse storage folders')
def browse_storage(root: str, path: str = '', vueio_session: str = Cookie(None)):
    """List the subfolders of a folder in a storage location.

    `root` is a location id from list_storage_roots. `path` is relative to the
    location. Leave it empty for the top folder. Files and hidden folders are
    not listed.
    """
    _require_project_creator(vueio_session)
    root = root.strip().lower()
    normalized = normalize_project_storage_path(path, allow_empty=True)
    if normalized:
        target = resolve_storage_location(root, normalized)
    else:
        item = configured_project_storage_catalog().get(root)
        if item is None:
            raise HTTPException(status_code=409, detail='Selected storage location is not configured')
        if not storage_root_is_available(item):
            raise HTTPException(
                status_code=409,
                detail='Selected storage location is unavailable or its mounted filesystem changed',
            )
        target = item['path'].resolve()
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail='Folder not found')
    base = configured_project_storage_roots()[root].resolve()
    folders = []
    for entry in sorted(target.iterdir(), key=lambda item: item.name.lower()):
        if entry.is_dir() and not entry.name.startswith('.') and entry.resolve().is_relative_to(base):
            folders.append({'name': entry.name, 'path': str(entry.relative_to(base))})
    return {'root': root, 'path': normalized, 'read_only': storage_location_is_read_only(target), 'folders': folders}


@router.post('/api/storage/folders', summary='Create a storage folder')
def create_storage_folder(data: StorageFolderCreate, vueio_session: str = Cookie(None)):
    """Create a folder in a storage location, for example for a new project.

    The app's own storage, `data`, is not allowed.
    """
    _require_project_creator(vueio_session)
    root = data.root.strip().lower()
    configured_roots = configured_project_storage_roots()
    if root == 'data' or root not in configured_roots:
        raise HTTPException(status_code=409, detail='Selected storage location is not configured')
    if not configured_roots[root].is_dir():
        raise HTTPException(status_code=409, detail='Selected storage location is unavailable')
    safe_name = ''.join(character for character in data.name.strip() if character not in '/\\').strip(' .')
    if not safe_name:
        raise HTTPException(status_code=400, detail='Folder name is required')
    parent = normalize_project_storage_path(data.path, allow_empty=True)
    relative = '/'.join(part for part in (parent, safe_name) if part)
    target = resolve_storage_location(root, relative)
    if storage_location_is_read_only(target):
        raise HTTPException(status_code=409, detail='Selected storage location is read-only')
    if target.exists():
        raise HTTPException(status_code=409, detail='Folder already exists')
    target.mkdir(parents=True)
    return {'root': root, 'path': relative, 'name': safe_name}


@router.post('/api/projects/{project_id}/relocate', summary='Relocate a project')
def relocate_project(
    project_id: str,
    data: ProjectRelocateRequest,
    background_tasks: BackgroundTasks,
    vueio_session: str = Cookie(None),
    db: Session = Depends(get_db),
):
    """Point a project at another folder that already holds its files.

    Vue.io does not copy files. It matches media records to files in the new
    folder by content. Media without a match becomes missing. With `dry_run`
    true (the default), it only returns a plan. To apply the plan, call again
    with `dry_run` false and its `plan_id`. For large projects or network
    drives, set `summary_only` true and `async_job` true, then poll
    project_storage_job_status. Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    root = data.root.strip().lower()
    normalized = normalize_project_storage_path(data.path)
    if data.async_job:
        job, is_new = start_project_storage_job(
            project.id,
            'relocate',
            root,
            normalized,
            dry_run=data.dry_run,
            revoke_shares=data.revoke_shares,
            expected_plan_id=data.plan_id,
            summary_only=data.summary_only,
        )
        if is_new:
            background_tasks.add_task(run_project_storage_job, job['job_id'])
        return job
    result = plan_project_relocation(db, project, root, normalized) if data.dry_run else commit_project_relocation(
        db,
        project,
        root,
        normalized,
        revoke_shares=data.revoke_shares,
        expected_plan_id=data.plan_id,
    )
    if data.summary_only:
        result = summarize_relocation_result(result)
    return {**result, 'project': serialize_horizon_project(db, project, user=user)}


@router.post('/api/projects/{project_id}/relink-media', summary='Find moved project media')
def relink_missing_project_media(
    project_id: str,
    data: MissingMediaRelinkRequest,
    background_tasks: BackgroundTasks,
    vueio_session: str = Cookie(None),
    db: Session = Depends(get_db),
):
    """Search the project folder for media files that moved, and relink them.

    Vue.io matches missing media records to files by size and content. `root`
    is the project's `storage_root`. `path` is its `storage_path` or a subfolder
    of it (see get_project). Use `dry_run`, `plan_id`, `summary_only` and
    `async_job` as in relocate_project. Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    root = data.root.strip().lower()
    normalized = normalize_project_storage_path(data.path)
    if data.async_job:
        job, is_new = start_project_storage_job(
            project.id,
            'relink',
            root,
            normalized,
            dry_run=data.dry_run,
            expected_plan_id=data.plan_id,
            summary_only=data.summary_only,
        )
        if is_new:
            background_tasks.add_task(run_project_storage_job, job['job_id'])
        return job
    result = plan_missing_media_relink(db, project, root, normalized) if data.dry_run else commit_missing_media_relink(
        db,
        project,
        root,
        normalized,
        expected_plan_id=data.plan_id,
    )
    if data.summary_only:
        result = summarize_relocation_result(result)
    return {**result, 'project': serialize_horizon_project(db, project, user=user)}


@router.get('/api/projects/{project_id}/storage-jobs/{job_id}', summary='Get storage job status')
def project_storage_job_status(
    project_id: str,
    job_id: str,
    summary_only: bool = Query(False, description='True omits the full matched list when returning the completed result.'),
    vueio_session: str = Cookie(None),
    db: Session = Depends(get_db),
):
    """Get the state of a background relocate_project or relink_missing_project_media job.

    `status` is queued, running, complete or error. When complete, `result`
    holds the plan or commit summary and `project` holds the updated project.
    Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    job = get_project_storage_job(project_id, job_id)
    if job['status'] == 'complete':
        if summary_only and isinstance(job.get('result'), dict):
            job['result'] = summarize_relocation_result(job['result'])
        job['project'] = serialize_horizon_project(db, project, user=user)
    return job


@router.get('/api/projects/{project_id}/verify-media', summary='Verify project media and playback readability')
def verify_project_media(
    project_id: str,
    tracker_ref: str | None = Query(None, description='Limit verification to one tracker id, slug or name.'),
    version_ids: list[str] | None = Query(None, description='Specific shot version IDs to probe directly.'),
    sample_per_tracker: int = Query(1, ge=0, le=20, description='Number of online versions per tracker to read-probe when version_ids is omitted.'),
    read_bytes: int = Query(4096, ge=0, le=65536, description='Leading bytes to read from each probed source file to prove storage readability.'),
    vueio_session: str = Cookie(None),
    db: Session = Depends(get_db),
):
    """Verify project storage availability, version inventory and live file readability.

    Reads the leading bytes of representative or named shot versions directly
    from the backing storage so administrators can confirm files are actually
    readable, not just cached. Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    serialized = serialize_horizon_project(db, project, user=user)

    trackers_query = db.query(HorizonTracker).filter(HorizonTracker.project_id == project.id).order_by(HorizonTracker.name.asc())
    trackers = trackers_query.all()
    if tracker_ref:
        ref_lower = tracker_ref.strip().lower()
        trackers = [
            t for t in trackers
            if t.id == tracker_ref or t.slug.lower() == ref_lower or t.name.lower() == ref_lower
        ]
        if not trackers:
            raise HTTPException(status_code=404, detail='Tracker not found')
    tracker_by_id = {t.id: t for t in trackers}
    tracker_ids = list(tracker_by_id)

    shots = (
        db.query(HorizonShot)
        .filter(HorizonShot.project_id == project.id, HorizonShot.tracker_id.in_(tracker_ids))
        .all()
        if tracker_ids else []
    )
    shot_by_id = {s.id: s for s in shots}
    versions = (
        db.query(HorizonShotVersion)
        .filter(HorizonShotVersion.project_id == project.id, HorizonShotVersion.tracker_id.in_(tracker_ids))
        .order_by(HorizonShotVersion.created_at.desc())
        .all()
        if tracker_ids else []
    )
    asset_ids = {v.media_asset_id for v in versions if v.media_asset_id}
    assets = (
        {a.id: a for a in db.query(MediaAsset).filter(MediaAsset.id.in_(asset_ids)).all()}
        if asset_ids else {}
    )

    requested_ids = set(version_ids or ())
    per_tracker: dict[str, dict] = {
        t.id: {
            'id': t.id,
            'name': t.name,
            'shot_count': 0,
            'version_count': 0,
            'online_versions': 0,
            'offline_versions': 0,
        }
        for t in trackers
    }
    for shot in shots:
        if shot.tracker_id in per_tracker:
            per_tracker[shot.tracker_id]['shot_count'] += 1

    offline_versions: list[dict] = []
    probe_candidates: list[tuple[HorizonShotVersion, MediaAsset | None]] = []
    sampled_per_tracker: dict[str, int] = {tid: 0 for tid in tracker_ids}
    online_total = 0
    offline_total = 0

    for version in versions:
        summary = per_tracker.get(version.tracker_id)
        if summary is None:
            continue
        summary['version_count'] += 1
        asset = assets.get(version.media_asset_id) if version.media_asset_id else None
        full_path = None
        if asset is not None:
            full_path, _, _ = resolve_media_asset_path(asset, project.id, db=db, validate_source=False)
        exists = bool(full_path and full_path.is_file())
        if exists:
            summary['online_versions'] += 1
            online_total += 1
            if requested_ids:
                if version.id in requested_ids:
                    probe_candidates.append((version, asset))
            elif sampled_per_tracker[version.tracker_id] < sample_per_tracker:
                sampled_per_tracker[version.tracker_id] += 1
                probe_candidates.append((version, asset))
        else:
            summary['offline_versions'] += 1
            offline_total += 1
            if requested_ids and version.id in requested_ids:
                probe_candidates.append((version, asset))
            if len(offline_versions) < 50:
                shot = shot_by_id.get(version.shot_id)
                offline_versions.append({
                    'tracker_name': summary['name'],
                    'shot_code': shot.shot_code if shot else version.shot_id,
                    'version_id': version.id,
                    'label': version.label,
                    'media_asset_id': version.media_asset_id,
                    'file_path': asset.file_path if asset else None,
                    'unavailable_reason': asset.unavailable_reason if asset else 'missing_asset',
                })

    samples: list[dict] = []
    for version, asset in probe_candidates:
        tracker = tracker_by_id.get(version.tracker_id)
        shot = shot_by_id.get(version.shot_id)
        entry = {
            'tracker_name': tracker.name if tracker else version.tracker_id,
            'shot_code': shot.shot_code if shot else version.shot_id,
            'version_id': version.id,
            'label': version.label,
            'media_asset_id': version.media_asset_id,
            'file_path': asset.file_path if asset else None,
            'exists': False,
            'readable': False,
            'file_size': None,
            'bytes_read': 0,
            'sha256_prefix': None,
            'error': None,
        }
        if asset is None:
            entry['error'] = 'missing_asset'
            samples.append(entry)
            continue
        full_path, _, _ = resolve_media_asset_path(asset, project.id, db=db, validate_source=False)
        if not full_path or not full_path.is_file():
            entry['error'] = asset.unavailable_reason or 'file_not_found'
            samples.append(entry)
            continue
        entry['exists'] = True
        try:
            entry['file_size'] = full_path.stat().st_size
            if read_bytes > 0:
                with full_path.open('rb') as handle:
                    chunk = handle.read(read_bytes)
                entry['bytes_read'] = len(chunk)
                entry['readable'] = len(chunk) > 0 or entry['file_size'] == 0
                entry['sha256_prefix'] = hashlib.sha256(chunk).hexdigest()[:16]
            else:
                entry['readable'] = True
        except OSError as exc:
            entry['error'] = str(exc)
        samples.append(entry)

    return {
        'project_id': project.id,
        'title': project.title,
        'storage_root': serialized.get('storage_root'),
        'storage_path': serialized.get('storage_path'),
        'storage_available': serialized.get('storage_available'),
        'storage_read_only': serialized.get('storage_read_only'),
        'has_offline_media': serialized.get('has_offline_media'),
        'unavailable_asset_count': serialized.get('unavailable_asset_count'),
        'tracker_count': len(trackers),
        'shot_count': len(shots),
        'version_count': len(versions),
        'online_version_count': online_total,
        'offline_version_count': offline_total,
        'trackers': list(per_tracker.values()),
        'samples': samples,
        'offline_versions': offline_versions,
        'offline_versions_truncated': max(0, offline_total - len(offline_versions)),
    }


@router.post('/api/projects/{project_id}/migrate-storage', summary='Copy a project to external storage')
def migrate_project_storage(project_id: str, data: ProjectMigrateStorageRequest, background_tasks: BackgroundTasks, vueio_session: str = Cookie(None), db: Session = Depends(get_db)):
    """Copy a project from the app's own storage to a folder in a storage location.

    After the copy, the project uses the new folder. The original folder stays.
    With `dry_run` true (the default), Vue.io only returns a plan. Otherwise it
    starts a background job and returns its `job_id`. Check the job with
    project_storage_migration_status. Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    root = data.root.strip().lower()
    normalized = normalize_project_storage_path(data.path)
    if data.dry_run:
        result = plan_internal_storage_migration(db, project, root, normalized)
        return {**result, 'project': serialize_horizon_project(db, project, user=user)}
    job, is_new = start_project_migration(project.id, root, normalized, expected_plan_id=data.plan_id)
    if is_new:
        background_tasks.add_task(run_project_migration, job['job_id'])
    return job


@router.get('/api/projects/{project_id}/migrate-storage/status', summary='Get storage copy status')
def project_storage_migration_status(project_id: str, job_id: str, vueio_session: str = Cookie(None), db: Session = Depends(get_db)):
    """Get the state of a project storage copy job.

    `job_id` comes from migrate_project_storage. `status` is queued, running,
    complete or error. Vue.io keeps jobs in memory, so a restart loses them.
    Administrators only.
    """
    user = require_admin(vueio_session)
    project = get_horizon_project(db, project_id)
    job = get_project_migration_job(project_id, job_id)
    if job['status'] == 'complete':
        job['project'] = serialize_horizon_project(db, project, user=user)
    return job
