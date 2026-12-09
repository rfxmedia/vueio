from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, File, Form, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import get_db
from app.models import HorizonProject, MediaAsset
from app.services.auth import get_request_user, get_request_agent_key
from app.services.file_access import require_user_file_browser_read_access
from app.services.horizons_fresh import (
    get_horizon_project,
    get_visible_horizon_media_asset_by_path,
    is_horizon_workspace_root_path,
    is_restricted_horizon_artist,
    require_horizon_user_workspace_path,
    require_horizon_project_access,
    select_horizon_preview_asset,
    update_horizon_project,
)
from app.services.horizons.extras import is_extra_only_asset
from app.services.horizons.media import can_access_horizon_media_asset_id, get_visible_horizon_media_assets_by_paths
from app.services.hls_streaming import get_hls_thumbnail_source
from app.services.horizon_pages import get_horizon_page_by_ref, page_allows_path
from app.services.media import (
    DELIVERY_POSTER_WIDTH,
    ENTITY_COVER_MAX_WIDTH,
    IMAGE_EXTENSIONS,
    THUMBNAIL_WIDTH,
    VIDEO_EXTENSIONS,
    build_thumbnail_response,
    cached_file_response,
    cached_image_media_type,
    format_duration_label,
    format_size,
    get_video_duration_quick,
    probe_cached_video_durations,
    queue_thumbnail_generation,
    save_resized_webp_bytes,
)
from app.services.media_serving import MAX_CUSTOM_THUMBNAIL_BYTES, DownloadAuditSpec, serve_zip_entries
from app.services.upload_payloads import read_bounded_upload, require_valid_image
from app.services.horizon_entity_thumbnails import (
    build_horizon_entity_upload_name,
    entity_thumbnail_cache_control,
    get_horizon_entity_thumbnail_record,
    get_horizon_entity_upload_path,
    project_thumbnail_snapshot,
    normalize_horizon_thumbnail_entity,
    set_horizon_entity_thumbnail_record,
)
from app.services.media_assets import attach_canonical_media_identity
from app.services.media_resolution import (
    delivery_poster_cache_path_for_identity,
    delivery_poster_cache_path_for_media,
    generated_thumbnail_cache_path_for_identity,
    media_root_cache_identity,
    stored_media_asset_cache_identity,
    resolve_media_asset_path,
    resolve_media_full_path,
    thumbnail_cache_path_for_media,
)
from app.services.project_content_gateway import HorizonsProjectAuthPolicy, collect_zip
from app.services.share_access import _path_within_shared_root, is_horizons_share_project, validate_share
from app.services.shot_registry import list_horizon_shot_registry_entries

settings = get_settings()
router = APIRouter(tags=['horizons-project-support'])


def _is_delivery_thumbnail_variant(variant: str | None) -> bool:
    return str(variant or '').strip().lower() in {'delivery', 'delivery_poster', 'poster'}


def _ensure_mutable_thumbnail_entity(entity_type: str, entity_path: str | None) -> None:
    if entity_type == 'folder' and is_horizon_workspace_root_path(entity_path):
        raise HTTPException(status_code=400, detail='Workspace folders cannot be customized')


def _authorize_thumbnail_mutation(
    db: Session,
    project_id: str,
    user: dict,
    access_role: str,
    entity_type: str,
    entity_path: str | None,
) -> str | None:
    _ensure_mutable_thumbnail_entity(entity_type, entity_path)
    if not is_restricted_horizon_artist(user, access_role):
        return entity_path
    if entity_type != 'folder':
        raise HTTPException(status_code=403, detail='Project content management access required')
    return require_horizon_user_workspace_path(
        db,
        project_id,
        user,
        entity_path,
        allow_workspace_root=False,
    )


class HorizonsBatchMediaInfoRequest(BaseModel):
    paths: list[str] = Field(description='File paths, relative to the project folder. At most 80.')


class HorizonsFolderZipRequest(BaseModel):
    path: str
    filename: Optional[str] = None


class HorizonsEntityThumbnailSelectRequest(BaseModel):
    entity_type: str = Field('project', description="'project' for the project cover or 'folder' for a project folder.")
    path: Optional[str] = Field(None, description="The folder, relative to the project folder. Required when entity_type is 'folder'.")
    source_path: str = Field(description='An image or video file, relative to the media root (the File Browser root).')


def _require_horizons_viewer(project_id: str, vueio_session: str | None, x_vueio_agent_key: str | None, db: Session):
    user, auth_mode = get_request_user(vueio_session, x_vueio_agent_key)
    project, access_role = require_horizon_project_access(db, project_id, user, auth_mode=auth_mode, required_role='viewer')
    return user, access_role, project


def _require_horizons_editor(project_id: str, vueio_session: str | None, db: Session):
    # Agents may change covers like their person can; the key comes from the request.
    user, auth_mode = get_request_user(vueio_session, get_request_agent_key())
    project, access_role = require_horizon_project_access(db, project_id, user, auth_mode=auth_mode, required_role='editor')
    return user, access_role, project


def _resolve_horizons_thumbnail_viewer(project_id: str, vueio_session: str | None, x_vueio_agent_key: str | None, share_id: str | None, share_token: str | None, entity_type: str, entity_path: str | None, db: Session):
    try:
        normalized_type, normalized_path = normalize_horizon_thumbnail_entity(entity_type, entity_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail='Invalid thumbnail target') from exc
    if share_id:
        share = validate_share(share_id, None, db, ['project', 'project-folder', 'tracker', 'project-file', 'page'], share_token=share_token, track_access=False)
        if not is_horizons_share_project(share) or share.project_id != project_id:
            raise HTTPException(status_code=403, detail='Access denied')
        if normalized_type == 'folder':
            if share.share_type in {'tracker', 'project-file'}:
                raise HTTPException(status_code=403, detail='Access denied - folder thumbnail unavailable for this share')
            if share.share_type == 'project-folder' and share.path and not _path_within_shared_root(share.path, normalized_path or ''):
                raise HTTPException(status_code=403, detail='Access denied - path outside shared folder')
            if share.share_type == 'page':
                page = get_horizon_page_by_ref(db, project_id, share.page_id or '')
                if not page_allows_path(page, normalized_path or ''):
                    raise HTTPException(status_code=403, detail='Access denied - folder is not referenced by this page')
        return None, 'share', get_horizon_project(db, project_id)
    return _require_horizons_viewer(project_id, vueio_session, x_vueio_agent_key, db)


def _resolve_horizons_thumbnail_source(
    db: Session,
    project_id: str,
    source_path: str,
    *,
    storage_scope: str | None = 'media_root',
    user: dict | None = None,
    access_role: str | None = None,
    delivery_poster: bool = False,
):
    normalized_source = str(source_path or '').strip().strip('/')
    if not normalized_source:
        raise HTTPException(status_code=400, detail='Source path is required')

    asset = None
    if storage_scope == 'project':
        asset = get_visible_horizon_media_asset_by_path(db, project_id, normalized_source, user=user, access_role=access_role)
    if asset is not None:
        full_path, cache_key, resolved_scope = resolve_media_asset_path(asset, project_id=project_id, db=db)
    else:
        full_path, cache_key = resolve_media_full_path(normalized_source, project_id, storage_scope=storage_scope)
        resolved_scope = storage_scope

    if not full_path or not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail='Thumbnail source not found')
    if access_role == 'share':
        from app.services.horizons.version_publication import held_media_paths_for_project

        if full_path.resolve(strict=False) in held_media_paths_for_project(db, project_id):
            raise HTTPException(status_code=404, detail='Thumbnail source not found')
    if full_path.suffix.lower() not in IMAGE_EXTENSIONS and full_path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail='Thumbnail source must be an image or video')

    if delivery_poster:
        thumb_path = delivery_poster_cache_path_for_identity(cache_key) if cache_key else delivery_poster_cache_path_for_media(project_id, normalized_source, full_path, storage_scope=resolved_scope)
    else:
        thumb_path = generated_thumbnail_cache_path_for_identity(cache_key) if cache_key else thumbnail_cache_path_for_media(project_id, normalized_source, full_path, storage_scope=resolved_scope)
    return normalized_source, full_path, thumb_path, resolved_scope, cache_key


def _set_project_thumbnail_marker(db: Session, project_id: str):
    marker = f'__entity_thumbnail__:{time.time_ns()}'
    update_horizon_project(db, project_id, thumbnail_path=marker, fields_set={'thumbnail_path'})


def _build_project_thumbnail_response(full_path: Path, thumb_path: Path, *, missing_detail: str, cache_key: str | None, queue_missing: bool, delivery_poster: bool, request: Request | None = None):
    has_cached = False
    try:
        has_cached = thumb_path.exists() and thumb_path.stat().st_size > 0
    except OSError:
        has_cached = False
    preferred_source = None if (delivery_poster or has_cached) else (get_hls_thumbnail_source(cache_key) if cache_key else None)
    return build_thumbnail_response(
        full_path,
        thumb_path,
        request=request,
        missing_detail=missing_detail,
        preferred_video_source=preferred_source,
        queue_missing=queue_missing,
        thumbnail_width=DELIVERY_POSTER_WIDTH if delivery_poster else THUMBNAIL_WIDTH,
    )


def _resolve_legacy_project_thumbnail(db: Session, project_id: str, project, user: dict | None, access_role: str | None, *, queue_missing: bool = True, delivery_poster: bool = False, request: Request | None = None):
    original_marker = project.thumbnail_path
    thumbnail_path = str(original_marker or '').strip()
    if thumbnail_path and thumbnail_path.startswith('__uploaded_project_'):
        upload_path = settings.thumbnail_dir / f'project_{project_id}.jpg'
        response = project_thumbnail_snapshot(project_id, f'legacy:{thumbnail_path}', request=request, cached=upload_path, poster=delivery_poster)
        if response is not None:
            return response
        raise HTTPException(status_code=404, detail='No project thumbnail')

    if thumbnail_path.startswith('__entity_thumbnail__'):
        raise HTTPException(status_code=404, detail='No project thumbnail')

    if thumbnail_path and not thumbnail_path.startswith('__auto_asset__:'):
        _source_path, full_path, thumb_path, _resolved_scope, cache_key = _resolve_horizons_thumbnail_source(
            db,
            project_id,
            thumbnail_path,
            storage_scope=None,
            user=user,
            access_role=access_role,
            delivery_poster=delivery_poster,
        )
        return _build_project_thumbnail_response(full_path, thumb_path, missing_detail='No project thumbnail', cache_key=cache_key, queue_missing=queue_missing, delivery_poster=delivery_poster, request=request)

    asset = db.get(MediaAsset, thumbnail_path.removeprefix('__auto_asset__:')) if thumbnail_path.startswith('__auto_asset__:') else None
    if asset is not None and is_extra_only_asset(db, project_id, asset.id):
        # A cover picked before the file became a matte is picked again.
        asset = None
    if asset is None:
        # Pin the first eligible cover in the existing project field. A compare
        # and set keeps concurrent requests from replacing a manual selection.
        asset = select_horizon_preview_asset(db, project_id, user=user, access_role='share')
        if asset:
            marker = f'__auto_asset__:{asset.id}'
            changed = db.query(HorizonProject).filter(HorizonProject.id == project_id, HorizonProject.thumbnail_path == original_marker).update({'thumbnail_path': marker}, synchronize_session=False)
            db.commit()
            db.refresh(project)
            if not changed:
                return resolve_horizon_entity_thumbnail_response(db, project_id, 'project', None, user=user, access_role=access_role, project=project, queue_missing=queue_missing, delivery_poster=delivery_poster, request=request)
    if not asset or asset.project_id != project_id or not can_access_horizon_media_asset_id(db, project_id, asset.id, user=user, access_role=access_role):
        raise HTTPException(status_code=404, detail='No project thumbnail')
    if access_role == 'share':
        from app.services.horizons.version_publication import held_media_asset_ids_for_project
        if asset.id in held_media_asset_ids_for_project(db, project_id):
            raise HTTPException(status_code=404, detail='No project thumbnail')
    identity = f'auto:{asset.id}'
    cache_identity = stored_media_asset_cache_identity(asset)
    cached = delivery_poster_cache_path_for_identity(cache_identity) if delivery_poster else generated_thumbnail_cache_path_for_identity(cache_identity)
    response = project_thumbnail_snapshot(project_id, identity, request=request, cached=cached, poster=delivery_poster)
    if response is not None:
        return response
    full_path, cache_key, _storage_scope = resolve_media_asset_path(asset, project_id=project_id, db=db)
    if not full_path or not full_path.exists():
        raise HTTPException(status_code=404, detail='No project thumbnail')
    cache_identity = cache_key or f'asset:{asset.id}'
    thumb_path = delivery_poster_cache_path_for_identity(cache_identity) if delivery_poster else generated_thumbnail_cache_path_for_identity(cache_identity)
    return project_thumbnail_snapshot(project_id, identity, request=request, source=full_path, cached=thumb_path, poster=delivery_poster, queue_missing=queue_missing)


def resolve_horizon_entity_thumbnail_response(db: Session, project_id: str, entity_type: str, entity_path: str | None, *, user: dict | None = None, access_role: str | None = None, project=None, queue_missing: bool = True, delivery_poster: bool = False, request: Request | None = None):
    try:
        normalized_type, normalized_path = normalize_horizon_thumbnail_entity(entity_type, entity_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail='Invalid thumbnail target') from exc
    record = get_horizon_entity_thumbnail_record(project_id, normalized_type, normalized_path)
    if record:
        mode = str(record.get('mode') or '').strip().lower()
        if mode == 'uploaded':
            upload_name = str(record.get('upload_name') or '').strip()
            upload_path = get_horizon_entity_upload_path(upload_name)
            if normalized_type == 'project' and upload_name:
                response = project_thumbnail_snapshot(project_id, f'uploaded:{upload_name}:{record.get("updated_at", "")}', request=request, source=upload_path, poster=delivery_poster, queue_missing=queue_missing)
                if response is not None:
                    return response
            if upload_name and upload_path.exists():
                return cached_file_response(
                    upload_path,
                    request=request,
                    media_type=cached_image_media_type(upload_path),
                    headers={'Cache-Control': entity_thumbnail_cache_control(request)},
                )
            raise HTTPException(status_code=404, detail='No thumbnail uploaded')
        if mode == 'source':
            source_path = str(record.get('source_path') or '').strip()
            storage_scope = str(record.get('storage_scope') or 'media_root').strip() or 'media_root'
            identity = f'selected:{storage_scope}:{source_path}:{record.get("updated_at", "")}'
            if normalized_type == 'project' and storage_scope == 'media_root':
                if access_role == 'share':
                    from app.services.horizons.version_publication import held_media_paths_for_project
                    if (settings.MEDIA_ROOT / source_path).resolve(strict=False) in held_media_paths_for_project(db, project_id):
                        raise HTTPException(status_code=404, detail='No project thumbnail')
                # Explicitly selected covers remain available after media moves.
                # Existing cached frames can be adopted without touching media.
                key = media_root_cache_identity(source_path)
                cached = delivery_poster_cache_path_for_identity(key) if delivery_poster else generated_thumbnail_cache_path_for_identity(key)
                if delivery_poster and not cached.is_file():
                    cached = generated_thumbnail_cache_path_for_identity(key)
                response = project_thumbnail_snapshot(project_id, identity, request=request, cached=cached, poster=delivery_poster)
                if response is not None:
                    return response
            _source_path, full_path, thumb_path, _resolved_scope, cache_key = _resolve_horizons_thumbnail_source(
                db,
                project_id,
                source_path,
                storage_scope=storage_scope,
                user=user,
                access_role=access_role,
                delivery_poster=delivery_poster,
            )
            if normalized_type == 'project':
                return project_thumbnail_snapshot(project_id, identity, request=request, source=full_path, cached=thumb_path, poster=delivery_poster, queue_missing=queue_missing)
            return _build_project_thumbnail_response(full_path, thumb_path, missing_detail='No thumbnail', cache_key=cache_key, queue_missing=queue_missing, delivery_poster=delivery_poster, request=request)

    if normalized_type == 'project':
        return _resolve_legacy_project_thumbnail(db, project_id, project or get_horizon_project(db, project_id), user, access_role, queue_missing=queue_missing, delivery_poster=delivery_poster, request=request)

    raise HTTPException(status_code=404, detail='No folder thumbnail')


@router.post('/api/horizons/projects/{project_id}/media-info/batch', summary='Get details of project files')
def batch_horizons_media_info(project_id: str, payload: HorizonsBatchMediaInfoRequest, vueio_session: str | None = Cookie(None), x_vueio_agent_key: str | None = Header(None), db: Session = Depends(get_db)):
    """Return the size, dates and video duration of up to 80 project files.

    An item for a file that is not found or not visible to you has
    `missing: true`. A file with a media asset also has its `media_asset_id`.
    """
    user, access_role, _project = _require_horizons_viewer(project_id, vueio_session, x_vueio_agent_key, db)

    paths: list[str] = []
    seen = set()
    for raw in payload.paths or []:
        path = str(raw or '').strip()
        if not path or path in seen:
            continue
        seen.add(path)
        paths.append(path)
    if len(paths) > 80:
        raise HTTPException(status_code=400, detail='Too many paths (max 80)')

    restricted_view = is_restricted_horizon_artist(user, access_role)
    assets_by_path = get_visible_horizon_media_assets_by_paths(
        db,
        project_id,
        paths,
        user=user,
        access_role=access_role,
    )
    resolved_items = []
    videos = []
    for path in paths:
        asset = assets_by_path.get(path.strip('/'))
        full_path = None
        if asset is not None:
            full_path, _cache_key, _storage_scope = resolve_media_asset_path(asset, project_id=project_id, db=db)
        elif not restricted_view:
            full_path, _cache_key = resolve_media_full_path(path, project_id, storage_scope='project')

        if not full_path or not full_path.exists() or not full_path.is_file():
            resolved_items.append({'path': path, 'missing': True})
            continue

        stat = full_path.stat()
        ext = full_path.suffix.lower()
        if ext in VIDEO_EXTENSIONS:
            videos.append((full_path, stat))
        resolved_items.append({
            'path': path,
            'asset': asset,
            'full_path': full_path,
            'stat': stat,
            'ext': ext,
        })

    durations = probe_cached_video_durations(videos, probe=get_video_duration_quick)
    items = []
    for resolved in resolved_items:
        if resolved.get('missing'):
            items.append(resolved)
            continue
        path = resolved['path']
        asset = resolved['asset']
        full_path = resolved['full_path']
        stat = resolved['stat']
        ext = resolved['ext']
        duration = durations.get(full_path) if ext in VIDEO_EXTENSIONS else None
        if isinstance(duration, Exception):
            items.append({'path': path, 'error': 'Unable to inspect file'})
            continue
        items.append(attach_canonical_media_identity({
            'path': path,
            'file_path': path,
            'name': full_path.name,
            'extension': ext.lstrip('.'),
            'size': stat.st_size,
            'size_formatted': format_size(stat.st_size),
            'created_at': getattr(stat, 'st_birthtime', stat.st_ctime),
            'modified_at': stat.st_mtime,
            'is_video': ext in VIDEO_EXTENSIONS,
            'is_image': ext in IMAGE_EXTENSIONS,
            'duration': duration,
            'duration_formatted': format_duration_label(duration) if duration else None,
        }, media_asset_id=asset.id if asset is not None else None))
    return {'items': items}


@router.post('/api/horizons/projects/{project_id}/thumbnail/select', summary='Set a cover from storage')
def select_horizons_entity_thumbnail(project_id: str, payload: HorizonsEntityThumbnailSelectRequest, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Use a storage file as the cover of a project or of a project folder.

    It replaces the old cover. An old uploaded cover image is deleted. The
    source file does not change.
    """
    user, access_role, _project = _require_horizons_editor(project_id, vueio_session, db)
    try:
        entity_type, entity_path = normalize_horizon_thumbnail_entity(payload.entity_type, payload.path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail='Invalid thumbnail target') from exc
    entity_path = _authorize_thumbnail_mutation(db, project_id, user, access_role, entity_type, entity_path)
    require_user_file_browser_read_access(user, payload.source_path)
    source_path, full_path, _thumb_path, resolved_scope, cache_key = _resolve_horizons_thumbnail_source(
        db,
        project_id,
        payload.source_path,
        storage_scope='media_root',
    )

    existing = get_horizon_entity_thumbnail_record(project_id, entity_type, entity_path)
    if existing and str(existing.get('mode') or '').strip().lower() == 'uploaded':
        old_upload_name = str(existing.get('upload_name') or '').strip()
        old_upload_path = get_horizon_entity_upload_path(old_upload_name)
        if old_upload_name and old_upload_path.exists():
            try:
                old_upload_path.unlink()
            except Exception:
                pass

    set_horizon_entity_thumbnail_record(project_id, entity_type, {
        'mode': 'source',
        'source_path': source_path,
        'storage_scope': 'media_root',
        'updated_at': time.time(),
    }, entity_path)
    if entity_type == 'project':
        _set_project_thumbnail_marker(db, project_id)
        if full_path.suffix.lower() in VIDEO_EXTENSIONS:
            poster_path = delivery_poster_cache_path_for_identity(cache_key) if cache_key else delivery_poster_cache_path_for_media(project_id, source_path, full_path, storage_scope=resolved_scope)
            queue_thumbnail_generation(full_path, poster_path, width=DELIVERY_POSTER_WIDTH)
    return {'status': 'success', 'entity_type': entity_type, 'path': entity_path, 'source_path': source_path}


@router.post('/api/horizons/projects/{project_id}/thumbnail/upload', summary='Upload a cover image')
async def upload_horizons_project_thumbnail(
    project_id: str,
    file: UploadFile = File(...),
    entity_type: str = Form('project'),
    path: str | None = Form(None),
    vueio_session: str | None = Cookie(None),
    db: Session = Depends(get_db),
):
    """Upload an image as the cover of a project or of a project folder.

    `entity_type` is 'project' or 'folder'. For a folder, `path` is the folder,
    relative to the project folder. The image must be 20 MiB or smaller. It
    replaces the old cover. An old uploaded cover image is deleted.
    """
    filename = file.filename or 'thumbnail.jpg'
    ext = Path(filename).suffix.lower()
    if ext not in IMAGE_EXTENSIONS and not str(file.content_type or '').startswith('image/'):
        raise HTTPException(status_code=400, detail='Upload must be an image')

    def _authorize():
        user, access_role, _project = _require_horizons_editor(project_id, vueio_session, db)
        try:
            normalized_type, normalized_path = normalize_horizon_thumbnail_entity(entity_type, path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail='Invalid thumbnail target') from exc
        normalized_path = _authorize_thumbnail_mutation(db, project_id, user, access_role, normalized_type, normalized_path)
        return normalized_type, normalized_path

    normalized_type, normalized_path = await run_in_threadpool(_authorize)

    contents = await read_bounded_upload(
        file,
        max_bytes=MAX_CUSTOM_THUMBNAIL_BYTES,
        too_large_detail='Thumbnail image is too large',
    )

    def _store_resized():
        require_valid_image(contents, detail='Thumbnail image is invalid')

        existing = get_horizon_entity_thumbnail_record(project_id, normalized_type, normalized_path)
        if existing and str(existing.get('mode') or '').strip().lower() == 'uploaded':
            old_upload_name = str(existing.get('upload_name') or '').strip()
            old_upload_path = get_horizon_entity_upload_path(old_upload_name)
            if old_upload_name and old_upload_path.exists():
                try:
                    old_upload_path.unlink()
                except Exception:
                    pass

        upload_name = build_horizon_entity_upload_name(project_id, normalized_type, normalized_path, filename)
        upload_path = get_horizon_entity_upload_path(upload_name)
        max_width = ENTITY_COVER_MAX_WIDTH if normalized_type == 'project' else THUMBNAIL_WIDTH
        save_resized_webp_bytes(contents, upload_path, max_width=max_width, quality=82)

        set_horizon_entity_thumbnail_record(project_id, normalized_type, {
            'mode': 'uploaded',
            'upload_name': upload_name,
            'updated_at': time.time(),
        }, normalized_path)
        if normalized_type == 'project':
            _set_project_thumbnail_marker(db, project_id)
        return {'status': 'success', 'entity_type': normalized_type, 'path': normalized_path, 'upload_name': upload_name}

    return await run_in_threadpool(_store_resized)


@router.head('/api/horizons/projects/{project_id}/thumbnail/uploaded', deprecated=True)
@router.get('/api/horizons/projects/{project_id}/thumbnail/uploaded', deprecated=True, summary='Get an old uploaded project cover')
def get_uploaded_horizons_project_thumbnail(project_id: str, request: Request, vueio_session: str | None = Cookie(None), x_vueio_agent_key: str | None = Header(None), db: Session = Depends(get_db)):
    """Return a project cover image from the old upload store, if one exists.

    Covers from the current upload route are not served here. To get the
    current cover, use the resolved thumbnail route.
    """
    _user, _access_role, _project = _require_horizons_viewer(project_id, vueio_session, x_vueio_agent_key, db)
    thumb_path = settings.thumbnail_dir / f'project_{project_id}.jpg'
    if thumb_path.exists():
        return cached_file_response(
            thumb_path,
            request=request,
            media_type=cached_image_media_type(thumb_path),
            headers={'Cache-Control': 'private, max-age=3600'},
        )
    raise HTTPException(status_code=404, detail='No uploaded thumbnail')


@router.head('/api/horizons/projects/{project_id}/thumbnail/resolved')
@router.get('/api/horizons/projects/{project_id}/thumbnail/resolved', summary='Get a project or folder cover')
def get_resolved_horizons_project_thumbnail(
    project_id: str,
    request: Request,
    entity_type: str = 'project',
    path: str | None = None,
    share_id: str | None = None,
    share_token: str | None = None,
    cached_only: bool = False,
    variant: str | None = None,
    vueio_session: str | None = Cookie(None),
    x_vueio_agent_key: str | None = Header(None),
    db: Session = Depends(get_db),
):
    """Return the cover image of a project, or of a project folder.

    For a folder, set `entity_type` to 'folder' and `path` to the folder,
    relative to the project folder. `variant=poster` gives a larger image. If
    the project has no chosen cover, the server picks a project file and keeps
    it as the cover. A 202 response is returned while an image is made;
    `cached_only` does not start that work.
    """
    user, access_role, project = _resolve_horizons_thumbnail_viewer(project_id, vueio_session, x_vueio_agent_key, share_id, share_token, entity_type, path, db)
    return resolve_horizon_entity_thumbnail_response(
        db,
        project_id,
        entity_type,
        path,
        user=user,
        access_role=access_role,
        project=project,
        queue_missing=not cached_only,
        delivery_poster=_is_delivery_thumbnail_variant(variant),
        request=request,
    )


@router.post('/api/horizons/projects/{project_id}/folder-zip')
def download_horizons_project_folder_zip(project_id: str, data: HorizonsFolderZipRequest, background_tasks: BackgroundTasks, request: Request, vueio_session: str | None = Cookie(None), x_vueio_agent_key: str | None = Header(None), db: Session = Depends(get_db)):
    if not data.path:
        raise HTTPException(status_code=400, detail='No path provided')
    user, access_role, _project = _require_horizons_viewer(project_id, vueio_session, x_vueio_agent_key, db)
    entries = collect_zip(HorizonsProjectAuthPolicy(db, project_id, user, access_role), [data.path])
    filename = data.filename or Path(data.path).name
    return serve_zip_entries(
        entries,
        filename,
        background_tasks,
        db,
        request=request,
        audit=DownloadAuditSpec({
            'user': user,
            'source': 'app',
            'project_id': project_id,
            'event_type': 'download_folder_zip',
            'resource_type': 'project_folder',
            'resource_id': data.path,
            'resource_name': Path(data.path).name,
            'filename': filename,
            'paths': [data.path],
            'metadata': {'access_role': access_role},
        }),
    )


@router.get('/api/horizons/projects/{project_id}/shot-registry', summary='List shots across trackers')
def get_horizons_project_shot_registry(project_id: str, tracker_name: str | None = None, vueio_session: str | None = Cookie(None), x_vueio_agent_key: str | None = Header(None), db: Session = Depends(get_db)):
    """List the shots that you can see in every tracker of a project, or in one.

    `tracker_name` takes a tracker id, slug or name. In each entry, `shot_id`
    is the shot code, and `latest_file_path` is the file of the latest version.
    """
    user, access_role, _project = _require_horizons_viewer(project_id, vueio_session, x_vueio_agent_key, db)
    entries = list_horizon_shot_registry_entries(db, project_id, tracker_name=tracker_name, user=user, access_role=access_role)
    return {'entries': entries}
