"""Account-private reviews. Project association is a label, never an access grant."""
from __future__ import annotations

import hashlib
from pathlib import Path
import time
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MediaAsset, Review, ReviewNote, ReviewVersion
from app.services.file_access import require_user_file_browser_read_access
from app.services.horizons.media import can_access_horizon_media_asset_id
from app.services.horizons.projects import require_horizon_project_access
from app.services.media import MODEL_EXTENSIONS, get_safe_path, is_image, is_video
from app.services.media_assets import (
    GLOBAL_MEDIA_PROJECT_ID, batch_existing_media_assets, media_asset_matches_stat, register_media_asset,
)
from app.services.media_resolution import resolve_media_asset_path, source_signature
from app.services.media_serving import media_target
from app.services.upload_links import request_origin

INACTIVE_SECONDS = 30 * 86400
settings = get_settings()


class ReviewFile(BaseModel, extra='forbid'):
    path: str | None = Field(None, max_length=2048, description='File Browser path relative to Storage. Use this or media_asset_id.')
    media_asset_id: str | None = Field(None, max_length=100, description='Existing Vue.io file, including a project asset.')
    item_id: str | None = Field(None, max_length=64, description='For a revision, the existing item from review_get. Omit for a new item.')
    name: str | None = Field(None, max_length=240, description='Display name. Defaults to the file name.')


class ReviewSubmission(BaseModel, extra='forbid'):
    files: list[ReviewFile] = Field(min_length=1, max_length=10000)


class ReviewCreate(ReviewSubmission):
    title: str = Field(min_length=1, max_length=160)
    project_id: str | None = Field(None, max_length=128, description='Only when the work clearly belongs to this project. Omit when unsure.')


def owner_id(user: dict) -> str:
    # A deleted username can be reused. Its new account must not inherit reviews.
    return hashlib.sha256(f"{user['id']}:{user.get('created_at')}".encode()).hexdigest()


def owned(db, review_id, user):
    review = db.get(Review, review_id)
    if not review or review.owner != owner_id(user):
        raise HTTPException(404, 'Review not found.')
    return review


def check_access(db, asset, identity, projects=None):
    user, mode = identity
    if not asset:
        raise HTTPException(404, 'File not found.')
    if asset.project_id == GLOBAL_MEDIA_PROJECT_ID:
        if asset.storage_scope != 'media_root':
            raise HTTPException(404, 'File not found.')
        require_user_file_browser_read_access(user, asset.file_path)
    else:
        # One permission lookup per project in this request. Restricted artists
        # still need a separate check for every source.
        if projects is None:
            projects = {}
        if asset.project_id not in projects:
            projects[asset.project_id] = require_horizon_project_access(db, asset.project_id, user, mode)
        _, role = projects[asset.project_id]
        if not can_access_horizon_media_asset_id(db, asset.project_id, asset.id, user=user, access_role=role):
            raise HTTPException(404, 'File not found.')


def storage_path(path):
    parts = path.split('/')
    if (path != path.strip() or '\\' in path or '\x00' in path or
            any(not part or part.startswith('.') or part in settings.hidden_storage_folders for part in parts)):
        raise HTTPException(400, 'Use a relative File Browser path.')
    full_path = get_safe_path(path)
    if full_path != settings.MEDIA_ROOT.resolve() / path:
        raise HTTPException(403, 'Choose a file without symbolic links.')
    return full_path


def current_source(db, asset):
    # Resolving with validation can retire an asset and commit the transaction.
    # Check availability without writing during a submission or a list request.
    if asset.storage_scope == 'media_root':
        storage_path(asset.file_path)
    path, key, _ = resolve_media_asset_path(asset, db=db, validate_source=False)
    try:
        if path and path.is_file() and asset.source_signature == source_signature(path):
            return media_target(path, key, media_asset_id=asset.id)
    except OSError:
        pass
    return None


def source(db, asset, identity, projects=None):
    check_access(db, asset, identity, projects)
    target = current_source(db, asset)
    if not target:
        raise HTTPException(410, 'This version is offline or its source changed.')
    return target


def version_for(db, review, version_id):
    version = db.get(ReviewVersion, version_id)
    if not version or version.review_id != review.id:
        raise HTTPException(404, 'Version not found.')
    return version


def review_info(request, review, number=None):
    url = request_origin(request) + '/reviews/' + review.id
    return dict(id=review.id, title=review.title, project_id=review.project_id, latest_round=review.latest_round,
                updated_at=review.updated_at, archived=review.archived or review.updated_at < time.time() - INACTIVE_SECONDS,
                url=f'{url}/{number}' if number else url)


def submit(db: Session, request, identity, files, review):
    for entry in files:
        if bool(entry.path) == bool(entry.media_asset_id):
            raise HTTPException(400, 'Specify a file path or a media asset ID.')
        if entry.path:
            require_user_file_browser_read_access(identity[0], entry.path)
    existing = batch_existing_media_assets(db, None, 'media_root', (f.path for f in files if f.path))
    asset_ids = {f.media_asset_id for f in files if f.media_asset_id}
    assets = {a.id: a for a in db.query(MediaAsset).filter(MediaAsset.id.in_(asset_ids))} if asset_ids else {}
    now = time.time()
    number = review.latest_round + 1
    # Reserve one round atomically. Never merge concurrent submissions.
    if number == 1:
        review.latest_round = number
        review.updated_at = now
        db.add(review)
        db.flush()
    else:
        changed = db.execute(update(Review).where(
            Review.id == review.id, Review.latest_round == number - 1
        ).values(latest_round=number, updated_at=now, archived=False))
        if not changed.rowcount:
            raise HTTPException(409, 'This review changed. Check the latest round and try again.')

    ids = [f.item_id for f in files if f.item_id is not None]
    previous = dict(db.query(ReviewVersion.item_id, func.max(ReviewVersion.number)).filter(
        ReviewVersion.review_id == review.id, ReviewVersion.item_id.in_(ids)
    ).group_by(ReviewVersion.item_id).all()) if ids else {}
    if len(previous) != len(ids):
        raise HTTPException(400, 'Use each existing item in this review only once per round.')
    versions = []
    projects = {}
    for position, entry in enumerate(files):
        if entry.path:
            path = storage_path(entry.path)
            if not path.is_file():
                raise HTTPException(404, f'File {position + 1} is unavailable.')
            asset = existing.get(entry.path)
            if not media_asset_matches_stat(asset, path.stat()):
                asset = register_media_asset(db, None, entry.path, 'media_root', commit=False)
                existing[entry.path] = asset
            if not asset:
                raise HTTPException(404, f'File {position + 1} is unavailable.')
        else:
            asset = assets.get(entry.media_asset_id)
            source(db, asset, identity, projects)
        versions.append(ReviewVersion(
            id=uuid4().hex, review_id=review.id, round_number=number, position=position,
            item_id=entry.item_id or uuid4().hex, number=previous.get(entry.item_id, 0) + 1,
            name=(entry.name or '').strip() or Path(asset.file_path).name,
            media_asset_id=asset.id, created_at=now,
        ))
    db.add_all(versions)
    db.commit()
    return {**review_info(request, review, number), 'round_number': number, 'count': len(versions),
            'items': [dict(item_id=v.item_id, version_id=v.id, number=v.number) for v in versions[:100]],
            'next_offset': 100 if len(versions) > 100 else None}


def selection(db, review, round_number):
    q = db.query(ReviewVersion).filter_by(review_id=review.id)
    if round_number is not None:
        if not 1 <= round_number <= review.latest_round:
            raise HTTPException(404, 'Round not found.')
        return q.filter_by(round_number=round_number).order_by(ReviewVersion.position)
    latest = q.with_entities(ReviewVersion.item_id.label('item'), func.max(ReviewVersion.number).label('num')).group_by(ReviewVersion.item_id).subquery()
    return q.join(latest, (ReviewVersion.item_id == latest.c.item) & (ReviewVersion.number == latest.c.num)).order_by(
        ReviewVersion.round_number, ReviewVersion.position)


def describe_versions(db, identity, versions):
    ids = [v.id for v in versions]
    counts = dict(db.query(ReviewNote.version_id, func.count()).filter(ReviewNote.version_id.in_(ids)).group_by(ReviewNote.version_id).all())
    assets = {a.id: a for a in db.query(MediaAsset).filter(MediaAsset.id.in_([v.media_asset_id for v in versions]))}
    result = []
    projects = {}
    for v in versions:
        data = dict(id=v.id, item_id=v.item_id, name=v.name, number=v.number, round_number=v.round_number,
                    created_at=v.created_at, comment_count=counts.get(v.id, 0), exists=False)
        result.append(data)
        asset = assets.get(v.media_asset_id)
        try:
            check_access(db, asset, identity, projects)
            available = current_source(db, asset) is not None
        except HTTPException as exc:
            if exc.status_code not in (400, 403, 404, 409, 410):
                raise
            continue
        path = Path(asset.file_path)
        ext = path.suffix.lower()
        data.update(path=asset.file_path, media_asset_id=asset.id, exists=available,
                    source_project_id=None if asset.project_id == GLOBAL_MEDIA_PROJECT_ID else asset.project_id,
                    extension=ext.lstrip('.'), is_video=is_video(path), is_image=is_image(path),
                    is_pdf=ext == '.pdf', is_model=ext in MODEL_EXTENSIONS, size=asset.file_size)
    return result
