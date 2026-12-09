from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import (
    HorizonShot,
    HorizonShotVersion,
    HorizonTracker,
    MediaAsset,
)

from .projects import get_horizon_project, get_horizon_project_access_role, serialize_horizon_project
from .shots import visible_horizon_shots_query
from .team import serialize_horizon_shot_assignments

def build_horizon_project_snapshot(
    db: Session,
    project_id: str,
    *,
    user: dict | None = None,
    access_role: str | None = None,
    include_trackers: bool = False,
    include_shots: bool = False,
    include_latest_files: bool = False,
    limit_trackers_per_project: int | None = None,
    limit_shots_per_tracker: int | None = None,
) -> dict:
    project = get_horizon_project(db, project_id)
    if access_role is None and user is not None:
        access_role = get_horizon_project_access_role(db, project, user)
    payload = serialize_horizon_project(db, project, user=user, access_role=access_role)

    if not include_trackers:
        return payload

    trackers = (
        db.query(HorizonTracker)
        .filter(HorizonTracker.project_id == project_id)
        .order_by(HorizonTracker.created_at.asc())
        .all()
    )
    if limit_trackers_per_project and limit_trackers_per_project > 0:
        trackers = trackers[:limit_trackers_per_project]

    tracker_ids = [tracker.id for tracker in trackers]
    shots_by_tracker: dict[str, list[HorizonShot]] = {tracker_id: [] for tracker_id in tracker_ids}
    if tracker_ids:
        for shot in (
            visible_horizon_shots_query(db, project_id, user=user, access_role=access_role)
            .filter(HorizonShot.tracker_id.in_(tracker_ids))
            .order_by(HorizonShot.created_at.asc(), HorizonShot.id.asc())
            .all()
        ):
            shots_by_tracker[shot.tracker_id].append(shot)

    selected_shots_by_tracker: dict[str, list[HorizonShot]] = {}
    all_selected_shots: list[HorizonShot] = []
    if include_shots:
        for tracker in trackers:
            shots = shots_by_tracker[tracker.id]
            if limit_shots_per_tracker and limit_shots_per_tracker > 0:
                shots = shots[:limit_shots_per_tracker]
            selected_shots_by_tracker[tracker.id] = shots
            all_selected_shots.extend(shots)

    assignments = serialize_horizon_shot_assignments(db, all_selected_shots) if (include_shots and all_selected_shots) else {}

    asset_map: dict[str, MediaAsset] = {}
    latest_version_by_shot_asset: dict[tuple[str, str], HorizonShotVersion] = {}
    if include_shots and include_latest_files and all_selected_shots:
        latest_asset_ids = sorted({shot.latest_media_asset_id for shot in all_selected_shots if shot.latest_media_asset_id})
        selected_shot_ids = [shot.id for shot in all_selected_shots if shot.latest_media_asset_id]
        if latest_asset_ids:
            chunk_size = 500
            for start in range(0, len(latest_asset_ids), chunk_size):
                chunk = latest_asset_ids[start:start + chunk_size]
                for asset in db.query(MediaAsset).filter(MediaAsset.id.in_(chunk)).all():
                    asset_map[asset.id] = asset
            for start in range(0, len(selected_shot_ids), chunk_size):
                shot_chunk = selected_shot_ids[start:start + chunk_size]
                for version in (
                    db.query(HorizonShotVersion)
                    .filter(HorizonShotVersion.project_id == project_id)
                    .filter(HorizonShotVersion.shot_id.in_(shot_chunk))
                    .filter(HorizonShotVersion.media_asset_id.isnot(None))
                    .order_by(HorizonShotVersion.updated_at.desc(), HorizonShotVersion.created_at.desc(), HorizonShotVersion.id.asc())
                    .all()
                ):
                    latest_version_by_shot_asset.setdefault((version.shot_id, version.media_asset_id), version)

    tracker_payloads = []
    for tracker in trackers:
        visible_shots = shots_by_tracker[tracker.id]
        tracker_entry = {
            'id': tracker.id,
            'slug': tracker.slug,
            'name': tracker.name,
            'stats': {
                'totalShots': len(visible_shots),
                'doneShots': sum(1 for shot in visible_shots if shot.status == 'done'),
            },
        }
        if include_shots:
            shots = selected_shots_by_tracker[tracker.id]
            shot_payloads = []
            for shot in shots:
                shot_entry = {
                    'id': shot.id,
                    'shot_id': shot.shot_code,
                    'shot_code': shot.shot_code,
                    'description': shot.description,
                    'status': shot.status,
                    'category': shot.category,
                    'tag': shot.category,
                    **assignments[shot.id],
                    'latest_version_label': shot.latest_version_label,
                    'latest_media_asset_id': shot.latest_media_asset_id,
                }
                if include_latest_files:
                    latest_files = []
                    latest_version_payload = None
                    if shot.latest_media_asset_id:
                        asset = asset_map.get(shot.latest_media_asset_id)
                        latest_version = latest_version_by_shot_asset.get((shot.id, shot.latest_media_asset_id))
                        if asset:
                            latest_files.append(asset.file_path)
                            latest_version_payload = {
                                'id': latest_version.id if latest_version else None,
                                'version': shot.latest_version_label,
                                'file_path': asset.file_path,
                                'media_asset_id': asset.id,
                            }
                    shot_entry['latest_files'] = latest_files
                    shot_entry['latest_version'] = latest_version_payload
                shot_payloads.append(shot_entry)
            tracker_entry['shots'] = shot_payloads
        tracker_payloads.append(tracker_entry)

    payload['trackers'] = tracker_payloads
    return payload
