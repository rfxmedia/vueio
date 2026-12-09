"""Hover-scrub sprite sheets.

One small JPEG holds a grid of evenly spaced frames from a video. Browsers
scrub by moving the sheet behind a fixed frame, so they never decode video.
Sheets are queued when a tracker version is added and made on demand for
anything older. One low-priority job runs at a time and prefers the 720p review proxy.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import Response
from PIL import Image

from app.services.hls_streaming import get_hls_thumbnail_source, probe_video_streams
from app.services.media import VIDEO_EXTENSIONS, cached_file_response, cached_image_media_type
from app.services.media_encoding import cuda_decode_options, software_decode_options
from app.services.media_processing import cuda_environment, preferences, selected_device
from app.services.media_resolution import scrub_sprite_cache_path_for_identity

logger = logging.getLogger(__name__)

# The frontend uses the same grid; change SCRUB_SPRITE_CACHE_VERSION with it.
SCRUB_COLUMNS = 6
SCRUB_ROWS = 5
SCRUB_FRAME_WIDTH = 320
SCRUB_FRAME_HEIGHT = 180
SCRUB_FRAMES = SCRUB_COLUMNS * SCRUB_ROWS
SCRUB_WEBP_QUALITY = 72
FRAME_BYTES = SCRUB_FRAME_WIDTH * SCRUB_FRAME_HEIGHT * 3

# Shorter clips are read in one pass; longer ones by seeking to each sample,
# so the cost stays flat however long or heavy the source is.
SEEK_SAMPLING_MIN_SECONDS = 30
CUDA_PASS_MAX_SECONDS = 60
CUDA_PASS_MAX_FRAMES = 1800
PASS_TIMEOUT_SECONDS = 90
SEEK_TIMEOUT_SECONDS = 15
# Separate queues ensure bulk warmup never starves or delays on-demand hover requests.
ON_DEMAND_MAX_PENDING = 8
WARMUP_MAX_PENDING = 2000
FAILURE_RETRY_SECONDS = 15 * 60

FRAME_FILTER = ','.join((
    'scale=ceil(iw*sar/2)*2:ih',
    'setsar=1',
    # Match the 16:9 cover crop of tracker cards.
    f'scale={SCRUB_FRAME_WIDTH}:{SCRUB_FRAME_HEIGHT}:force_original_aspect_ratio=increase',
    f'crop={SCRUB_FRAME_WIDTH}:{SCRUB_FRAME_HEIGHT}',
    'format=rgb24',
))

_lock = threading.Lock()
_cond = threading.Condition(_lock)
_on_demand_queue: deque[str] = deque()
_warmup_queue: deque[str] = deque()
_on_demand_pending: dict[str, tuple[Path, str, Path]] = {}
_warmup_pending: dict[str, tuple[Path, str, Path]] = {}
_active_key: str | None = None
_worker_started = False
_failed_until: dict[str, float] = {}


def _ffmpeg(*args: str) -> list[str]:
    nice = shutil.which('nice')
    return [*([nice, '-n', '10'] if nice else []), 'ffmpeg', '-hide_banner', '-nostdin', '-nostats', '-loglevel', 'error', *args]


def _raw_output() -> list[str]:
    return ['-an', '-sn', '-dn', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']


def _frames_in_one_pass(source: Path, duration: float, decode: list[str], frame_filter: str, env: dict | None) -> list[bytes]:
    # Each sample sits in the middle of its slice of the clip.
    rate = SCRUB_FRAMES / max(duration, 0.1)
    command = _ffmpeg(
        *decode, '-i', str(source),
        '-vf', f'fps={rate:.6f},{frame_filter}',
        '-frames:v', str(SCRUB_FRAMES), *_raw_output(),
    )
    data = subprocess.run(command, capture_output=True, timeout=PASS_TIMEOUT_SECONDS, check=True, env=env).stdout
    return [data[index:index + FRAME_BYTES] for index in range(0, len(data) - FRAME_BYTES + 1, FRAME_BYTES)]


def _frames_by_seeking(source: Path, duration: float, decode: list[str], frame_filter: str, env: dict | None) -> list[bytes]:
    frames = []
    for index in range(SCRUB_FRAMES):
        seek = (index + 0.5) * duration / SCRUB_FRAMES
        command = _ffmpeg(
            *decode, '-ss', f'{seek:.3f}', '-i', str(source),
            '-vf', frame_filter, '-frames:v', '1', *_raw_output(),
        )
        data = subprocess.run(command, capture_output=True, timeout=SEEK_TIMEOUT_SECONDS, check=True, env=env).stdout
        if len(data) >= FRAME_BYTES:
            frames.append(data[:FRAME_BYTES])
    return frames


def _save_sheet(frames: list[bytes], output: Path) -> None:
    sheet = Image.new('RGB', (SCRUB_FRAME_WIDTH * SCRUB_COLUMNS, SCRUB_FRAME_HEIGHT * SCRUB_ROWS))
    for index in range(SCRUB_FRAMES):
        # A clip with too few frames repeats its last one to fill the grid.
        frame = Image.frombytes('RGB', (SCRUB_FRAME_WIDTH, SCRUB_FRAME_HEIGHT), frames[min(index, len(frames) - 1)])
        sheet.paste(frame, ((index % SCRUB_COLUMNS) * SCRUB_FRAME_WIDTH, (index // SCRUB_COLUMNS) * SCRUB_FRAME_HEIGHT))
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(f'{output.stem}.{uuid.uuid4().hex}.part.webp')
    try:
        sheet.save(partial, format='WEBP', quality=SCRUB_WEBP_QUALITY, method=4)
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)


def _cached_metadata_probe(source: Path, cache_identity: str) -> dict | None:
    """Reuse persisted MediaMetadata for CPU scrub jobs to avoid redundant ffprobe calls."""
    try:
        stat = source.stat()
    except OSError:
        return None
    from app.db import SessionLocal
    from app.models import MediaMetadata

    with SessionLocal() as db:
        row = db.query(MediaMetadata).filter(MediaMetadata.cache_identity == cache_identity).first()
        if (
            row is None
            or int(row.file_size or 0) != int(stat.st_size)
            or abs(float(row.modified_at or 0) - float(stat.st_mtime)) >= 0.001
        ):
            return None
        try:
            info = json.loads(row.info_json or '{}')
        except Exception:
            return None
    if not isinstance(info, dict):
        return None
    duration = float(info.get('duration') or 0)
    if duration <= 0:
        return None
    width, height = 0, 0
    resolution = str(info.get('resolution') or '')
    if 'x' in resolution:
        try:
            w_str, h_str = resolution.lower().split('x', 1)
            width, height = int(w_str), int(h_str)
        except ValueError:
            width, height = 0, 0
    if width <= 0 or height <= 0:
        return None
    codec_label = str(info.get('codec') or '').lower()
    codec_name = 'prores' if codec_label.startswith('prores') else codec_label.split(' ', 1)[0]
    return {
        'duration': duration,
        'width': width,
        'height': height,
        'fps': float(info.get('fps') or 24.0),
        'codec_name': codec_name,
        'cuda_decode': False,
    }


def _render(full_path: Path, cache_identity: str, output: Path) -> bool:
    # Resolve the source when the job runs; the review proxy may be ready by then.
    source = get_hls_thumbnail_source(cache_identity) or full_path
    device = selected_device(preferences())
    probe = None
    if source == full_path and not (device and device.get('cuda_frames')):
        probe = _cached_metadata_probe(source, cache_identity)
    if probe is None:
        probe = probe_video_streams(source)
    duration = probe['duration']
    if duration <= 0:
        return False
    try:
        seek = duration >= SEEK_SAMPLING_MIN_SECONDS
        sample = _frames_by_seeking if seek else _frames_in_one_pass
        threads = 1 if seek else 2
        frames = []
        # Starting CUDA costs more than it saves on a small review proxy.
        if probe.get('cuda_decode') and probe['width'] * probe['height'] > 1920 * 1080:
            if device and device.get('cuda_frames'):
                # One NVDEC pass avoids 30 process starts on a short, high-resolution clip.
                gpu_sample = sample
                if duration <= CUDA_PASS_MAX_SECONDS and duration * probe['fps'] <= CUDA_PASS_MAX_FRAMES:
                    gpu_sample = _frames_in_one_pass
                decode = ['-threads', '1' if gpu_sample is _frames_by_seeking else '2',
                          *cuda_decode_options(probe, device['id'].split(':')[1])]
                scale = (f'scale_cuda={SCRUB_FRAME_WIDTH}:{SCRUB_FRAME_HEIGHT}:force_original_aspect_ratio=increase:'
                         f'reset_sar=1:format=yuv420p,hwdownload,format=yuv420p,'
                         f'crop={SCRUB_FRAME_WIDTH}:{SCRUB_FRAME_HEIGHT},format=rgb24')
                try:
                    frames = gpu_sample(source, duration, decode, scale, cuda_environment(device))
                    if gpu_sample is _frames_by_seeking and len(frames) < SCRUB_FRAMES:
                        frames = []
                except (OSError, subprocess.SubprocessError):
                    pass
        if not frames:
            frames = sample(source, duration, software_decode_options(probe, threads), FRAME_FILTER, None)
    except subprocess.CalledProcessError as error:
        logger.warning('Scrub sprite failed for %s: %s', full_path.name, (error.stderr or b'').decode(errors='replace').strip()[-300:])
        return False
    except subprocess.TimeoutExpired:
        logger.warning('Scrub sprite timed out for %s', full_path.name)
        return False
    if not frames:
        return False
    _save_sheet(frames, output)
    return True


def _run_job(full_path: Path, cache_identity: str, output: Path) -> None:
    key = str(output)
    try:
        if not output.exists() and not _render(full_path, cache_identity, output):
            with _lock:
                _failed_until[key] = time.monotonic() + FAILURE_RETRY_SECONDS
    except Exception:
        logger.exception('Scrub sprite job crashed for %s', full_path.name)
        with _lock:
            _failed_until[key] = time.monotonic() + FAILURE_RETRY_SECONDS


def _worker_main() -> None:
    global _active_key
    while True:
        with _lock:
            while not _on_demand_pending and not _warmup_pending:
                _cond.wait()
            job: tuple[Path, str, Path] | None = None
            key: str | None = None
            while _on_demand_queue and job is None:
                candidate = _on_demand_queue.popleft()
                job = _on_demand_pending.pop(candidate, None)
                if job is not None:
                    key = candidate
            while _warmup_queue and job is None:
                candidate = _warmup_queue.popleft()
                job = _warmup_pending.pop(candidate, None)
                if job is not None:
                    key = candidate
            if job is None:
                continue
            _active_key = key
        try:
            _run_job(*job)
        finally:
            with _lock:
                _active_key = None


def _ensure_worker_started() -> None:
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    threading.Thread(target=_worker_main, name='scrub-sprite', daemon=True).start()


def _queue(full_path: Path, cache_identity: str, *, priority: str) -> bool:
    """Queue a sheet. Return False when it recently failed and should not retry yet."""
    output = scrub_sprite_cache_path_for_identity(cache_identity)
    key = str(output)
    with _lock:
        if _failed_until.get(key, 0) > time.monotonic():
            return False
        _failed_until.pop(key, None)
        if key == _active_key:
            return True
        if priority == 'on_demand':
            if key in _on_demand_pending:
                return True
            if len(_on_demand_pending) >= ON_DEMAND_MAX_PENDING:
                return True
            _warmup_pending.pop(key, None)
            _on_demand_pending[key] = (full_path, cache_identity, output)
            _on_demand_queue.append(key)
        else:
            if key in _on_demand_pending or key in _warmup_pending:
                return True
            if len(_warmup_pending) >= WARMUP_MAX_PENDING:
                return True
            _warmup_pending[key] = (full_path, cache_identity, output)
            _warmup_queue.append(key)
        _ensure_worker_started()
        _cond.notify()
    return True


def queue_scrub_sprite_warmup(full_path: Path | None, cache_identity: str | None) -> bool:
    """Queue a sheet for a newly added video version."""
    if not cache_identity or not full_path or full_path.suffix.lower() not in VIDEO_EXTENSIONS or not full_path.exists():
        return False
    sprite = scrub_sprite_cache_path_for_identity(cache_identity)
    if sprite.exists() and sprite.stat().st_size > 0:
        return False
    return _queue(full_path, cache_identity, priority='warmup')


def scrub_sprite_response(full_path: Path | None, cache_identity: str | None, *, request=None):
    """Serve the cached sheet, or start making it and answer 202."""
    if not cache_identity or not full_path or full_path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=404, detail='No scrub preview for this media')
    sprite = scrub_sprite_cache_path_for_identity(cache_identity)
    if sprite.exists() and sprite.stat().st_size > 0:
        return cached_file_response(
            sprite,
            request=request,
            media_type=cached_image_media_type(sprite),
            headers={'Cache-Control': 'private, max-age=31536000, immutable'},
        )
    if not full_path.exists():
        raise HTTPException(status_code=404, detail='Media file not found')
    if not _queue(full_path, cache_identity, priority='on_demand'):
        raise HTTPException(status_code=404, detail='Scrub preview is not available for this media')
    return Response(status_code=202, headers={'Cache-Control': 'no-store', 'Retry-After': '2'})


def queue_scrub_sprites_for_assets(media_asset_ids: list[str]) -> int:
    """Queue sheets for versions that were just added. Runs off the request path."""
    from app.db import SessionLocal
    from app.models import MediaAsset
    from app.services.media_resolution import resolve_media_asset_path

    ids = list(dict.fromkeys(asset_id for asset_id in media_asset_ids if asset_id))
    if not ids:
        return 0
    queued = 0
    db = SessionLocal()
    try:
        for asset in db.query(MediaAsset).filter(MediaAsset.id.in_(ids)).all():
            try:
                full_path, cache_identity, _scope = resolve_media_asset_path(asset, db=db)
                queued += queue_scrub_sprite_warmup(full_path, cache_identity)
            except Exception:
                logger.exception('Could not queue scrub sprite for media asset %s', asset.id)
        db.commit()
    finally:
        db.close()
    return queued
