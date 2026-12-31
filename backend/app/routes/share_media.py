from __future__ import annotations

from pathlib import Path
from typing import List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import HorizonShotExtra
from app.services.horizons.extras import comparison_extra_file
from app.services.media_serving import (
    DownloadAuditSpec,
    HlsRouteBuilder,
    get_object_file_info,
    get_object_hls_asset,
    get_object_hls_manifest,
    get_object_hls_status,
    get_object_scrub_sprite,
    get_object_thumbnail,
    media_target_from_resolved,
    media_target,
    serve_download,
    serve_file,
    serve_hls_asset,
    serve_hls_manifest,
    serve_hls_status,
    serve_thumbnail,
    serve_zip_entries,
    stream_object_file,
)
from app.services.media_resolution import generated_thumbnail_cache_path_for_identity
from app.services.naming import readable_file_name_part
from app.services.project_content_gateway import (
    AuthorizedZipRequest,
    ContentRef,
    SharedMediaPolicy,
    SharedPagePolicy,
    SharedProjectFilePolicy,
    SharedProjectFolderPolicy,
    SharedProjectPolicy,
    build_metadata,
    object_payload_tuple,
    resolve_content,
    resolve_horizons_object_share,
)
from app.services.share_access import normalize_virtual_path, require_shared_zip_path, resolve_shared_media_target, validate_share
from app.services.zip_utils import ZipFileIdentity, collect_boundary_zip_entries, new_zip_discovery_budget
from app.services.model_preview import serve_model
from app.services.comparison import comparison_file, comparison_status, resolve_comparison
from app.services.comparison_export import EXPORT_OPENAPI, cancel_export, read_export_request, resolve_export, start_export
from app.services.tracker_downloads import tracker_version_download_name

router = APIRouter(tags=['share-media'])
settings = get_settings()


def _shared_comparison(share_id, version_id, other_id, share_token, db, *, download=False):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    if download and not share.allow_download:
        raise HTTPException(403, 'Downloads are disabled for this share link')
    primary = resolve_horizons_object_share(share, db, version_id=version_id)
    # extra-<id> compares the version with one of its client-visible extras.
    extra_file = comparison_extra_file(db, version_id, other_id)
    if extra_file is not None and not db.get(HorizonShotExtra, extra_file.extra_id).client_visible:
        raise HTTPException(404, 'This version has no file for this extra')
    secondary = resolve_horizons_object_share(share, db, **({'asset_id': extra_file.media_asset_id} if extra_file else {'version_id': other_id}))
    pair = resolve_comparison(db, primary, secondary, share=True, secondary_is_extra=extra_file is not None)
    pair.info['can_export'] = bool(share.allow_download)
    return pair, f'share:{share.id}'


@router.api_route('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/status', methods=['GET', 'POST'])
def shared_comparison_status(share_id: str, version_id: str, other_id: str, request: Request, response: Response,
                             share_token: str | None = None, db: Session = Depends(get_db)):
    pair, _owner = _shared_comparison(share_id, version_id, other_id, share_token, db)
    response.headers['Cache-Control'] = 'private, no-store'
    return comparison_status(db, pair, retry=request.method == 'POST')


@router.api_route('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/file', methods=['GET', 'HEAD'])
def shared_comparison_file(share_id: str, version_id: str, other_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    pair, _owner = _shared_comparison(share_id, version_id, other_id, share_token, db)
    return comparison_file(pair, request=request)


@router.post('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/export', openapi_extra=EXPORT_OPENAPI)
async def shared_comparison_export(share_id: str, version_id: str, other_id: str, request: Request, response: Response,
                             share_token: str | None = None, db: Session = Depends(get_db)):
    pair, owner = await run_in_threadpool(_shared_comparison, share_id, version_id, other_id, share_token, db, download=True)
    response.headers['Cache-Control'] = 'private, no-store'
    data = await read_export_request(request)
    return await run_in_threadpool(start_export, db, pair, owner, data)


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/export/{token}')
@router.delete('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/export/{token}')
def shared_comparison_export_status(share_id: str, version_id: str, other_id: str, token: str, request: Request, response: Response,
                                    share_token: str | None = None, db: Session = Depends(get_db)):
    pair, owner = _shared_comparison(share_id, version_id, other_id, share_token, db, download=True)
    exported = resolve_export(pair, owner, token)
    response.headers['Cache-Control'] = 'private, no-store'
    return cancel_export(exported) if request.method == 'DELETE' else comparison_status(db, exported, start=False)


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/export/{token}/file')
@router.head('/api/projects/shared/{share_id}/shot-versions/{version_id}/comparison/{other_id}/export/{token}/file')
def shared_comparison_export_file(share_id: str, version_id: str, other_id: str, token: str, request: Request,
                                  share_token: str | None = None, db: Session = Depends(get_db)):
    pair, owner = _shared_comparison(share_id, version_id, other_id, share_token, db, download=True)
    return comparison_file(resolve_export(pair, owner, token), filename='comparison.mp4', request=request)



class ZipDownloadRequest(BaseModel):
    paths: List[str]
    filename: Optional[str] = 'download.zip'


def _validate_shared_horizons_object_share(share_id: str, share_token: str | None, db: Session) -> object:
    return validate_share(share_id, None, db, ['project', 'project-file', 'project-folder', 'tracker', 'page'], share_token=share_token, track_access=False)


def _validate_shared_media_share(share_id: str, share_token: str | None, db: Session):
    share = validate_share(
        share_id,
        None,
        db,
        ['file', 'folder', 'project-file', 'project-folder', 'project', 'page'],
        share_token=share_token,
        track_access=False,
    )
    return share


def _shared_auth_query(_share_token: str | None, extra: dict | None = None) -> str:
    return urlencode(dict(extra or {}))


def _build_shared_object_payload(share, db: Session, *, horizons_media_asset_id: str | None = None, horizons_shot_version_id: str | None = None, include_metadata: bool = False):
    return object_payload_tuple(resolve_horizons_object_share(
        share,
        db,
        asset_id=horizons_media_asset_id,
        version_id=horizons_shot_version_id,
        include_metadata=include_metadata,
    ))


def _shared_media_ref(share, path: str, media_asset_id: str | None = None) -> ContentRef:
    return ContentRef(namespace='shared_media', share_id=share.id, project_id=share.project_id, path=path or '', media_asset_id=media_asset_id)


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/file-info')
def get_shared_media_asset_file_info(share_id: str, asset_id: str, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_file_info(lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id, include_metadata=True))


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/file')
def stream_shared_media_asset(share_id: str, asset_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return stream_object_file(
        lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id),
        db,
        not_found_detail='Horizons shared media asset file not found',
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/hls/status')
def hls_status_shared_media_asset(share_id: str, asset_id: str, share_token: str | None = None, db: Session = Depends(get_db), retry: bool = False):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_hls_status(lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id), db, retry=retry)


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/hls/manifest')
def hls_manifest_shared_media_asset(share_id: str, asset_id: str, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    auth_query = _shared_auth_query(share_token)
    return get_object_hls_manifest(
        lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id),
        db,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/media-assets/{asset_id}/hls/asset', auth_query),
    )


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/hls/asset/{asset_path:path}')
def hls_asset_shared_media_asset(share_id: str, asset_id: str, asset_path: str, request: Request, share_token: str | None = None, hls_generation: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    auth_query = _shared_auth_query(share_token)
    return get_object_hls_asset(
        lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id),
        asset_path=asset_path,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/media-assets/{asset_id}/hls/asset', auth_query),
        hls_generation=hls_generation,
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/download')
def download_shared_media_asset(share_id: str, asset_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    if not share.allow_download:
        raise HTTPException(status_code=403, detail='Downloads are disabled for this share link')
    resolved = resolve_horizons_object_share(share, db, asset_id=asset_id)
    full_path = resolved.full_path
    canonical_path = resolved.canonical_path or ''
    return serve_download(
        media_target(full_path, resolved.cache_identity),
        db,
        request=request,
        audit=DownloadAuditSpec({
            'source': 'share',
            'share_id': share.id,
            'project_id': share.project_id,
            'event_type': 'download_file',
            'resource_type': 'media_asset',
            'resource_id': asset_id,
            'resource_name': (full_path.name if full_path else None) or (Path(canonical_path).name if canonical_path else asset_id),
            'filename': full_path.name if full_path else None,
            'paths': [canonical_path],
            'size_bytes': full_path.stat().st_size if full_path and full_path.is_file() else None,
            'metadata': {'share_type': share.share_type},
        }),
        not_found_detail='Horizons shared media asset file not found',
        audit_before_exists=True,
    )


@router.head('/api/projects/shared/{share_id}/media-assets/{asset_id}/thumbnail')
@router.get('/api/projects/shared/{share_id}/media-assets/{asset_id}/thumbnail')
def get_shared_media_asset_thumbnail(share_id: str, asset_id: str, request: Request, share_token: str | None = None, cached_only: bool = False, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_thumbnail(
        lambda: _build_shared_object_payload(share, db, horizons_media_asset_id=asset_id),
        db,
        not_found_detail='Horizons shared media asset file not found',
        queue_missing=not cached_only,
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/file-info')
def get_shared_shot_version_file_info(share_id: str, version_id: str, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_file_info(lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id, include_metadata=True))


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/file')
def stream_shared_shot_version(share_id: str, version_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return stream_object_file(
        lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id),
        db,
        not_found_detail='Horizons shared shot version file not found',
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/hls/status')
def hls_status_shared_shot_version(share_id: str, version_id: str, share_token: str | None = None, db: Session = Depends(get_db), retry: bool = False):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_hls_status(lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id), db, retry=retry)


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/hls/manifest')
def hls_manifest_shared_shot_version(share_id: str, version_id: str, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    auth_query = _shared_auth_query(share_token)
    return get_object_hls_manifest(
        lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id),
        db,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/shot-versions/{version_id}/hls/asset', auth_query),
    )


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/hls/asset/{asset_path:path}')
def hls_asset_shared_shot_version(share_id: str, version_id: str, asset_path: str, request: Request, share_token: str | None = None, hls_generation: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    auth_query = _shared_auth_query(share_token)
    return get_object_hls_asset(
        lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id),
        asset_path=asset_path,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/shot-versions/{version_id}/hls/asset', auth_query),
        hls_generation=hls_generation,
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/download')
def download_shared_shot_version(share_id: str, version_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    if not share.allow_download:
        raise HTTPException(status_code=403, detail='Downloads are disabled for this share link')
    resolved = resolve_horizons_object_share(share, db, version_id=version_id)
    full_path = resolved.full_path
    canonical_path = resolved.canonical_path or ''
    download_name = tracker_version_download_name(db, version_id, full_path)
    return serve_download(
        media_target(full_path, resolved.cache_identity),
        db,
        request=request,
        audit=DownloadAuditSpec({
            'source': 'share',
            'share_id': share.id,
            'project_id': share.project_id,
            'event_type': 'download_file',
            'resource_type': 'shot_version',
            'resource_id': version_id,
            'resource_name': (full_path.name if full_path else None) or (Path(canonical_path).name if canonical_path else version_id),
            'filename': download_name or (full_path.name if full_path else None),
            'paths': [canonical_path],
            'size_bytes': full_path.stat().st_size if full_path and full_path.is_file() else None,
            'metadata': {'share_type': share.share_type},
        }),
        not_found_detail='Horizons shared shot version file not found',
        audit_before_exists=True,
        # Clients get the tracker's name and version, such as glow shot_V8.mov.
        filename=download_name,
    )


@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/scrub')
def get_shared_shot_version_scrub(share_id: str, version_id: str, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_scrub_sprite(
        lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id),
        db,
        request=request,
    )


@router.head('/api/projects/shared/{share_id}/shot-versions/{version_id}/thumbnail')
@router.get('/api/projects/shared/{share_id}/shot-versions/{version_id}/thumbnail')
def get_shared_shot_version_thumbnail(share_id: str, version_id: str, request: Request, share_token: str | None = None, cached_only: bool = False, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    return get_object_thumbnail(
        lambda: _build_shared_object_payload(share, db, horizons_shot_version_id=version_id),
        db,
        not_found_detail='Horizons shared shot version file not found',
        queue_missing=not cached_only,
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/file-info')
def get_shared_file_info(share_id: str, path: str = '', share_token: str | None = None, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    return build_metadata(SharedMediaPolicy(db, share), _shared_media_ref(share, path, media_asset_id or horizons_media_asset_id))


@router.get('/api/projects/shared/{share_id}/file')
def stream_shared_file(share_id: str, request: Request, path: str = '', share_token: str | None = None, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path, media_asset_id or horizons_media_asset_id), purpose='stream')
    return serve_file(media_target_from_resolved(resolved), db, request=request)


@router.get('/api/projects/shared/{share_id}/hls/status')
def hls_status_shared_file(share_id: str, path: str = '', share_token: str | None = None, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, db: Session = Depends(get_db), retry: bool = False):
    share = _validate_shared_media_share(share_id, share_token, db)
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path, media_asset_id or horizons_media_asset_id), purpose='stream')
    return serve_hls_status(media_target_from_resolved(resolved), db, retry=retry)


@router.get('/api/projects/shared/{share_id}/hls/manifest')
def hls_manifest_shared_file(share_id: str, path: str = '', share_token: str | None = None, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    resolved_asset_id = media_asset_id or horizons_media_asset_id
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path, resolved_asset_id), purpose='stream')
    auth_query = _shared_auth_query(share_token, {'path': path, **({'media_asset_id': resolved_asset_id} if resolved_asset_id else {})})
    return serve_hls_manifest(
        media_target_from_resolved(resolved),
        db,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/hls/asset', auth_query),
    )


@router.get('/api/projects/shared/{share_id}/hls/asset/{asset_path:path}')
def hls_asset_shared_file(share_id: str, asset_path: str, request: Request, path: str = '', share_token: str | None = None, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, hls_generation: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    resolved_asset_id = media_asset_id or horizons_media_asset_id
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path, resolved_asset_id), purpose='stream')
    auth_query = _shared_auth_query(share_token, {'path': path, **({'media_asset_id': resolved_asset_id} if resolved_asset_id else {})})
    return serve_hls_asset(
        media_target_from_resolved(resolved),
        asset_path=asset_path,
        build_asset_url=HlsRouteBuilder(f'/api/projects/shared/{share_id}/hls/asset', auth_query),
        hls_generation=hls_generation,
        request=request,
    )


@router.get('/api/projects/shared/{share_id}/download')
def download_shared_file_raw(share_id: str, request: Request, path: str = '', share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    if not share.allow_download:
        raise HTTPException(status_code=403, detail='Downloads are disabled for this share link')
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path), purpose='download')
    full_path = resolved.full_path
    return serve_download(
        media_target_from_resolved(resolved),
        db,
        request=request,
        audit=DownloadAuditSpec({
            'source': 'share',
            'share_id': share.id,
            'project_id': share.project_id,
            'event_type': 'download_file',
            'resource_type': share.share_type or 'shared_file',
            'resource_id': path or share.path,
            'resource_name': full_path.name,
            'filename': full_path.name,
            'paths': [path or share.path or ''],
            'size_bytes': full_path.stat().st_size if full_path.is_file() else None,
            'metadata': {'share_type': share.share_type},
        }),
    )


@router.post('/api/projects/shared/{share_id}/download-zip')
def download_shared_zip(share_id: str, data: ZipDownloadRequest, background_tasks: BackgroundTasks, request: Request, share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    if not share.allow_download:
        raise HTTPException(status_code=403, detail='Downloads are disabled for this share link')
    if not data.paths:
        raise HTTPException(status_code=400, detail='No paths provided')
    if share.project_id:
        if share.share_type == 'project-folder':
            policy = SharedProjectFolderPolicy(db, share)
        elif share.share_type == 'project-file':
            policy = SharedProjectFilePolicy(db, share)
        elif share.share_type == 'page':
            policy = SharedPagePolicy(db, share)
        else:
            policy = SharedProjectPolicy(db, share)
        budget = new_zip_discovery_budget()
        refs = policy.assert_can_zip_roots(data.paths)
        virtual_entries = policy.collect_zip_entries(AuthorizedZipRequest(refs=refs, budget=budget, discovered_identities=set()))
        if not virtual_entries:
            raise HTTPException(status_code=404, detail='No files found')
        requested_paths = [ref.path for ref in refs]
    else:
        budget = new_zip_discovery_budget()
        discovered_identities: set[ZipFileIdentity] = set()
        full_paths: List[Path] = []
        virtual_entries = []
        requested_paths = []
        for candidate in data.paths:
            if share.share_type == 'folder':
                normalized_candidate = require_shared_zip_path(share.path, candidate)
            else:
                normalized_candidate = normalize_virtual_path(candidate or share.path or '', allow_empty=True)
            if share.share_type in {'file'} and share.path:
                shared_file = normalize_virtual_path(share.path, allow_empty=False)
                if normalized_candidate != shared_file:
                    raise HTTPException(status_code=403, detail='Access denied - can only access shared file')
            full_path, _cache_key = resolve_shared_media_target(share, normalized_candidate, db=db)
            requested_paths.append(normalized_candidate)
            full_paths.append(full_path)
        for full_path in full_paths:
            virtual_entries.extend(collect_boundary_zip_entries(
                full_path,
                full_path.name,
                physical_root=settings.MEDIA_ROOT,
                budget=budget,
                discovered_identities=discovered_identities,
            ))
        if not virtual_entries:
            raise HTTPException(status_code=404, detail='No files found')
    filename = data.filename or 'download.zip'
    resource_id = share.path
    if share.share_type in {'project-folder', 'folder'} and len(requested_paths) == 1:
        resource_id = requested_paths[0]
        filename = readable_file_name_part(Path(resource_id).name, 'download')
        if not filename.lower().endswith('.zip'):
            filename += '.zip'
    return serve_zip_entries(
        virtual_entries,
        filename,
        background_tasks,
        db,
        request=request,
        audit=DownloadAuditSpec({
            'source': 'share',
            'share_id': share.id,
            'project_id': share.project_id,
            'event_type': 'download_zip',
            'resource_type': share.share_type or 'shared_zip',
            'resource_id': resource_id,
            'resource_name': filename,
            'filename': filename,
            'paths': requested_paths,
            'metadata': {'file_count': len(virtual_entries)},
        }),
    )


@router.head('/api/projects/shared/{share_id}/thumbnail')
@router.get('/api/projects/shared/{share_id}/thumbnail')
def get_shared_thumbnail(share_id: str, request: Request, path: str = '', share_token: str | None = None, cached_only: bool = False, media_asset_id: str | None = None, horizons_media_asset_id: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    resolved = resolve_content(SharedMediaPolicy(db, share), _shared_media_ref(share, path, media_asset_id or horizons_media_asset_id), purpose='thumbnail')
    if not resolved.full_path or not resolved.full_path.exists():
        raise HTTPException(status_code=404, detail='File not found')
    identity = resolved.cache_identity or str(resolved.full_path)
    return serve_thumbnail(
        media_target_from_resolved(resolved),
        request=request,
        thumb_path=generated_thumbnail_cache_path_for_identity(identity),
        cached_only=cached_only,
    )


@router.api_route('/api/projects/shared/{share_id}/media-assets/{asset_id}/model', methods=['GET', 'POST'])
@router.api_route('/api/projects/shared/{share_id}/shot-versions/{version_id}/model', methods=['GET', 'POST'])
def model_shared_object(share_id: str, request: Request, asset_id: str | None = None, version_id: str | None = None,
                        resource: str = 'manifest', name: str = '', frame: int = 0, generation: str = '',
                        share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_horizons_object_share(share_id, share_token, db)
    target = resolve_horizons_object_share(share, db, asset_id=asset_id, version_id=version_id)
    return serve_model(target.full_path, target.cache_identity, db, resource=resource, name=name, frame=frame,
                       generation=generation, retry=request.method == 'POST', request=request)


@router.api_route('/api/projects/shared/{share_id}/model', methods=['GET', 'POST'])
def model_shared_file(share_id: str, path: str, request: Request, resource: str = 'manifest', name: str = '',
                      frame: int = 0, generation: str = '', share_token: str | None = None, db: Session = Depends(get_db)):
    share = _validate_shared_media_share(share_id, share_token, db)
    full_path, identity = resolve_shared_media_target(share, path, db=db)
    return serve_model(full_path, identity, db, resource=resource, name=name, frame=frame,
                       generation=generation, retry=request.method == 'POST', request=request)
