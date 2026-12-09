from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import MediaAsset


def list_horizon_shot_registry_entries(
    db: Session,
    project_id: str,
    tracker_name: str | None = None,
    *,
    user: dict | None = None,
    access_role: str | None = None,
) -> list[dict]:
    from app.services.horizons.shots import list_visible_horizon_shots
    from app.services.horizons.trackers import get_horizon_tracker_by_ref, list_horizon_trackers

    trackers = [get_horizon_tracker_by_ref(db, project_id, tracker_name)] if tracker_name else list_horizon_trackers(db, project_id)
    if not trackers:
        return []

    shots_by_tracker = [
        (tracker, list_visible_horizon_shots(db, project_id, tracker_id=tracker.id, user=user, access_role=access_role))
        for tracker in trackers
    ]
    asset_ids = sorted({
        shot.latest_media_asset_id
        for _tracker, shots in shots_by_tracker
        for shot in shots
        if shot.latest_media_asset_id
    })
    file_path_by_asset_id: dict[str, str] = {}
    if asset_ids:
        for i in range(0, len(asset_ids), 500):
            for asset_id, file_path in (
                db.query(MediaAsset.id, MediaAsset.file_path)
                .filter(MediaAsset.id.in_(asset_ids[i:i + 500]))
                .all()
            ):
                file_path_by_asset_id[asset_id] = file_path

    entries = []
    for tracker, shots in shots_by_tracker:
        for shot in shots:
            latest_version_number = None
            if shot.latest_version_label:
                label = str(shot.latest_version_label).strip().lower()
                if label.startswith('v') and label[1:].isdigit():
                    latest_version_number = int(label[1:])
            entries.append({
                'id': f'horizons:{tracker.id}:{shot.id}',
                'project_id': project_id,
                'tracker_id': tracker.id,
                'tracker_name': tracker.name,
                'shot_id': shot.shot_code,
                'status': shot.status,
                'description': shot.description,
                'category': shot.category,
                'tag': shot.category,
                'latest_version_number': latest_version_number,
                'latest_file_path': file_path_by_asset_id.get(shot.latest_media_asset_id) if shot.latest_media_asset_id else None,
                'latest_media_asset_id': shot.latest_media_asset_id,
                'source': 'horizons_db',
                'created_at': shot.created_at,
                'updated_at': shot.updated_at,
            })
    return entries
