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
    GLOBAL_MEDIA_PROJECT_ID, batch_existing_media_assets, file_matches_content_identity, media_asset_matches_stat,
    register_media_asset,
)
from app.services.media_resolution import (
    resolve_media_target, source_signature_from_stat, stored_media_asset_cache_identity,
)
from app.services.media_serving import media_target
from app.services.project_access import verify_path_in_project
from app.services.projects import resolve_project_root
from app.services.upload_links import request_origin

INACTIVE_SECONDS = 30 * 86400
settings = get_settings()


class ReviewFile(BaseModel, extra='forbid'):
    path: str | None = Field(None, max_length=2048, description='File Browser path relative to Storage. Use path, project_path or media_asset_id.')
    project_path: str | None = Field(None, max_length=2048, description='Project-relative file path when project_id is set.')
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


def project_file_path(project, rel_path: str) -> tuple[str, Path]:
    normalized = str(rel_path or '').strip().strip('/')
    parts = normalized.split('/') if normalized else []
    if (not normalized or rel_path != rel_path.strip() or '\\' in rel_path or '\x00' in rel_path
            or any(not part or part in {'.', '..'} or part.startswith('.') for part in parts)):
        raise HTTPException(400, 'Use a relative project file path.')
    root = resolve_project_root(project).resolve()
    full_path = root / normalized
    verify_path_in_project(full_path, root)
    if full_path.resolve() != root / normalized:
        raise HTTPException(403, 'Choose a file without symbolic links.')
    return normalized, full_path


def _heal_asset_signature(db: Session, asset: MediaAsset, stat, current_sig: str) -> None:
    """Refresh volatile SMB/mount stat fields after verifying exact content identity."""
    changed = False
    if asset.source_signature != current_sig or asset.modified_at != stat.st_mtime or asset.file_size != stat.st_size:
        asset.source_signature = current_sig
        asset.file_size = stat.st_size
        asset.modified_at = stat.st_mtime
        changed = True
    if asset.unavailable_at is not None:
        conflict = db.query(MediaAsset.id).filter(
            MediaAsset.project_id == asset.project_id,
            MediaAsset.storage_scope == asset.storage_scope,
            MediaAsset.file_path == asset.file_path,
            MediaAsset.unavailable_at.is_(None),
            MediaAsset.id != asset.id,
        ).first()
        if not conflict:
            asset.unavailable_at = None
            asset.unavailable_reason = None
            changed = True
    if changed:
        asset.updated_at = time.time()
        try:
            db.add(asset)
            db.commit()
        except Exception:
            db.rollback()


def current_source(db, asset, *, heal: bool = False):
    """Resolve an asset's file durably across SMB inode refreshes and transient mount blips."""
    if not asset:
        return None
    if asset.storage_scope == 'media_root':
        storage_path(asset.file_path)
    project_id = None if asset.project_id == GLOBAL_MEDIA_PROJECT_ID else asset.project_id
    path, resolved_key, _ = resolve_media_target(asset.file_path, project_id, asset.storage_scope, db=db)
    if not path:
        return None
    try:
        if not path.is_file():
            return None
        stat = path.stat()
        current_sig = source_signature_from_stat(stat)
        cache_key = stored_media_asset_cache_identity(asset) or resolved_key
        if asset.unavailable_at is None and asset.source_signature == current_sig:
            return media_target(path, cache_key, media_asset_id=asset.id)
        # Tolerate SMB/CIFS inode/device churn and self-heal transient disconnects
        # whenever the exact file size and content fingerprint match.
        if (asset.file_size is None or stat.st_size == asset.file_size) and file_matches_content_identity(path, asset.content_hash):
            if heal:
                _heal_asset_signature(db, asset, stat, current_sig)
            return media_target(path, cache_key, media_asset_id=asset.id)
    except OSError:
        pass
    return None


def source(db, asset, identity, projects=None):
    check_access(db, asset, identity, projects)
    target = current_source(db, asset, heal=True)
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
    project_ctx = None
    for entry in files:
        specified = sum(bool(v) for v in (entry.path, entry.project_path, entry.media_asset_id))
        if specified != 1:
            raise HTTPException(400, 'Specify exactly one of path, project_path or media_asset_id.')
        if entry.path:
            require_user_file_browser_read_access(identity[0], entry.path)
        elif entry.project_path:
            if not review.project_id:
                raise HTTPException(400, 'project_path requires project_id on the review.')
            if project_ctx is None:
                project_ctx = require_horizon_project_access(db, review.project_id, *identity)
    existing = batch_existing_media_assets(db, None, 'media_root', (f.path for f in files if f.path))
    existing_project = (
        batch_existing_media_assets(db, review.project_id, 'project', (f.project_path.strip().strip('/') for f in files if f.project_path))
        if review.project_id and any(f.project_path for f in files) else {}
    )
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
    projects = {review.project_id: project_ctx} if project_ctx is not None else {}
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
        elif entry.project_path:
            project_obj = project_ctx[0]
            normalized, full_path = project_file_path(project_obj, entry.project_path)
            if not full_path.is_file():
                raise HTTPException(404, f'File {position + 1} is unavailable.')
            asset = existing_project.get(normalized)
            if not media_asset_matches_stat(asset, full_path.stat()):
                asset = register_media_asset(db, review.project_id, normalized, 'project', commit=False)
                existing_project[normalized] = asset
            if not asset:
                raise HTTPException(404, f'File {position + 1} is unavailable.')
            check_access(db, asset, identity, projects)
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


def describe_versions(db, identity, versions, *, review_id: str | None = None):
    if not versions:
        return []
    ids = [v.id for v in versions]
    item_ids = list({v.item_id for v in versions})
    counts = dict(db.query(ReviewNote.version_id, func.count()).filter(ReviewNote.version_id.in_(ids)).group_by(ReviewNote.version_id).all())
    open_counts = dict(
        db.query(ReviewNote.version_id, func.count())
        .filter(ReviewNote.version_id.in_(ids), ~ReviewNote.resolved)
        .group_by(ReviewNote.version_id)
        .all()
    )
    target_review_id = review_id or versions[0].review_id
    version_counts = dict(
        db.query(ReviewVersion.item_id, func.count())
        .filter(ReviewVersion.review_id == target_review_id, ReviewVersion.item_id.in_(item_ids))
        .group_by(ReviewVersion.item_id)
        .all()
    )
    assets = {a.id: a for a in db.query(MediaAsset).filter(MediaAsset.id.in_([v.media_asset_id for v in versions]))}
    result = []
    projects = {}
    for v in versions:
        data = dict(
            id=v.id,
            item_id=v.item_id,
            name=v.name,
            number=v.number,
            version_count=version_counts.get(v.item_id, v.number),
            round_number=v.round_number,
            created_at=v.created_at,
            comment_count=counts.get(v.id, 0),
            open_note_count=open_counts.get(v.id, 0),
            exists=False,
        )
        result.append(data)
        asset = assets.get(v.media_asset_id)
        try:
            check_access(db, asset, identity, projects)
            available = current_source(db, asset, heal=True) is not None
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


def summarize_reviews(db, request, identity, reviews: list[Review]) -> list[dict]:
    """Attach item counts, open note counts, and a cover preview to each review in bulk."""
    if not reviews:
        return []
    review_ids = [r.id for r in reviews]
    item_counts = dict(
        db.query(ReviewVersion.review_id, func.count(func.distinct(ReviewVersion.item_id)))
        .filter(ReviewVersion.review_id.in_(review_ids))
        .group_by(ReviewVersion.review_id)
        .all()
    )
    note_totals = dict(
        db.query(ReviewVersion.review_id, func.count(ReviewNote.id))
        .join(ReviewVersion, ReviewVersion.id == ReviewNote.version_id)
        .filter(ReviewVersion.review_id.in_(review_ids))
        .group_by(ReviewVersion.review_id)
        .all()
    )
    open_notes = dict(
        db.query(ReviewVersion.review_id, func.count(ReviewNote.id))
        .join(ReviewVersion, ReviewVersion.id == ReviewNote.version_id)
        .filter(ReviewVersion.review_id.in_(review_ids), ~ReviewNote.resolved)
        .group_by(ReviewVersion.review_id)
        .all()
    )
    # Grab latest-round candidates for cover thumbnails in one query.
    candidates = (
        db.query(ReviewVersion)
        .filter(ReviewVersion.review_id.in_(review_ids))
        .order_by(ReviewVersion.review_id, ReviewVersion.round_number.desc(), ReviewVersion.position.asc())
        .all()
    )
    chosen: dict[str, ReviewVersion] = {}
    for row in candidates:
        existing = chosen.get(row.review_id)
        if existing is None:
            chosen[row.review_id] = row
            continue
        # Prefer a video/image/model preview over a non-media file when available in the latest round.
        if row.round_number == existing.round_number and existing.id == chosen[row.review_id].id:
            prev_ext = Path(existing.name or '').suffix.lower()
            cur_ext = Path(row.name or '').suffix.lower()
            prev_visual = is_video(Path(existing.name or '')) or is_image(Path(existing.name or '')) or prev_ext in MODEL_EXTENSIONS
            cur_visual = is_video(Path(row.name or '')) or is_image(Path(row.name or '')) or cur_ext in MODEL_EXTENSIONS
            if cur_visual and not prev_visual:
                chosen[row.review_id] = row

    asset_ids = [v.media_asset_id for v in chosen.values() if v.media_asset_id]
    assets = {a.id: a for a in db.query(MediaAsset).filter(MediaAsset.id.in_(asset_ids))} if asset_ids else {}
    projects = {}
    out = []
    for row in reviews:
        info = review_info(request, row)
        info['item_count'] = int(item_counts.get(row.id, 0))
        info['note_count'] = int(note_totals.get(row.id, 0))
        info['open_note_count'] = int(open_notes.get(row.id, 0))
        preview = None
        cover = chosen.get(row.id)
        asset = assets.get(cover.media_asset_id) if cover else None
        if cover and asset:
            try:
                check_access(db, asset, identity, projects)
                p = Path(asset.file_path)
                ext = p.suffix.lower()
                preview = {
                    'version_id': cover.id,
                    'name': cover.name,
                    'path': asset.file_path,
                    'media_asset_id': asset.id,
                    'source_project_id': None if asset.project_id == GLOBAL_MEDIA_PROJECT_ID else asset.project_id,
                    'extension': ext.lstrip('.'),
                    'is_video': is_video(p),
                    'is_image': is_image(p),
                    'is_pdf': ext == '.pdf',
                    'is_model': ext in MODEL_EXTENSIONS,
                }
            except HTTPException:
                preview = None
        info['preview'] = preview
        out.append(info)
    return out


def round_summaries(db, review_id: str) -> list[dict]:
    rows = (
        db.query(
            ReviewVersion.round_number,
            func.count(ReviewVersion.id),
            func.max(ReviewVersion.created_at),
        )
        .filter(ReviewVersion.review_id == review_id)
        .group_by(ReviewVersion.round_number)
        .order_by(ReviewVersion.round_number.desc())
        .all()
    )
    return [
        {'round_number': int(r), 'count': int(c), 'created_at': float(ts) if ts is not None else None}
        for r, c, ts in rows
    ]
