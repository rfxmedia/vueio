"""Processing preference and execution, with CPU as the unchanged default."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from app.config import get_settings
from app.services.host_updates import host_request_json
from app.services.media_encoding import build_command, cuda_video_inputs, hardware_devices, check_device

_lock = threading.Condition()
_devices = None
_checked_at = None
_activity = deque(maxlen=12)
_checking = False
_check_error = ''


def preferences():
    result = {'mode': 'cpu', 'device': '', 'device_location': '', 'auto_cleanup_previews': True}
    try:
        path = get_settings().DATA_DIR / 'media-processing.json'
        if path.stat().st_size > 4096:
            raise ValueError('Invalid processing settings.')
        data = json.loads(path.read_text())
        if data.get('mode') in {'cpu', 'gpu'} and isinstance(data.get('device'), str):
            result.update(mode=data['mode'], device=data['device'])
            location = data.get('device_location', '')
            if isinstance(location, str) and len(location) <= 80:
                result['device_location'] = location
        # Older installations have no cleanup preference. Invalid settings must
        # not accidentally enable deletion after an administrator disabled it.
        result['auto_cleanup_previews'] = data.get('auto_cleanup_previews', True) is True
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        result['auto_cleanup_previews'] = False
    return result


def processing_status():
    with _lock:
        pref = preferences()
        selected = selected_device(pref)
        if selected:
            pref['device'] = selected['id']
        return {**pref, 'devices': _devices or [], 'checked_at': _checked_at, 'checking': _checking,
                'check_error': _check_error, 'activity': [dict(item) for item in _activity],
                'native_mac': bool(get_settings().VUEIO_UPDATER_URL)}


def selected_device(pref):
    if pref['mode'] != 'gpu':
        return None
    # Render-node and NVIDIA indices can change after a restart. New selections
    # retain their PCI location instead of silently choosing a different card.
    key = 'location' if pref.get('device_location') else 'id'
    identity = pref.get('device_location') or pref['device']
    return next((item for item in (_devices or []) if item['encoding'] and item.get(key) == identity), None)


def verify_hardware(*, background=False):
    global _checking, _check_error
    with _lock:
        if _checking:
            if not background:
                _lock.wait_for(lambda: not _checking)
            return processing_status()
        _checking = True
        _check_error = ''
    if background:
        try:
            threading.Thread(target=_verify_hardware, name='media-hardware-check', daemon=True).start()
        except RuntimeError:
            with _lock:
                _checking = False
                _lock.notify_all()
            raise HTTPException(503, 'Hardware check could not start. Try again.') from None
        return processing_status()
    return _verify_hardware()


def cuda_environment(device):
    # The container has a read-only root and can run under any installation UID.
    # Share the driver's compiled kernels between the check and preview processes.
    if not device or not device['id'].startswith('nvenc:') or 'CUDA_CACHE_PATH' in os.environ:
        return None
    cache = get_settings().cache_dir / 'cuda'
    try:
        cache.mkdir(mode=0o700, exist_ok=True)
    except OSError:
        return None
    return {**os.environ, 'CUDA_CACHE_PATH': str(cache.resolve())}


def _verify_hardware():
    global _devices, _checked_at, _checking, _check_error
    try:
        if get_settings().VUEIO_UPDATER_URL:
            result = host_request_json('POST', '/media/check', {}, timeout=45)
            devices = result.get('devices', [])
        else:
            devices = [check_device(device, env=cuda_environment(device)) for device in hardware_devices()]
        if not isinstance(devices, list) or len(devices) > 16:
            raise ValueError('Invalid hardware status.')
        for device in devices:
            if not isinstance(device, dict) or any(not isinstance(device.get(key), str) for key in ('id', 'name', 'encoder', 'message')) or any(type(device.get(key)) is not bool for key in ('encoding', 'thumbnails')):
                raise ValueError('Invalid hardware result.')
            capabilities = device.get('capabilities')
            if (not isinstance(capabilities, dict) or set(capabilities) != {'thumbnail', 'mp4', 'hls', 'comparison', 'comparison_export'}
                    or any(type(value) is not bool for value in capabilities.values())):
                raise ValueError('Update the host helper to check every preview task.')
        with _lock:
            _devices, _checked_at = devices, time.time()
    except Exception:
        with _lock:
            _devices, _checked_at = [], None
            _check_error = 'Hardware could not be checked. Wait for active jobs to finish, then try again. Check that the host helper is up to date.'
    finally:
        with _lock:
            _checking = False
            _lock.notify_all()
    return processing_status()


def save_preferences(mode=None, device='', *, auto_cleanup_previews=None):
    with _lock:
        if mode == 'gpu' and (_checking or not any(item['id'] == device and item['encoding'] for item in (_devices or []))):
            raise HTTPException(409, 'Check the hardware and select a working GPU first.')
        updated = preferences()
        if mode is not None:
            updated.update(mode=mode, device=device if mode == 'gpu' else '')
            selected = next((item for item in (_devices or []) if item['id'] == device), None) if mode == 'gpu' else None
            updated['device_location'] = selected.get('location', '') if selected else ''
        if auto_cleanup_previews is not None:
            updated['auto_cleanup_previews'] = auto_cleanup_previews
        path = get_settings().DATA_DIR / 'media-processing.json'
        temporary = path.with_name(f'.media-processing.{uuid4().hex}.tmp')
        try:
            with temporary.open('x') as handle:
                os.chmod(temporary, 0o600)
                json.dump(updated, handle)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return processing_status()


class RemoteProcess:
    def __init__(self, source, target, recipe):
        self.identity = uuid4().hex
        self.target = Path(target)
        self.staging = self.target.with_name(f'{self.target.stem}.{self.identity}.part{self.target.suffix}')
        if recipe['kind'] == 'hls':
            self.staging.mkdir()
        self.returncode = None
        self.stdout = self
        try:
            inputs = [str(path) for path in source] if recipe['kind'] in ('comparison', 'comparison_export') else str(source)
            host_request_json('POST', '/media/jobs', {'id': self.identity, 'input': inputs, 'output': str(self.staging), 'recipe': recipe}, timeout=30)
        except Exception:
            # An uncertain response must never share an output with the CPU retry.
            try: self.terminate()
            except Exception: pass
            raise

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        result = host_request_json('GET', '/media/jobs/' + self.identity, timeout=30)
        self.returncode = result['returncode']
        self.time_us = result.get('time_us', 0)
        return self.returncode

    def __iter__(self):
        while self.poll() is None:
            yield f'out_time_ms={self.time_us}\n'
            time.sleep(.5)

    def wait(self, timeout=None):
        deadline = time.monotonic() + timeout if timeout is not None else None
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired('native-media', timeout)
            time.sleep(.1)
        if self.returncode == 0 and self.staging.exists():
            if self.target.is_dir(): self.target.rmdir()
            self.staging.replace(self.target)
        elif self.returncode != 0:
            self._cleanup()
        return self.returncode

    def terminate(self):
        host_request_json('POST', '/media/cancel', {'id': self.identity}, timeout=5)
        self.returncode = -15
        self._cleanup()

    def _cleanup(self):
        if self.staging.is_dir():
            for path in self.staging.iterdir(): path.unlink()
            self.staging.rmdir()
        else:
            self.staging.unlink(missing_ok=True)

    kill = terminate


class MediaProcess:
    """Popen-shaped adapter so existing leases, progress and cancellation stay in charge."""
    def __init__(self, source, target, recipe, *, input_streams=()):
        self.source, self.target, self.recipe = source, Path(target), recipe
        self.input_streams = input_streams
        self.cancelled = False
        self.guard = threading.RLock()
        self.process = None
        self.returncode = None
        self.stdout = self
        pref = preferences()
        self.device = selected_device(pref)
        if self.device and not self.device.get('capabilities', {}).get(recipe['kind'], False):
            self.device = None
        self.cuda_inputs = cuda_video_inputs(self.device, recipe, input_streams)
        if (recipe['kind'] == 'thumbnail' and self.device and self.device['id'].startswith('nvenc:')
                and input_streams and input_streams[0].get('cuda_decode') is False):
            self.device = None
        self.entry = {'id': uuid4().hex, 'kind': recipe['kind'], 'processor': 'cpu', 'device': 'CPU', 'state': 'running', 'fallback': pref['mode'] == 'gpu' and not self.device, 'started_at': time.time()}
        with _lock: _activity.appendleft(self.entry)
        try:
            self._start()
        except Exception:
            if not self.device:
                self.entry['state'] = 'failed'
                raise
            self._fallback()

    def _start(self):
        if self.device and get_settings().VUEIO_UPDATER_URL:
            self.process = RemoteProcess(self.source, self.target, self.recipe)
        else:
            cmd = build_command(self.source, self.target, self.recipe, self.device, input_streams=self.input_streams,
                                cuda_inputs=self.cuda_inputs)
            if os.name == 'posix':
                nice = shutil.which('nice')
                if nice:
                    cmd = [nice, '-n', '10', *cmd]
            self.process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, bufsize=1,
                                            env=cuda_environment(self.device) if self.cuda_inputs else None)
        self.entry.update(processor='gpu' if self.device else 'cpu', device=self.device['name'] if self.device else 'CPU')

    def _fallback(self):
        with self.guard:
            if self.cancelled:
                return
            if not self.cuda_inputs or self.recipe['kind'] == 'thumbnail':
                self.device = None
            self.cuda_inputs = ()
            self.entry['fallback'] = True
            if self.target.is_dir():
                # Only this attempt's private staging directory, never a published cache.
                for path in self.target.iterdir():
                    if path.is_file() or path.is_symlink(): path.unlink()
            else:
                self.target.unlink(missing_ok=True)
            try:
                self._start()
            except Exception:
                if self.device:
                    self._fallback()
                else:
                    self.entry['state'] = 'failed'
                    raise

    def __iter__(self):
        while True:
            try:
                yield from self.process.stdout
                code = self.process.wait()
            except Exception:
                try:
                    self.process.terminate()
                    self.process.wait(timeout=2)
                except Exception:
                    if isinstance(self.process, subprocess.Popen):
                        self.process.kill()
                        self.process.wait()
                code = 1
            if code != 0 and self.device and not self.cancelled:
                self._fallback()
                yield 'out_time_ms=0\n'
                continue
            self.returncode = code
            self.entry['state'] = 'cancelled' if self.cancelled else ('complete' if code == 0 else 'failed')
            break

    def poll(self):
        return self.returncode if self.returncode is not None else self.process.poll()

    def wait(self, timeout=None):
        return self.returncode if self.returncode is not None else self.process.wait(timeout=timeout)

    def terminate(self):
        with self.guard:
            self.cancelled = True
            self.entry['state'] = 'cancelled'
            self.process.terminate()

    def kill(self):
        with self.guard:
            self.cancelled = True
            self.entry['state'] = 'cancelled'
            self.process.kill()


def render_thumbnail(source, output, *, width, seek, stream=None):
    process = MediaProcess(source, output, {'kind': 'thumbnail', 'width': width, 'seek': seek}, input_streams=(stream or {},))
    def stop():
        try:
            process.terminate()
            process.wait(timeout=2)
        except Exception:
            try: process.kill()
            except Exception: pass
    timer = threading.Timer(30, stop)
    timer.daemon = True
    timer.start()
    try:
        for _line in process.stdout:
            pass
        return process.wait() == 0 and not process.cancelled
    finally:
        timer.cancel()
