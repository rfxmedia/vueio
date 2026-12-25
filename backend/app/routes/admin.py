from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Cookie, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import get_db
from app.models import HorizonProject, HorizonShot, MediaAsset, ShareLink, TranscodeJob
from app.services.agent_keys import (
    create_agent_key,
    delete_agent_key,
    list_agent_keys,
    reissue_agent_key,
    revoke_agent_key,
    serialize_agent_key,
    update_agent_key,
)
from app.services.auth import load_users, require_admin, require_signed_in_user
from app.services.user_access import is_admin_user
from app.services.download_audit import list_download_events
from app.services.horizons_fresh import get_horizon_project
from app.services.host_updates import get_host_update_status, require_host_admin, require_host_origin, start_host_update, switch_host_channel
from app.services.media import VIDEO_EXTENSIONS, get_safe_path
from app.services.media_pipeline import trigger_auto_hls_package
from app.services.media_processing import processing_status, save_preferences, verify_hardware
from app.services.release_updates import ALPHA_TAG, get_update_status
from app.services.app_identity import (
    build_team_logo_response,
    clear_team_logo,
    get_app_identity_record,
    save_app_identity,
    serialize_app_identity,
    set_team_logo,
    store_team_logo_source,
    store_team_logo_upload,
)
from app.services.share_management import apply_share_management_update, serialize_share_for_management
from app.services.streaming import clear_transcode_cache
from app.services.trackers import queue_thumbnail_warmup_for_paths
from app.services.theme import get_app_theme_record, reset_app_theme, save_app_theme, serialize_app_theme

router = APIRouter(tags=['admin'])
settings = get_settings()


class ShareUpdate(BaseModel):
    expires_at: Optional[float] = Field(None, description='Expiry as Unix time in seconds. 0 removes the expiry.')
    password: Optional[str] = Field(None, description='New share password. An empty string removes the password.')
    is_active: Optional[bool] = Field(None, description='False turns the link off without deleting it.')
    allow_download: Optional[bool] = None
    allow_upload: Optional[bool] = None


class AgentKeyCreate(BaseModel):
    name: Optional[str] = None
    user_id: Optional[str] = None


class AgentKeyUpdate(BaseModel):
    name: Optional[str] = None
    user_id: Optional[str] = None
    is_active: Optional[bool] = None


class ThemeUpdate(BaseModel):
    colors: dict[str, str] = Field(
        description=(
            'CSS variable name to hex color (#rgb or #rrggbb). Allowed keys: '
            '--v-bg-base, --v-surface-panel, --v-surface-inline, --v-text, '
            '--v-text-secondary, --v-accent, --v-danger, --v-warning, --v-info. '
            'Other keys and bad colors are ignored.'
        ),
    )


class AppIdentityUpdate(BaseModel):
    team_name: Optional[str] = Field(None, description="Up to 120 characters. A blank name resets it to 'Vue'.")
    website_url: Optional[str] = Field(None, description='An http or https URL. An empty string removes it.')


class IdentityLogoSourceRequest(BaseModel):
    source_path: str = Field(description='Image file path, relative to the media root (the File Browser root).')


class InstallUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: str = Field(strict=True, max_length=100, pattern=ALPHA_TAG.pattern)


class SwitchChannelRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    channel: Literal['stable', 'nightly']


class MediaProcessingRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['cpu', 'gpu'] | None = None
    device: str = Field(default='', max_length=80)
    auto_cleanup_previews: bool | None = Field(default=None, strict=True)


@router.get('/api/admin/media-processing')
def get_media_processing(vueio_session: str | None = Cookie(None)):
    require_host_admin(vueio_session)
    return processing_status()


@router.post('/api/admin/media-processing/check')
def check_media_processing(request: Request, vueio_session: str | None = Cookie(None)):
    require_host_admin(vueio_session)
    require_host_origin(request)
    return verify_hardware(background=True)


@router.put('/api/admin/media-processing')
def set_media_processing(data: MediaProcessingRequest, request: Request, vueio_session: str | None = Cookie(None)):
    require_host_admin(vueio_session)
    require_host_origin(request)
    return save_preferences(data.mode, data.device, auto_cleanup_previews=data.auto_cleanup_previews)


def _require_admin_session(vueio_session: str | None) -> dict:
    return require_admin(vueio_session)


def _require_admin_person(vueio_session: str | None) -> dict:
    """Agent keys are credentials; only a signed-in admin manages them."""
    user = require_signed_in_user(vueio_session)
    if not is_admin_user(user):
        raise HTTPException(status_code=403, detail='Admin access required')
    return user


@router.get('/api/identity', summary='Get team identity')
def get_identity(db: Session = Depends(get_db)):
    """Return the team name, website URL and logo URL that the app shows."""
    return serialize_app_identity(get_app_identity_record(db))


@router.get('/api/identity/logo', summary='Get team logo')
def get_identity_logo(db: Session = Depends(get_db)):
    """Return the team logo image file. Returns 404 when no logo is set."""
    record = get_app_identity_record(db)
    return build_team_logo_response(record.logo_upload_name)


@router.get('/api/theme', summary='Get app theme')
def get_theme(db: Session = Depends(get_db)):
    """Return the app color theme as CSS variable names and hex colors.

    Colors that an admin did not set have their default value.
    """
    return serialize_app_theme(get_app_theme_record(db))


@router.put('/api/admin/identity', summary='Update team identity')
def update_identity(data: AppIdentityUpdate, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Change the team name or website that the app shows.

    Fields that you leave out keep their value.
    """
    user = _require_admin_session(vueio_session)
    record = save_app_identity(
        db,
        team_name=data.team_name,
        website_url=data.website_url,
        updated_by=user.get('id') or user.get('username'),
    )
    return serialize_app_identity(record)


@router.post('/api/admin/identity/logo', summary='Upload a team logo')
async def upload_identity_logo(file: UploadFile = File(...), vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Upload an image file as the team logo.

    The image must be 2 MiB or smaller. It replaces the old logo, and the server
    deletes the old logo file.
    """
    user = await run_in_threadpool(_require_admin_session, vueio_session)
    upload_name = await store_team_logo_upload(file)

    def _save_logo():
        record = set_team_logo(db, upload_name, updated_by=user.get('id') or user.get('username'))
        return serialize_app_identity(record)

    return await run_in_threadpool(_save_logo)


@router.post('/api/admin/identity/logo/select', summary='Set team logo from storage')
def select_identity_logo(data: IdentityLogoSourceRequest, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Use an image file from storage as the team logo.

    The server copies the file. It replaces the old logo, and the server deletes
    the old logo file.
    """
    user = _require_admin_session(vueio_session)
    upload_name = store_team_logo_source(get_safe_path(data.source_path))
    record = set_team_logo(db, upload_name, updated_by=user.get('id') or user.get('username'))
    return serialize_app_identity(record)


@router.delete('/api/admin/identity/logo', summary='Remove the team logo')
def delete_identity_logo(vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Remove the team logo.

    The server deletes the logo file. This is permanent.
    """
    user = _require_admin_session(vueio_session)
    record = clear_team_logo(db, updated_by=user.get('id') or user.get('username'))
    return serialize_app_identity(record)


@router.get('/api/admin/shares', summary='List all share links')
def list_all_shares(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    vueio_session: str | None = Cookie(None),
    db: Session = Depends(get_db),
):
    """List every share link in the workspace, newest first.

    `limit` is 1 to 500. Use `offset` to page. `total` is the number of all
    share links. Each share has its target, expiry, password flag, permissions
    and access count. Use its `id` with the share update and delete routes.
    """
    _require_admin_session(vueio_session)

    total = db.query(ShareLink).count()
    shares = db.query(ShareLink).order_by(ShareLink.created_at.desc()).offset(offset).limit(limit).all()
    project_cache = {}

    result = [serialize_share_for_management(share, db, project_cache) for share in shares]
    return {'shares': result, 'total': total, 'limit': limit, 'offset': offset}


@router.get('/api/admin/download-events', summary='List download events')
def get_admin_download_events(
    limit: int = 100,
    project_id: str | None = None,
    share_id: str | None = None,
    vueio_session: str | None = Cookie(None),
    db: Session = Depends(get_db),
):
    """List the download history, newest first.

    `limit` is 1 to 500. Use `project_id` or `share_id` to see only the
    downloads of one project or one share link. Each event has the person,
    source, resource, file name, size and status.
    """
    _require_admin_session(vueio_session)
    return list_download_events(db, limit=limit, project_id=project_id, share_id=share_id)


@router.put('/api/admin/shares/{share_id}', summary='Update a share link')
def update_share(share_id: str, data: ShareUpdate, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Change the expiry, password, active state or permissions of a share link.

    Fields that you leave out keep their value. On a file request share, upload
    stays on and download stays off.
    """
    _require_admin_session(vueio_session)

    share = db.query(ShareLink).filter(ShareLink.id == share_id).first()
    if not share:
        raise HTTPException(status_code=404, detail='Share not found')

    apply_share_management_update(
        share,
        expires_at=data.expires_at,
        password=data.password,
        is_active=data.is_active,
        allow_download=data.allow_download,
        allow_upload=data.allow_upload,
    )

    db.commit()
    return {'status': 'updated'}


@router.delete('/api/admin/shares/{share_id}', summary='Delete a share link')
def delete_share(share_id: str, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Delete a share link. The link stops working. This is permanent."""
    _require_admin_session(vueio_session)

    share = db.query(ShareLink).filter(ShareLink.id == share_id).first()
    if not share:
        raise HTTPException(status_code=404, detail='Share not found')

    db.delete(share)
    db.commit()
    return {'status': 'deleted'}


@router.get('/api/admin/agent-keys')
def get_admin_agent_keys(vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_person(vueio_session)
    users = load_users()
    return {
        'keys': [
            {
                **serialize_agent_key(record),
                'user_display_name': (users.get(record.user_id) or {}).get('display_name') or record.user_id,
            }
            for record in list_agent_keys(db)
        ],
    }


@router.post('/api/admin/agent-keys')
def post_admin_agent_key(data: AgentKeyCreate, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    user = _require_admin_person(vueio_session)
    users = load_users()
    if data.user_id is not None and data.user_id not in users:
        raise HTTPException(status_code=400, detail='Agent key user not found')
    record, token = create_agent_key(db, name=data.name, user_id=data.user_id, created_by=user['id'])
    return {
        'key': {
            **serialize_agent_key(record),
            'user_display_name': (users.get(record.user_id) or {}).get('display_name') or record.user_id,
        },
        'token': token,
    }


@router.put('/api/admin/agent-keys/{key_id}')
def put_admin_agent_key(key_id: str, data: AgentKeyUpdate, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_person(vueio_session)
    users = load_users()
    if data.user_id is not None and data.user_id not in users:
        raise HTTPException(status_code=400, detail='Agent key user not found')
    record = update_agent_key(db, key_id, name=data.name, user_id=data.user_id, is_active=data.is_active)
    return {
        'key': {
            **serialize_agent_key(record),
            'user_display_name': (users.get(record.user_id) or {}).get('display_name') or record.user_id,
        }
    }


@router.post('/api/admin/agent-keys/{key_id}/reissue')
def post_admin_agent_key_reissue(key_id: str, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_person(vueio_session)
    users = load_users()
    record, token = reissue_agent_key(db, key_id)
    return {
        'key': {
            **serialize_agent_key(record),
            'user_display_name': (users.get(record.user_id) or {}).get('display_name') or record.user_id,
        },
        'token': token,
    }


@router.post('/api/admin/agent-keys/{key_id}/revoke')
def post_admin_agent_key_revoke(key_id: str, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_person(vueio_session)
    users = load_users()
    record = revoke_agent_key(db, key_id)
    return {
        'key': {
            **serialize_agent_key(record),
            'user_display_name': (users.get(record.user_id) or {}).get('display_name') or record.user_id,
        }
    }


@router.delete('/api/admin/agent-keys/{key_id}')
def delete_admin_agent_key(key_id: str, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_person(vueio_session)
    delete_agent_key(db, key_id)
    return {'status': 'deleted', 'id': key_id}


@router.get('/api/admin/update-status')
def update_status(refresh: bool = False, vueio_session: str | None = Cookie(None)):
    _require_admin_session(vueio_session)
    return get_update_status(force_refresh=refresh)


@router.get('/api/admin/update-progress')
def update_progress(response: Response, vueio_session: str | None = Cookie(None)):
    require_host_admin(vueio_session)
    response.headers['Cache-Control'] = 'no-store'
    return get_host_update_status()


@router.post('/api/admin/update', status_code=202)
def install_update(
    data: InstallUpdateRequest,
    request: Request,
    response: Response,
    vueio_session: str | None = Cookie(None),
):
    require_host_admin(vueio_session)
    require_host_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    return start_host_update(data.version)


@router.post('/api/admin/update-channel', status_code=202)
def switch_update_channel(
    data: SwitchChannelRequest,
    request: Request,
    response: Response,
    vueio_session: str | None = Cookie(None),
):
    require_host_admin(vueio_session)
    require_host_origin(request)
    response.headers['Cache-Control'] = 'no-store'
    return switch_host_channel(data.channel)


@router.delete('/api/admin/transcodes')
def reset_transcodes(vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    _require_admin_session(vueio_session)
    return clear_transcode_cache(db)


@router.post('/api/admin/projects/{project_id}/media-warmup', summary='Prepare project review media')
def warm_project_review_media(project_id: str, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Prepare streaming video and thumbnails for each shot's latest version.

    Only video files are prepared. The work runs in the background. The result
    gives the number of latest-version files, of videos sent to streaming
    preparation, and of thumbnails queued.
    """
    _require_admin_session(vueio_session)
    get_horizon_project(db, project_id)

    asset_ids = sorted({
        asset_id
        for asset_id, in (
            db.query(HorizonShot.latest_media_asset_id)
            .filter(HorizonShot.project_id == project_id)
            .filter(HorizonShot.latest_media_asset_id.isnot(None))
            .all()
        )
        if asset_id
    })
    if not asset_ids:
        return {'status': 'queued', 'assets': 0, 'hls': 0, 'thumbnails': 0}

    assets = db.query(MediaAsset).filter(MediaAsset.id.in_(asset_ids)).all()
    hls_count = 0
    thumbnail_count = 0
    for asset in assets:
        if Path(asset.file_path).suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        trigger_auto_hls_package(asset.file_path, db, project_id=project_id, storage_scope=asset.storage_scope)
        hls_count += 1
        thumbnail_count += queue_thumbnail_warmup_for_paths(
            [asset.file_path],
            db=db,
            project_id=project_id,
            storage_scope=asset.storage_scope,
        )

    return {'status': 'queued', 'assets': len(assets), 'hls': hls_count, 'thumbnails': thumbnail_count}


@router.put('/api/admin/theme', summary='Set the app theme')
def put_admin_theme(data: ThemeUpdate, vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Set the app color theme for everyone.

    This replaces the whole saved theme. Colors that you leave out go back to
    their default value.
    """
    user = _require_admin_session(vueio_session)
    record = save_app_theme(db, data.colors, updated_by=user['id'])
    return serialize_app_theme(record)


@router.delete('/api/admin/theme', summary='Reset the app theme')
def delete_admin_theme(vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Reset the app color theme to the default colors for everyone."""
    user = _require_admin_session(vueio_session)
    record = reset_app_theme(db, updated_by=user['id'])
    return serialize_app_theme(record)


@router.get('/api/admin/diagnostics', summary='Read system, storage and media diagnostics')
def get_admin_diagnostics(vueio_session: str | None = Cookie(None), db: Session = Depends(get_db)):
    """Return read-only operational diagnostics for storage, media processing, transcodes and offline projects.

    Exposes no credentials or host filesystem paths. Administrators only.
    """
    import os
    from sqlalchemy import func, text
    from app.routes.health import BOOT_ID
    from app.routes.project_storage import _root_payload
    from app.services.network_paths import network_paths_by_root
    from app.services.projects import configured_project_storage_catalog

    _require_admin_session(vueio_session)
    try:
        db.execute(text('SELECT 1'))
        database_ok = True
    except Exception:
        database_ok = False
    data_dir_writable = settings.DATA_DIR.is_dir() and os.access(settings.DATA_DIR, os.R_OK | os.W_OK)

    catalog = configured_project_storage_catalog()
    network_paths = network_paths_by_root(db)
    storage_roots = [_root_payload(name, item, network_paths.get(name)) for name, item in catalog.items()]
    root_available = {item['id']: item['available'] for item in storage_roots}

    proc = processing_status()
    media_processing = {
        'mode': proc.get('mode'),
        'device': proc.get('device'),
        'auto_cleanup_previews': proc.get('auto_cleanup_previews'),
        'checking': proc.get('checking'),
        'checked_at': proc.get('checked_at'),
        'check_error': proc.get('check_error'),
        'device_count': len(proc.get('devices') or []),
        'recent_activity_count': len(proc.get('activity') or []),
    }

    transcode_counts = {
        status or 'unknown': int(count)
        for status, count in db.query(TranscodeJob.status, func.count(TranscodeJob.id)).group_by(TranscodeJob.status).all()
    }

    unavailable_by_project = {
        pid: int(count)
        for pid, count in (
            db.query(MediaAsset.project_id, func.count(MediaAsset.id))
            .filter(MediaAsset.unavailable_at.isnot(None))
            .group_by(MediaAsset.project_id)
            .all()
        )
    }
    projects = db.query(HorizonProject).order_by(HorizonProject.title.asc()).all()
    offline_projects = []
    for proj in projects:
        root_key = (proj.storage_root or 'data').strip().lower()
        root_ok = True if root_key == 'data' else root_available.get(root_key, False)
        unavail = unavailable_by_project.get(proj.id, 0)
        if not root_ok or unavail > 0:
            offline_projects.append({
                'id': proj.id,
                'title': proj.title,
                'storage_root': root_key,
                'storage_path': proj.storage_path,
                'storage_available': root_ok,
                'unavailable_asset_count': unavail,
            })

    return {
        'version': settings.VUEIO_VERSION,
        'boot_id': BOOT_ID,
        'database_ok': database_ok,
        'data_dir_writable': data_dir_writable,
        'storage_roots': storage_roots,
        'media_processing': media_processing,
        'transcodes': transcode_counts,
        'project_count': len(projects),
        'offline_project_count': len(offline_projects),
        'offline_projects': offline_projects[:50],
    }
