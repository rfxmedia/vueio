"""Private review links require the owner's account on every request."""
from __future__ import annotations

import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, defer

from app.db import get_db
from app.models import MediaAsset, Review, ReviewNote, ReviewVersion
from app.routes.comments import CommentUpdate, _validate_annotation
from app.services.auth import get_request_user
from app.services.comment_visuals import generate_annotated_comment_frame, generate_comment_frame, write_annotation_png
from app.services.comments import (
    attach_uploaded_files, delete_comment_attachments, load_attachment_list, normalize_voice_note_metadata,
    resolve_attachment_target,
)
from app.services.comparison import comparison_file, comparison_status, prepare_comparison
from app.services.horizons.projects import list_visible_horizon_projects, require_horizon_project_access
from app.services.media import is_image, is_video
from app.services.media_serving import DownloadAuditSpec, serve_download, serve_file, serve_thumbnail, serve_zip_entries
from app.services.model_annotations import MAX_ANNOTATION_TARGET_LENGTH, validate_annotation_target
from app.services.reviews import (
    INACTIVE_SECONDS, ReviewCreate, ReviewSubmission, describe_versions, owned, owner_id, review_info,
    round_summaries, selection, source, submit, summarize_reviews, version_for,
)
from app.services.voice_transcription import enqueue_voice_note_transcription

router = APIRouter(prefix='/api/reviews', tags=['reviews'])


def _review(review_id: str, db: Session = Depends(get_db), identity=Depends(get_request_user)):
    return owned(db, review_id, identity[0])


def _version(version_id: str, db: Session = Depends(get_db), review=Depends(_review)):
    return version_for(db, review, version_id)


def _target(version=Depends(_version), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    return source(db, db.get(MediaAsset, version.media_asset_id), identity)


def _touch(review):
    review.updated_at = time.time()
    review.archived = False


@router.post('', openapi_extra={'x-mcp-tool': 'review_create'})
def create_review(data: ReviewCreate, request: Request, db: Session = Depends(get_db), identity=Depends(get_request_user)):
    """Send one or many files for private review without copying them. Return the round URL on its own line in chat.
    No project is required. Associate one only when the conversation or sources clearly identify it.
    For revisions use review_submit. Keep old source files. The link requires this same Vue.io account.
    """
    if not data.title.strip():
        raise HTTPException(400, 'Enter a review title.')
    if data.project_id:
        require_horizon_project_access(db, data.project_id, *identity)
    review = Review(id=uuid4().hex, owner=owner_id(identity[0]), title=data.title.strip(),
                    project_id=data.project_id or None, latest_round=0)
    return submit(db, request, identity, data.files, review)


@router.post('/{review_id}/rounds', openapi_extra={'x-mcp-tool': 'review_submit'})
def submit_round(data: ReviewSubmission, request: Request, review=Depends(_review), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    """Send a new round. Supply item_id for revisions, or omit it for new items.
    Use distinct source files for each revision. Previous links keep their selection.
    """
    return submit(db, request, identity, data.files, review)


@router.get('', openapi_extra={'x-mcp-tool': 'reviews_list'})
def list_reviews(
    request: Request,
    archived: bool = False,
    project_id: str | None = Query(None, max_length=128),
    q: str | None = Query(None, max_length=160),
    sort: Literal['updated', 'title', 'oldest'] = 'updated',
    offset: int = Query(0, ge=0),
    limit: int = Query(40, ge=1, le=100),
    db: Session = Depends(get_db),
    identity=Depends(get_request_user),
):
    """Your private reviews. Inactive reviews move to the archive after 30 days and their links still work."""
    inactive = or_(Review.archived.is_(True), Review.updated_at < time.time() - INACTIVE_SECONDS)
    query = db.query(Review).filter(Review.owner == owner_id(identity[0]), inactive if archived else ~inactive)
    if project_id:
        query = query.filter(Review.project_id == project_id)
    if q and q.strip():
        needle = q.strip().lower()
        matching_projects = [p.id for p in list_visible_horizon_projects(db, *identity) if needle in p.title.lower()]
        query = query.filter(or_(func.lower(Review.title).contains(needle, autoescape=True),
                                 Review.project_id.in_(matching_projects)))
    order = {'updated': Review.updated_at.desc(), 'oldest': Review.updated_at, 'title': func.lower(Review.title)}
    rows = query.order_by(order[sort], Review.id).offset(offset).limit(limit + 1).all()
    return {
        'count': query.count(),
        'reviews': summarize_reviews(db, request, identity, rows[:limit]),
        'next_offset': offset + limit if len(rows) > limit else None,
    }


@router.get('/{review_id}', openapi_extra={'x-mcp-tool': 'review_get'})
def get_review(request: Request, round_number: int | None = None, item_id: str | None = None,
               offset: int = Query(0, ge=0), limit: int = Query(40, ge=1, le=100),
               review=Depends(_review), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    """List latest items, one original round, or one item's version history. Follow next_offset for more."""
    if item_id:
        query = db.query(ReviewVersion).filter_by(review_id=review.id, item_id=item_id).order_by(ReviewVersion.number.desc())
    else:
        query = selection(db, review, round_number)
    rows = query.limit(limit + 1).offset(offset).all()
    return {
        **review_info(request, review, round_number),
        'items': describe_versions(db, identity, rows[:limit], review_id=review.id),
        'rounds': round_summaries(db, review.id),
        'count': query.order_by(None).count(),
        'next_offset': offset + limit if len(rows) > limit else None,
    }


class Association(BaseModel):
    project_id: str | None = Field(..., max_length=128)


class ReviewUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=160)
    project_id: str | None = Field(None, max_length=128)


@router.put('/{review_id}')
def update_review(
    data: ReviewUpdate,
    request: Request,
    review=Depends(_review),
    db: Session = Depends(get_db),
    identity=Depends(get_request_user),
):
    """Rename a private review or change its private project label."""
    fields = set(data.model_fields_set)
    if 'title' in fields:
        cleaned = (data.title or '').strip()
        if not cleaned:
            raise HTTPException(400, 'Enter a review title.')
        review.title = cleaned
    if 'project_id' in fields:
        if data.project_id:
            require_horizon_project_access(db, data.project_id, *identity)
        review.project_id = data.project_id or None
    if fields:
        db.commit()
    return review_info(request, review)


@router.put('/{review_id}/project')
def associate_review(data: Association, review=Depends(_review), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    """Change the private project label. Null removes the association. This never grants access."""
    if data.project_id:
        require_horizon_project_access(db, data.project_id, *identity)
    review.project_id = data.project_id or None
    db.commit()
    return {'project_id': review.project_id}


@router.post('/{review_id}/archive', openapi_extra={'x-mcp-tool': 'review_archive'})
def archive_review(archived: bool = True, review=Depends(_review), db: Session = Depends(get_db)):
    """Archive a review or set archived to false to restore it. No media or notes are removed."""
    if archived:
        review.archived = True
    else:
        _touch(review)
    db.commit()
    return {'archived': archived}


@router.get('/{review_id}/versions/{version_id}/download', include_in_schema=False)
def download_version(request: Request, target=Depends(_target), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    return serve_download(target, db, request=request, audit=DownloadAuditSpec(dict(user=identity[0], resource_type='review_file')))


@router.get('/{review_id}/download', include_in_schema=False)
def download_selection(request: Request, background_tasks: BackgroundTasks, round_number: int | None = None,
                       review=Depends(_review), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    query = selection(db, review, round_number).add_entity(MediaAsset).outerjoin(
        MediaAsset, MediaAsset.id == ReviewVersion.media_asset_id)

    def entries():
        projects = {}
        for _, asset in query.yield_per(100):
            path = source(db, asset, identity, projects).full_path
            yield path, path.name

    return serve_zip_entries(entries(), 'Review.zip', background_tasks, db, request=request,
                             audit=DownloadAuditSpec(dict(user=identity[0], resource_type='review', event_type='download_zip')))


def _pair(other_id: str, version=Depends(_version), review=Depends(_review), target=Depends(_target),
          db: Session = Depends(get_db), identity=Depends(get_request_user)):
    other = version_for(db, review, other_id)
    if other.id == version.id or other.item_id != version.item_id:
        raise HTTPException(400, 'Choose two versions of one item.')
    return prepare_comparison(db, target, source(db, db.get(MediaAsset, other.media_asset_id), identity))


@router.api_route('/{review_id}/versions/{version_id}/comparison/{other_id}/status', methods=['GET', 'POST'], include_in_schema=False)
def review_compare(request: Request, response: Response, pair=Depends(_pair), db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return comparison_status(db, pair, retry=request.method == 'POST')


@router.api_route('/{review_id}/versions/{version_id}/comparison/{other_id}/file', methods=['GET', 'HEAD'], include_in_schema=False)
def review_comparison_file(request: Request, pair=Depends(_pair)):
    return comparison_file(pair, request=request)


def _serialize(note, review_id, has_annotation):
    return dict(id=note.id, version_id=note.version_id, text=note.text, timestamp=note.timestamp,
                user_name=note.user_name, author_user_id=note.author_user_id, resolved=note.resolved,
                parent_comment_id=note.parent_comment_id, root_comment_id=note.root_comment_id,
                created_at=note.created_at, edited_at=note.edited_at, annotation_target=note.annotation_target,
                has_annotation=has_annotation, attachments_data=[
                    {k: v for k, v in attachment.items() if k not in ('rel_path', 'scope')}
                    for attachment in load_attachment_list(note)
                ], annotation_url=f'/api/reviews/{review_id}/versions/{note.version_id}/notes/{note.id}/annotation.png' if has_annotation else None)


def _notes(db):
    return db.query(ReviewNote, ReviewNote.annotation_data.isnot(None)).options(defer(ReviewNote.annotation_data))


@router.get('/{review_id}/feedback', openapi_extra={'x-mcp-tool': 'review_feedback'})
def feedback(round_number: int | None = None, unresolved: bool = False, offset: int = Query(0, ge=0),
             limit: int = Query(20, ge=1, le=100), review=Depends(_review), db: Session = Depends(get_db)):
    """Read private comments and voice transcripts. Use review_frame with review_id, version_id and note_id (id) for the marked frame."""
    query = _notes(db).add_entity(ReviewVersion).join(ReviewVersion, ReviewVersion.id == ReviewNote.version_id).filter(
        ReviewVersion.review_id == review.id)
    if round_number is not None:
        query = query.filter(ReviewVersion.round_number == round_number)
    if unresolved:
        query = query.filter(~ReviewNote.resolved)
    rows = query.order_by(ReviewNote.id).offset(offset).limit(limit + 1).all()
    return {'notes': [
        dict(_serialize(n, review.id, marked), item_id=v.item_id, number=v.number, name=v.name, round_number=v.round_number)
        for n, marked, v in rows[:limit]
    ], 'next_offset': offset + limit if len(rows) > limit else None}


NOTES = '/{review_id}/versions/{version_id}/notes'


def _note(note_id: int, version=Depends(_version), db: Session = Depends(get_db)):
    note = db.get(ReviewNote, note_id)
    if not note or note.version_id != version.id:
        raise HTTPException(404, 'Note not found.')
    return note


@router.get(NOTES, include_in_schema=False)
def version_notes(version=Depends(_version), db: Session = Depends(get_db)):
    query = _notes(db).filter_by(version_id=version.id).order_by(ReviewNote.id)
    return [_serialize(note, version.review_id, marked) for note, marked in query]


@router.post(NOTES, include_in_schema=False)
def add_note(text: str = Form('', max_length=20000), timestamp: float = Form(0, ge=0, allow_inf_nan=False),
             parent_comment_id: int | None = Form(None), annotation_data: str | None = Form(None),
             annotation_target: str | None = Form(None, max_length=MAX_ANNOTATION_TARGET_LENGTH),
             files: list[UploadFile] = File(default=[]), voice_note: str | None = Form(None),
             version=Depends(_version), review=Depends(_review), db: Session = Depends(get_db), identity=Depends(get_request_user)):
    user = identity[0]
    if not text.strip() and not annotation_data and not files:
        raise HTTPException(400, 'Write a note or attach a file.')
    _validate_annotation(annotation_data)
    validate_annotation_target(annotation_target)
    voice = normalize_voice_note_metadata(voice_note, files)
    root = None
    if parent_comment_id is not None:
        parent = _note(parent_comment_id, version, db)
        root = parent.root_comment_id or parent.id
        timestamp = parent.timestamp
    note = ReviewNote(version_id=version.id, author_user_id=user['id'], user_name=user.get('display_name') or user['username'],
                      text=text, timestamp=timestamp, annotation_data=annotation_data, annotation_target=annotation_target,
                      parent_comment_id=root, root_comment_id=root)
    db.add(note)
    _touch(review)
    db.flush()
    if files:
        attach_uploaded_files(note, path=f'reviews/{version.id}', project_id=None, tracker_name=None, shot_id=None,
                              files=files, voice_note=voice, db=db)
    db.commit()
    for attachment in load_attachment_list(note):
        if attachment.get('transcription_status') == 'queued':
            enqueue_voice_note_transcription(note.id, attachment['id'], review=True)
    return {'id': note.id}


@router.put(NOTES + '/{note_id}', include_in_schema=False)
def edit_note(data: CommentUpdate, note=Depends(_note), review=Depends(_review), db: Session = Depends(get_db)):
    if not data.text.strip() and not note.annotation_data and not load_attachment_list(note):
        raise HTTPException(400, 'Write a note or attach a file.')
    note.text = data.text
    note.edited_at = time.time()
    _touch(review)
    db.commit()


@router.post(NOTES + '/{note_id}/resolve', include_in_schema=False)
def resolve_note(note=Depends(_note), review=Depends(_review), db: Session = Depends(get_db)):
    note.resolved = not note.resolved
    _touch(review)
    db.commit()


@router.delete(NOTES + '/{note_id}', include_in_schema=False)
def delete_note(note=Depends(_note), review=Depends(_review), db: Session = Depends(get_db)):
    replies = db.query(ReviewNote).filter_by(version_id=note.version_id, root_comment_id=note.id).all()
    for row in [note, *replies]:
        db.delete(row)
    _touch(review)
    db.commit()
    for row in [note, *replies]:
        delete_comment_attachments(row)


@router.get(NOTES + '/{note_id}/annotation.png', include_in_schema=False)
def drawing(note=Depends(_note)):
    return FileResponse(write_annotation_png(note), media_type='image/png', headers={'Cache-Control': 'private, no-store'})


@router.get(NOTES + '/{note_id}/frame', openapi_extra={'x-mcp-tool': 'review_frame'})
def review_frame(note=Depends(_note), target=Depends(_target)):
    """Get the frame of a private review note including any drawing."""
    ctx = dict(comment=note, full_path=target.full_path, cache_identity=target.cache_identity)
    output = generate_annotated_comment_frame(ctx) if note.annotation_data else generate_comment_frame(ctx)
    return FileResponse(output, media_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})


@router.get(NOTES + '/{note_id}/attachments/{attachment_id}', include_in_schema=False)
def note_attachment(attachment_id: str, download: bool = False, note=Depends(_note)):
    path, _ = resolve_attachment_target(note, attachment_id)
    return FileResponse(path, filename=path.name if download else None,
                        headers={'Cache-Control': 'private, no-store', 'Content-Security-Policy': "default-src 'none'; sandbox"})


@router.get('/{review_id}/versions/{version_id}/preview', include_in_schema=False)
def inline_preview(request: Request, target=Depends(_target), db: Session = Depends(get_db)):
    """Read only the selected preview. Never substitute an arbitrary file for playable media."""
    if is_video(target.full_path):
        return serve_file(target, db, request=request)
    if is_image(target.full_path):
        return serve_thumbnail(target, request=request)
    raise HTTPException(415, 'Open this file in the review viewer.')
