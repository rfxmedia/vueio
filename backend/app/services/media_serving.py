from __future__ import annotations

import mimetypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.services.hls_streaming import get_hls_asset_response, get_hls_manifest_response, get_hls_status, get_hls_thumbnail_source
from app.services.media import (
    THUMBNAIL_WIDTH,
    build_thumbnail_response,
    cached_file_response,
    cached_image_media_type,
    save_resized_webp_bytes,
    thumbnail_placeholder_response,
)
from app.services.media_resolution import generated_thumbnail_cache_path_for_identity
from app.services.scrub_sprites import scrub_sprite_response
from app.services.streaming import stream_file_response
from app.services.upload_payloads import read_bounded_upload, require_valid_image
from app.services.download_audit import create_download_event
from app.services.zip_utils import build_zip_entries

ResolvedObjectPayload = tuple[Path | None, str, dict[str, Any] | None]
ResolveObjectPayload = Callable[[], ResolvedObjectPayload]
MAX_CUSTOM_THUMBNAIL_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class AuthorizedMediaTarget:
    full_path: Path | None
    cache_identity: str | None
    storage_scope: str | None = None
    project_id: str | None = None
    canonical_path: str | None = None
    media_asset_id: str | None = None
    shot_version_id: str | None = None
    exists: bool = True
    display_name: str | None = None
    metadata_payload: dict[str, Any] | None = None


@dataclass(frozen=True)
class HlsRouteBuilder:
    base_path: str
    query: str = ''

    def __call__(self, asset_path: str) -> str:
        query_part = f'?{self.query}' if self.query else ''
        return f'{self.base_path}/{asset_path}{query_part}'


@dataclass(frozen=True)
class DownloadAuditSpec:
    fields: dict[str, Any]


def media_target(
    full_path: Path | None,
    cache_identity: str | None,
    *,
    storage_scope: str | None = None,
    project_id: str | None = None,
    canonical_path: str | None = None,
    media_asset_id: str | None = None,
    shot_version_id: str | None = None,
    metadata_payload: dict[str, Any] | None = None,
) -> AuthorizedMediaTarget:
    return AuthorizedMediaTarget(
        full_path=full_path,
        cache_identity=cache_identity,
        storage_scope=storage_scope,
        project_id=project_id,
        canonical_path=canonical_path,
        media_asset_id=media_asset_id,
        shot_version_id=shot_version_id,
        exists=bool(full_path and full_path.exists()),
        display_name=full_path.name if full_path else None,
        metadata_payload=metadata_payload,
    )


def media_target_from_resolved(resolved) -> AuthorizedMediaTarget:
    return AuthorizedMediaTarget(
        full_path=resolved.full_path,
        cache_identity=resolved.cache_identity,
        storage_scope=resolved.storage_scope,
        project_id=getattr(resolved.ref, 'project_id', None),
        canonical_path=resolved.canonical_path,
        media_asset_id=resolved.media_asset_id,
        shot_version_id=resolved.shot_version_id,
        exists=resolved.exists,
        display_name=resolved.full_path.name if resolved.full_path else None,
        metadata_payload=resolved.payload,
    )


def serve_file(target: AuthorizedMediaTarget, db: Session, *, request=None, not_found_detail: str = 'File not found', range_header: str | None = None, enable_ranges: bool = False, media_type: str | None = None):
    _require_existing_file(target.full_path, detail=not_found_detail)
    if enable_ranges:
        resolved = media_type or mimetypes.guess_type(target.full_path.name)[0] or 'application/octet-stream'
        return cached_file_response(
            target.full_path,
            request=request,
            media_type=resolved,
            headers={'Accept-Ranges': 'bytes'},
        )
    response = stream_file_response(target.full_path, target.cache_identity or str(target.full_path), db, media_type=media_type, request=request)
    return response


def serve_hls_status(target: AuthorizedMediaTarget, db: Session, *, retry: bool = False):
    return get_hls_status(db, job_key=target.cache_identity or str(target.full_path), input_path=target.full_path, retry=retry)


def serve_hls_manifest(target: AuthorizedMediaTarget, db: Session, *, build_asset_url: Callable[[str], str]):
    return get_hls_manifest_response(
        db,
        job_key=target.cache_identity or str(target.full_path),
        input_path=target.full_path,
        build_asset_url=build_asset_url,
    )


def serve_hls_asset(target: AuthorizedMediaTarget, *, asset_path: str, build_asset_url: Callable[[str], str], hls_generation: str | None = None, request=None):
    return get_hls_asset_response(
        job_key=target.cache_identity or str(target.full_path),
        asset_path=asset_path,
        build_asset_url=build_asset_url,
        hls_generation=hls_generation,
        request=request,
    )


def serve_thumbnail(
    target: AuthorizedMediaTarget,
    *,
    request=None,
    thumb_path: Path | None = None,
    cached_only: bool = False,
    purge_empty_cache: bool = False,
    preferred_video_source: Path | None = None,
    thumbnail_width: int = THUMBNAIL_WIDTH,
    not_found_detail: str = 'File not found',
    placeholder_on_missing: bool = False,
    allow_cached_without_source: bool = False,
):
    identity = target.cache_identity or str(target.full_path)
    resolved_thumb_path = thumb_path or generated_thumbnail_cache_path_for_identity(identity)
    has_cached_thumb = False
    try:
        has_cached_thumb = resolved_thumb_path.exists() and resolved_thumb_path.stat().st_size > 0
    except OSError:
        has_cached_thumb = False

    if not target.full_path or not target.full_path.exists():
        if allow_cached_without_source and has_cached_thumb:
            return cached_file_response(
                resolved_thumb_path,
                request=request,
                media_type=cached_image_media_type(resolved_thumb_path),
                headers={'Cache-Control': 'private, max-age=31536000, immutable'},
            )
        if placeholder_on_missing:
            return thumbnail_placeholder_response()
        raise HTTPException(status_code=404, detail=not_found_detail)

    preferred_source = preferred_video_source
    if preferred_source is None and not has_cached_thumb and target.cache_identity:
        preferred_source = get_hls_thumbnail_source(target.cache_identity)

    return build_thumbnail_response(
        target.full_path,
        resolved_thumb_path,
        request=request,
        purge_empty_cache=purge_empty_cache,
        preferred_video_source=preferred_source,
        queue_missing=not cached_only,
        thumbnail_width=thumbnail_width,
    )


def serve_download(
    target: AuthorizedMediaTarget,
    db: Session,
    *,
    request,
    audit: DownloadAuditSpec,
    filename: str | None = None,
    not_found_detail: str = 'File not found',
    audit_before_exists: bool = False,
):
    if audit_before_exists:
        create_download_event(db, request=request, **audit.fields)
        _require_existing_file(target.full_path, detail=not_found_detail)
    else:
        _require_existing_file(target.full_path, detail=not_found_detail)
        create_download_event(db, request=request, **audit.fields)
    return FileResponse(
        target.full_path,
        media_type='application/octet-stream',
        filename=filename or target.full_path.name,
    )


def serve_zip_entries(entries, filename: str, background_tasks, db: Session, *, request, audit: DownloadAuditSpec):
    create_download_event(db, request=request, **audit.fields)
    return build_zip_entries(entries, filename, background_tasks)


def get_object_file_info(resolve_payload: ResolveObjectPayload):
    _full_path, _cache_key, payload = resolve_payload()
    return payload


def stream_object_file(resolve_payload: ResolveObjectPayload, db: Session, *, not_found_detail: str, request=None):
    full_path, cache_key, _payload = resolve_payload()
    _require_existing_file(full_path, detail=not_found_detail)
    return stream_file_response(full_path, cache_key, db, request=request)


def get_object_hls_status(resolve_payload: ResolveObjectPayload, db: Session, *, retry: bool = False):
    full_path, cache_key, _payload = resolve_payload()
    return get_hls_status(db, job_key=cache_key, input_path=full_path, retry=retry)


def get_object_hls_manifest(resolve_payload: ResolveObjectPayload, db: Session, *, build_asset_url: Callable[[str], str]):
    full_path, cache_key, _payload = resolve_payload()
    return get_hls_manifest_response(
        db,
        job_key=cache_key,
        input_path=full_path,
        build_asset_url=build_asset_url,
    )


def get_object_hls_asset(resolve_payload: ResolveObjectPayload, *, asset_path: str, build_asset_url: Callable[[str], str], hls_generation: str | None = None, request=None):
    _full_path, cache_key, _payload = resolve_payload()
    return get_hls_asset_response(
        job_key=cache_key,
        asset_path=asset_path,
        build_asset_url=build_asset_url,
        hls_generation=hls_generation,
        request=request,
    )


def get_object_scrub_sprite(resolve_payload: ResolveObjectPayload, db: Session, *, request=None):
    full_path, cache_key, _payload = resolve_payload()
    db.close()
    return scrub_sprite_response(full_path, cache_key, request=request)


def get_object_thumbnail(resolve_payload: ResolveObjectPayload, db: Session, *, not_found_detail: str, queue_missing: bool = True, request=None):
    full_path, cache_key, _payload = resolve_payload()
    db.close()
    return serve_thumbnail(
        media_target(full_path, cache_key),
        request=request,
        cached_only=not queue_missing,
        not_found_detail=not_found_detail,
        placeholder_on_missing=True,
        allow_cached_without_source=True,
    )


async def set_object_thumbnail(resolve_payload: ResolveObjectPayload, *, file, not_found_detail: str):
    def _resolve():
        full_path, cache_key, _payload = resolve_payload()
        require_thumbnail_target(full_path, cache_key, not_found_detail=not_found_detail)
        return cache_key

    cache_key = await run_in_threadpool(_resolve)
    contents = await read_bounded_upload(
        file,
        max_bytes=MAX_CUSTOM_THUMBNAIL_BYTES,
        empty_detail='Thumbnail image is empty',
        too_large_detail='Thumbnail image is too large',
    )
    return await run_in_threadpool(save_object_thumbnail, cache_key, contents)


def require_thumbnail_target(full_path: Path | None, cache_key: str | None, *, not_found_detail: str) -> None:
    _require_existing_file(full_path, detail=not_found_detail)
    if not cache_key:
        raise HTTPException(status_code=409, detail='Thumbnail target is missing a cache identity')


def save_object_thumbnail(cache_key: str, contents: bytes) -> dict:
    """Store an image as the custom thumbnail of a media object."""
    require_valid_image(contents, detail='Thumbnail image is invalid')
    thumb_path = generated_thumbnail_cache_path_for_identity(cache_key)
    save_resized_webp_bytes(contents, thumb_path, max_width=THUMBNAIL_WIDTH, quality=82, flatten_alpha=True)
    return {
        'status': 'success',
        'thumbnail_url_cache_bust': int(time.time() * 1000),
    }


def _require_existing_file(full_path: Path | None, *, detail: str):
    if not full_path or not full_path.exists():
        raise HTTPException(status_code=404, detail=detail)
