"""Fixed media recipes shared by the engine and the native Mac helper.

Stdlib only. The release ships this exact file to the host; requests select a
recipe, never an executable, shell command, filter graph, or output filename.
"""
from __future__ import annotations

from functools import lru_cache
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def number(value, minimum, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError('Invalid media recipe number.')
    return value


def validate_recipe(recipe):
    if not isinstance(recipe, dict):
        raise ValueError('Invalid media recipe.')
    kind = recipe.get('kind')
    fields = {'thumbnail': {'kind', 'width', 'seek'}, 'mp4': {'kind', 'height'},
              'hls': {'kind', 'variants', 'has_audio', 'gop', 'segment_seconds'},
              'comparison': {'kind', 'rate_n', 'rate_d', 'frames'},
              'comparison_export': {'kind', 'rate_n', 'rate_d', 'frames', 'start_frame', 'width', 'height',
                                    'mode', 'swapped', 'artwork', 'wipe_start', 'wipe_frames', 'freeze', 'stacked'}}
    if kind not in fields or set(recipe) != fields[kind]:
        raise ValueError('Unknown media recipe.')
    if kind == 'thumbnail':
        number(recipe['width'], 320, 3840)
        number(recipe['seek'], 0, 7 * 86400)
    elif kind == 'mp4':
        number(recipe['height'], 0, 4320)
    elif kind in ('comparison', 'comparison_export'):
        for key, maximum in [('rate_n', 240000), ('rate_d', 10000), ('frames', 240 * 86400)]:
            if type(recipe[key]) is not int:
                raise ValueError('Invalid comparison recipe.')
            number(recipe[key], 1, maximum)
        number(recipe['rate_n'] / recipe['rate_d'], 1, 120)
        if kind == 'comparison_export':
            for key, low, high in [('start_frame', 0, 120 * 86400), ('width', 2, 1920), ('height', 2, 1920),
                                   ('wipe_start', 0, recipe['frames']), ('wipe_frames', 2, recipe['frames'])]:
                if type(recipe[key]) is not int:
                    raise ValueError('Invalid export dimensions or timing.')
                number(recipe[key], low, high)
            if (recipe['width'] % 2 or recipe['height'] % 2 or min(recipe['width'], recipe['height']) > 1080
                    or recipe['mode'] not in ('wipe', 'side-by-side')
                    or type(recipe['stacked']) is not bool
                    or (recipe['stacked'] and recipe['mode'] != 'side-by-side')
                    or (recipe['mode'] == 'side-by-side' and recipe['height' if recipe['stacked'] else 'width'] % 4)
                    or type(recipe['swapped']) is not bool or type(recipe['artwork']) is not bool or type(recipe['freeze']) is not bool
                    or recipe['wipe_start'] + recipe['wipe_frames'] > recipe['frames']
                    or recipe['frames'] * recipe['rate_d'] / recipe['rate_n'] > 300):
                raise ValueError('Invalid comparison export.')
    else:
        number(recipe['gop'], 1, 1000)
        number(recipe['segment_seconds'], .1, 10)
        if type(recipe['has_audio']) is not bool or not isinstance(recipe['variants'], list) or not 1 <= len(recipe['variants']) <= 4:
            raise ValueError('Invalid video variants.')
        for variant in recipe['variants']:
            if not isinstance(variant, dict) or set(variant) != {'height', 'bitrate', 'maxrate', 'bufsize', 'audio_bitrate'}:
                raise ValueError('Invalid video variant.')
            number(variant['height'], 2, 4320)
            for key in ('bitrate', 'maxrate', 'bufsize', 'audio_bitrate'):
                if not isinstance(variant[key], str) or not re.fullmatch(r'[1-9][0-9]{0,5}k', variant[key]):
                    raise ValueError('Invalid video bitrate.')
    return recipe


def hardware_devices():
    if sys.platform == 'darwin':
        try:
            name = subprocess.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'], text=True, timeout=3).strip()
        except (OSError, subprocess.SubprocessError):
            name = 'Apple Silicon'
        return [{'id': 'videotoolbox', 'name': name, 'encoder': 'h264_videotoolbox'}]
    devices = []
    # PCI inventory is visible even when a driver or container device mapping
    # is missing. Do not mistake an installed card for a usable encoder.
    inventory = {}
    try:
        rows = subprocess.check_output(['lspci', '-D', '-nn'], text=True, timeout=3)
        for row in rows.splitlines():
            match = re.fullmatch(r'([0-9a-f:.]+) .*\[030[02]\]: (.+) \[(1002|10de|8086):[0-9a-f]{4}\].*', row)
            if match:
                address, name, vendor = match.groups()
                inventory[address] = (name, vendor)
    except (OSError, subprocess.SubprocessError):
        pass
    available = set()
    for path in sorted(Path('/dev/dri').glob('renderD*')):
        if not re.fullmatch(r'renderD[0-9]+', path.name):
            continue
        device_path = Path('/sys/class/drm') / path.name / 'device'
        try:
            vendor = (device_path / 'vendor').read_text().strip()
        except OSError:
            continue
        if vendor not in {'0x1002', '0x8086'}:
            continue
        name = 'AMD Radeon' if vendor == '0x1002' else 'Intel graphics'
        address = device_path.resolve().name
        name = inventory.get(address, (name, ''))[0]
        available.add(address)
        devices.append({'id': f'vaapi:{path.name}', 'name': name, 'encoder': 'h264_vaapi', 'location': address})
    try:
        rows = subprocess.check_output(['nvidia-smi', '--query-gpu=index,name,pci.bus_id', '--format=csv,noheader'], text=True, timeout=3)
        for row in rows.splitlines():
            index, name, address = (item.strip() for item in row.split(',', 2))
            address = address.lower()[-12:]
            if re.fullmatch(r'[0-9]{1,2}', index.strip()):
                available.add(address)
                devices.append({'id': f'nvenc:{index}', 'name': name, 'encoder': 'h264_nvenc', 'location': address})
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    for address, (name, vendor) in inventory.items():
        if address not in available:
            isolated = (Path('/sys/bus/pci/devices') / address / 'driver').resolve().name == 'vfio-pci'
            devices.append({'id': f'unavailable:{address}', 'name': name, 'location': address,
                            'encoder': 'h264_nvenc' if vendor == '10de' else 'h264_vaapi',
                            'unavailable': True,
                            'message': ('This GPU is reserved for a virtual machine. Make it available to apps in the host settings first.'
                                        if isolated else 'Enable the NVIDIA driver and NVIDIA Container Toolkit on the host, then restart Vueio.'
                                        if vendor == '10de' else 'Enable the graphics driver and render-device access on the host, then restart Vueio.')})
    return devices[:16]


def device_options(device):
    identity = device['id'] if device else 'cpu'
    if identity == 'videotoolbox':
        return [], 'h264_videotoolbox'
    if re.fullmatch(r'vaapi:renderD[0-9]+', identity):
        return ['-vaapi_device', '/dev/dri/' + identity.split(':')[1]], 'h264_vaapi'
    if re.fullmatch(r'nvenc:[0-9]{1,2}', identity):
        return [], 'h264_nvenc'
    if identity == 'cpu':
        return [], 'libx264'
    raise ValueError('Invalid processing device.')


def _ffmpeg_threads():
    return min(4, max(1, (os.cpu_count() or 4) // 2))


@lru_cache(maxsize=4)
def _ffmpeg_has_libwebp(ffmpeg_bin='ffmpeg'):
    try:
        output = subprocess.check_output(
            [ffmpeg_bin, '-hide_banner', '-encoders'],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return ' libwebp ' in output
    except (OSError, subprocess.SubprocessError):
        return False


def _thumbnail_output_options(width, *, ffmpeg_bin='ffmpeg'):
    if _ffmpeg_has_libwebp(ffmpeg_bin):
        quality = '84' if width >= 1280 else '80'
        return ['-c:v', 'libwebp', '-quality', quality, '-compression_level', '4', '-f', 'webp']
    return ['-q:v', '4' if width >= 1280 else '5']


def encoder_options(device, *, index=None, quality=23):
    _, encoder = device_options(device)
    suffix = f':v:{index}' if index is not None else ':v'
    result = [f'-c{suffix}', encoder]
    if encoder == 'libx264':
        return result + [f'-preset{suffix}', 'fast', f'-crf{suffix}', str(quality)]
    if encoder == 'h264_videotoolbox':
        return result + ['-allow_sw', '0', f'-q{suffix}', '75' if quality <= 18 else '68' if quality <= 20 else '65']
    if encoder == 'h264_nvenc':
        return result + [f'-gpu{suffix}', device['id'].split(':')[1], f'-preset{suffix}', 'p4', f'-cq{suffix}', str(quality)]
    return result + [f'-qp{suffix}', str(quality)]


def can_decode_on_cuda(stream):
    """Use native NVDEC for supported progressive video with ordinary orientation."""
    if not stream or stream.get('field_order') not in (None, 'unknown', 'progressive'):
        return False
    if any('displaymatrix' in side or side.get('rotation') for side in stream.get('side_data_list', [])):
        return False
    codec, pixels = stream.get('codec_name'), stream.get('pix_fmt')
    if codec == 'hevc' and pixels in ('yuv444p', 'yuv444p10le', 'yuv444p12le'):
        return True
    if codec in ('hevc', 'vp9') and pixels == 'yuv420p12le':
        return True
    if codec in ('hevc', 'av1', 'vp9') and pixels == 'yuv420p10le':
        return True
    return pixels == 'yuv420p' and codec in ('h264', 'hevc', 'av1', 'vp9', 'vp8', 'mpeg1video', 'mpeg2video', 'vc1')


def cuda_video_inputs(device, recipe, streams):
    if not device or not device['id'].startswith('nvenc:') or device.get('cuda_frames') is False:
        return ()
    # Comparison geometry uses square pixels. Preserve its two-step aspect
    # correction for anamorphic inputs, including when the other pane uses CUDA.
    paired = recipe['kind'] in ('comparison', 'comparison_export')
    return tuple(i for i, stream in enumerate(streams) if stream.get('cuda_decode')
                 and (not paired or (stream.get('sample_aspect_ratio') in (None, 'N/A', '0:1', '1:1')
                                     and not (stream['width'] % 2 or stream['height'] % 2))))


def software_decode_options(stream, threads):
    if stream.get('codec_name') == 'prores':
        # Decode slices in parallel without buffering one large frame per thread.
        return ['-threads:a', str(threads), '-thread_type:v:0', 'slice', '-threads:v:0', '0']
    return ['-threads', str(threads)]


def cuda_decode_options(stream, device_name):
    # FFmpeg otherwise prefers the software-only libdav1d decoder for AV1.
    return ['-c:v:0', stream['codec_name'], '-hwaccel:v:0', 'cuda',
            '-hwaccel_device:v:0', device_name, '-hwaccel_output_format:v:0', 'cuda']


def thumbnail_decode_options(device):
    if not device:
        return [], ''
    identity = device['id']
    if identity == 'videotoolbox':
        options = ['-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld']
    elif identity.startswith('vaapi:'):
        options = ['-hwaccel', 'vaapi', '-hwaccel_device', '/dev/dri/' + identity.split(':')[1], '-hwaccel_output_format', 'vaapi']
    elif identity.startswith('nvenc:'):
        options = ['-hwaccel', 'cuda', '-hwaccel_device', identity.split(':')[1], '-hwaccel_output_format', 'cuda']
    else:
        raise ValueError('Invalid thumbnail device.')
    # Explicit hardware frames: unsupported input cannot silently count as GPU.
    return options, 'hwdownload,format=nv12,'


def build_command(input_path, output_path, recipe, device=None, *, audio_input_path=None, input_streams=(), cuda_inputs=None, ffmpeg_bin='ffmpeg'):
    validate_recipe(recipe)
    prefix, encoder = device_options(device)
    cmd = ['ffmpeg', '-hide_banner', '-nostdin', '-nostats', '-loglevel', 'error', '-y', *prefix]
    kind = recipe['kind']

    if cuda_inputs is None:
        cuda_inputs = cuda_video_inputs(device, recipe, input_streams)
    if cuda_inputs or (encoder == 'h264_nvenc' and kind in ('comparison', 'comparison_export')):
        cmd += ['-init_hw_device', 'cuda=preview:' + device['id'].split(':')[1]]

    def decoder_options(index, default):
        if index in cuda_inputs:
            return ['-threads', str(default), *cuda_decode_options(input_streams[index], 'preview')]
        return software_decode_options(input_streams[index] if index < len(input_streams) else {}, default)

    if kind in ('comparison', 'comparison_export'):
        if not isinstance(input_path, (list, tuple)) or len(input_path) != 2 + int(recipe.get('artwork', False)):
            raise ValueError('Invalid comparison inputs.')
        for index, source in enumerate(input_path[:2]):
            cmd += [*decoder_options(index, 2), '-protocol_whitelist', 'file,pipe', '-format_whitelist',
                    'mov,matroska,webm,avi,mxf,mpegvideo,mpegts', '-i', str(source)]
    def can_stack_on_cuda(width, height):
        # CUDA padding changes the sample aspect ratio of letterboxed panes.
        # Keep software composition for those panes to preserve their framing.
        return len(cuda_inputs) == 2 and all(stream['width'] * height == stream['height'] * width
                                             for stream in input_streams[:2])

    def fitted_pane(index, width, height, *, wipe=False, export=False):
        stream = input_streams[index] if index < len(input_streams) else {}
        square = (stream.get('sample_aspect_ratio') == '1:1' and stream.get('width', 1) % 2 == 0
                  and stream.get('height', 1) % 2 == 0)
        gpu = index in cuda_inputs
        scale = 'scale_cuda' if gpu else 'scale'
        options = ':flags=lanczos' if export else ''
        if gpu:
            options = ':format=yuv420p:interp_algo=' + ('lanczos' if export else 'bicubic')
        normalize = '' if gpu or (square and not export) else 'scale=ceil(iw*sar/2)*2:ih,'
        fit = (f'{scale}=-2:{height}{options},setsar=1' if wipe else
               f'{scale}={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2{options}')
        if gpu and not cuda_stack:
            fit += ',hwdownload,format=yuv420p'
        if wipe:
            fit += f",crop='min(iw,{width})':{height}:(iw-ow)/2:0"
        if not cuda_stack:
            fit += f',pad={width}:{height}:(ow-iw)/2:(oh-ih)/2'
        return f'{normalize}setsar=1,{fit}'

    def stack_panes(width, height, stacked):
        if cuda_stack:
            x, y = (0, height) if stacked else (width, 0)
            w, h = width + x, height + y
            # CUDA frame pools align buffers to 32 pixels. Use only the visible
            # canvas when overlay makes a writable copy of a repeated frame.
            return (f'[v0]pad_cuda={w}:{h}:0:0[canvas];[canvas][v1]overlay_cuda={x}:{y},'
                    f'crop={w}:{h}:0:0,scale_cuda={w}:{h}:format=nv12:interp_algo=nearest:passthrough=0,setsar=1')
        return '[v0][v1]' + ('vstack' if stacked else 'hstack') + '=inputs=2'

    if kind == 'comparison_export':
        rate = f"{recipe['rate_n']}/{recipe['rate_d']}"
        width, height = recipe['width'], recipe['height']
        pane_width = width // 2 if recipe['mode'] == 'side-by-side' and not recipe['stacked'] else width
        pane_height = height // 2 if recipe['stacked'] else height
        cuda_stack = recipe['mode'] == 'side-by-side' and not recipe['artwork'] and can_stack_on_cuda(pane_width, pane_height)
        duration = recipe['frames'] * recipe['rate_d'] / recipe['rate_n']
        if recipe['artwork']:
            cmd += ['-protocol_whitelist', 'file,pipe', '-format_whitelist', 'png_pipe', '-i', str(input_path[2])]
        graph = []
        for index in range(2):
            source_frames = 1 if recipe['freeze'] else recipe['frames']
            # Select first, then resize one picture for a freeze. Repeating that
            # picture does not decode or scale the rest of the source footage.
            hold = f',tpad=stop_mode=clone:stop={recipe["frames"] - 1}' if recipe['freeze'] else ''
            fit = fitted_pane(index, pane_width, pane_height, wipe=recipe['mode'] == 'wipe', export=True)
            pixels = '' if cuda_stack else ',format=yuv420p'
            graph.append(
                f'[{index}:v:0]setpts=PTS-STARTPTS,fps={rate}:start_time=0:round=near,'
                f'tpad=stop_mode=clone:stop_duration=1,trim=start_frame={recipe["start_frame"]}:'
                f'end_frame={recipe["start_frame"] + source_frames},setpts=PTS-STARTPTS,'
                f'{fit}{pixels}{hold}[v{index}]'
            )
        if recipe['mode'] == 'side-by-side':
            graph.append(stack_panes(pane_width, pane_height, recipe['stacked']) + '[base]')
        else:
            progress = f'clip((N-1-{recipe["wipe_start"]})/{recipe["wipe_frames"] - 1},0,1)'
            eased = f'({progress}*{progress}*(3-2*{progress}))'
            graph.append(f"[v0][v1]blend=all_expr='if(lt(X,W*{eased}),B,A)':shortest=1[base]")
        if recipe['artwork']:
            switch_time = math.ceil(recipe['wipe_start'] + (recipe['wipe_frames'] - 1) / 2) * recipe['rate_d'] / recipe['rate_n']
            graph += ['[2:v:0]format=rgba,split=2[a0][a1]',
                      f'[a0]crop={width}:{height}:0:0[before]', f'[a1]crop={width}:{height}:0:{height}[after]',
                      f"[base][before]overlay=0:0:enable='lt(t,{switch_time:.9f})'[branded]",
                      f"[branded][after]overlay=0:0:enable='gte(t,{switch_time:.9f})'[composed]"]
        else:
            graph.append('[base]null[composed]')
        final_format = 'null' if cuda_stack else 'format=nv12,hwupload' if encoder == 'h264_vaapi' else 'format=yuv420p'
        graph.append(f'[composed]{final_format}[out]')
        return cmd + ['-filter_complex_threads', '2', '-filter_complex', ';'.join(graph), '-map', '[out]', '-an',
                      '-map_metadata', '-1', '-map_chapters', '-1',
                      *encoder_options(device, quality=18), '-threads', '2', '-maxrate', '20M', '-bufsize', '20M',
                      '-frames:v', str(recipe['frames']), '-t', str(duration), '-movflags', '+faststart',
                      '-progress', 'pipe:1', '-f', 'mp4', str(output_path)]
    if kind == 'comparison':
        cuda_stack = can_stack_on_cuda(1920, 1080)
        rate = f"{recipe['rate_n']}/{recipe['rate_d']}"
        duration = recipe['frames'] * recipe['rate_d'] / recipe['rate_n']
        graph = []
        for index in range(2):
            fit = fitted_pane(index, 1920, 1080)
            graph.append(
                f'[{index}:v:0]setpts=PTS-STARTPTS,{fit},fps={rate}:start_time=0:round=near,'
                f'tpad=stop_mode=clone:stop_duration={duration:.9f},trim=end_frame={recipe["frames"]}[v{index}]'
            )
        upload = ',format=nv12,hwupload' if encoder == 'h264_vaapi' else ''
        graph.append(stack_panes(1920, 1080, False) + upload + '[out]')
        return cmd + ['-filter_complex_threads', '2', '-filter_complex', ';'.join(graph),
                      '-map', '[out]', '-map', '0:a:0?', *encoder_options(device, quality=18),
                      '-threads', '2', '-maxrate', '12M', '-bufsize', '12M',
                      '-g', str(round(recipe['rate_n'] / recipe['rate_d'])), '-bf', '0' if encoder == 'h264_vaapi' else '2',
                      *([] if encoder == 'h264_vaapi' or cuda_stack else ['-pix_fmt', 'yuv420p']),
                      '-frames:v', str(recipe['frames']), '-t', str(duration),
                      '-c:a', 'aac', '-b:a', '128k', '-af', 'asetpts=PTS-STARTPTS',
                      '-movflags', '+faststart', '-progress', 'pipe:1', '-f', 'mp4', str(output_path)]
    if kind == 'thumbnail':
        width = int(recipe['width'])
        seek = ['-ss', str(recipe['seek'])] if recipe['seek'] > 0 else []
        thumb_out = _thumbnail_output_options(width, ffmpeg_bin=ffmpeg_bin)
        if cuda_inputs:
            return cmd + decoder_options(0, 1) + seek + ['-i', str(input_path), '-frames:v', '1', '-vf',
                f'scale_cuda={width}:-2:reset_sar=1:format=yuv420p,hwdownload,format=yuv420p', *thumb_out, str(output_path)]
        decode, download = thumbnail_decode_options(device)
        if not device and input_streams and input_streams[0].get('codec_name') == 'prores':
            decode = software_decode_options(input_streams[0], 1)
        return cmd + decode + seek + ['-i', str(input_path), '-frames:v', '1', '-vf',
                              f'{download}scale=ceil(iw*sar/2)*2:ih,setsar=1,scale={width}:-2,format=yuv420p', *thumb_out, str(output_path)]
    # Independent readers keep audio demand from buffering the much larger
    # video packets ahead of the encoder on long, high-bitrate source files.
    # Each stream is still decoded once, with its original timestamps.
    thread_count = _ffmpeg_threads()
    threads = str(thread_count)
    separate_audio = kind == 'mp4' or recipe.get('has_audio', False)
    cmd += ['-filter_threads', threads, '-filter_complex_threads', threads, *decoder_options(0, thread_count)]
    if separate_audio:
        cmd += ['-an']
    if kind == 'hls':
        cmd += ['-fflags', '+genpts']
    cmd += ['-i', str(input_path)]
    if separate_audio:
        cmd += ['-vn', '-threads', '1', '-i', str(audio_input_path or input_path)]
    upload = ',format=nv12,hwupload' if encoder == 'h264_vaapi' else ''
    source_stream = input_streams[0] if input_streams else {}
    source_height = int(source_stream.get('height') or 0)
    source_width = int(source_stream.get('width') or 0)
    source_sar = source_stream.get('sample_aspect_ratio')
    square_even_source = (
        source_height > 0
        and source_width > 0
        and source_width % 2 == 0
        and source_sar in (None, '', 'N/A', '0:1', '1:1')
    )

    def needs_scale(height):
        if not height:
            return False
        if square_even_source and source_height == height:
            return False
        return True

    def preview_scale(height, algorithm):
        if cuda_inputs:
            size = f'-2:{height}' if needs_scale(height) else 'iw:ih'
            return f'scale_cuda={size}:format=nv12:interp_algo={algorithm}'
        return (f'scale=-2:{height}:flags={algorithm}' if needs_scale(height) else 'null') + upload

    if kind == 'mp4':
        cmd += ['-map', '0:v:0', '-map', '1:a:0?', *encoder_options(device), '-threads:v', threads]
        if encoder == 'h264_nvenc' and not cuda_inputs:
            cmd += ['-pix_fmt', 'yuv420p']
        height = int(recipe['height'])
        if needs_scale(height) or upload or cuda_inputs:
            cmd += ['-vf', preview_scale(height, 'bicubic')]
        return cmd + ['-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', '-progress', 'pipe:1', '-f', 'mp4', str(output_path)]
    variants, audio = recipe['variants'], recipe['has_audio']
    segment = f"{recipe['segment_seconds']:.3f}".rstrip('0').rstrip('.')
    if len(variants) > 1:
        graph = [f"[0:v:0]split={len(variants)}" + ''.join(f'[vsplit{i}]' for i in range(len(variants)))]
        graph += [f"[vsplit{i}]{preview_scale(int(v['height']), 'lanczos')}[vout{i}]" for i, v in enumerate(variants)]
        cmd += ['-filter_complex', ';'.join(graph)]
        for i in range(len(variants)):
            cmd += ['-map', f'[vout{i}]'] + (['-map', '1:a:0?'] if audio else [])
    else:
        cmd += ['-map', '0:v:0'] + (['-map', '1:a:0?'] if audio else [])
    gop = int(recipe['gop'])
    # FFmpeg's NVENC wrapper uses zero for an all-intra stream.
    if encoder == 'h264_nvenc' and gop == 1:
        gop = 0
    bf = '2' if encoder == 'libx264' else '0'
    for i, variant in enumerate(variants):
        cmd += encoder_options(device, index=i, quality=20)
        cmd += [f'-threads:v:{i}', threads]
        cmd += [f'-profile:v:{i}', 'high', f'-g:v:{i}', str(gop), f'-bf:v:{i}', bf,
                f'-force_key_frames:v:{i}', f'expr:gte(t,n_forced*{segment})', f'-b:v:{i}', variant['bitrate'],
                f'-maxrate:v:{i}', variant['maxrate'], f'-bufsize:v:{i}', variant['bufsize']]
        if encoder == 'libx264':
            cmd += [f'-pix_fmt:v:{i}', 'yuv420p', f'-sc_threshold:v:{i}', '0', f'-keyint_min:v:{i}', str(int(recipe['gop']))]
        elif encoder != 'h264_vaapi' and not cuda_inputs:
            cmd += [f'-pix_fmt:v:{i}', 'yuv420p']
        if len(variants) == 1:
            variant_height = int(variant['height'])
            if needs_scale(variant_height) or upload or cuda_inputs:
                cmd += [f'-vf:v:{i}', preview_scale(variant_height, 'lanczos')]
        if audio:
            cmd += [f'-c:a:{i}', 'aac', f'-b:a:{i}', variant['audio_bitrate'], f'-ac:a:{i}', '2', f'-ar:a:{i}', '48000']
    output_path = Path(output_path)
    return cmd + ['-muxdelay', '0', '-muxpreload', '0', '-avoid_negative_ts', 'make_zero', '-f', 'hls',
                  '-hls_time', segment, '-hls_playlist_type', 'vod', '-hls_flags', 'independent_segments',
                  '-master_pl_name', 'master.m3u8', '-var_stream_map', ' '.join(f'v:{i},a:{i}' if audio else f'v:{i}' for i in range(len(variants))),
                  '-hls_segment_filename', str(output_path / 'segment_%v_%03d.ts'), '-progress', 'pipe:1', str(output_path / 'variant_%v.m3u8')]


def check_device(device, *, env=None):
    capabilities = dict.fromkeys(('thumbnail', 'mp4', 'hls', 'comparison', 'comparison_export'), False)
    result = {**device, 'encoding': False, 'thumbnails': False, 'capabilities': capabilities,
              'message': device.get('message', 'Hardware check failed. Check the host driver and GPU access. CPU remains available.')}
    if device.get('unavailable'):
        return result
    try:
        with tempfile.TemporaryDirectory(prefix='vueio-hardware-') as temporary:
            source = Path(temporary) / 'sample.mp4'
            # Exercise the production recipes, including dual HLS streams and
            # wide comparisons. A tiny encoder-only check misses these limits.
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                   '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=24', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
                   '-t', '0.333333', '-c:v', 'libx264', '-threads', '1', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(source)]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6, check=True)
            timing = {'rate_n': 24, 'rate_d': 1, 'frames': 8}
            recipes = [
                {'kind': 'mp4', 'height': 1080},
                {'kind': 'hls', 'variants': [dict(height=height, bitrate='4000k', maxrate='5000k', bufsize='8000k', audio_bitrate='128k')
                                           for height in (1080, 720)], 'has_audio': True, 'gop': 24, 'segment_seconds': 1},
                {'kind': 'comparison', **timing},
                {'kind': 'comparison_export', **timing, 'start_frame': 0, 'width': 1080, 'height': 1440,
                 'mode': 'wipe', 'swapped': False, 'artwork': False, 'wipe_start': 0, 'wipe_frames': 8, 'freeze': False, 'stacked': False},
                {'kind': 'thumbnail', 'seek': 0, 'width': 320},
            ]
            for recipe in recipes:
                kind = recipe['kind']
                target = Path(temporary) / (kind + ('.jpg' if kind == 'thumbnail' else '.mp4'))
                if kind == 'hls':
                    target.mkdir()
                inputs = [source, source] if kind in ('comparison', 'comparison_export') else source
                if kind == 'mp4' and device['id'].startswith('nvenc:'):
                    # Load the resize kernels before accepting the first preview.
                    # Encoding remains available if this driver only supports NVENC.
                    try:
                        stream = {'codec_name': 'h264', 'cuda_decode': True}
                        check = build_command(source, target, recipe, device, input_streams=(stream,))
                        run = subprocess.run(check, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, timeout=30)
                        result['cuda_frames'] = run.returncode == 0 and target.is_file() and target.stat().st_size > 0
                    except (OSError, subprocess.SubprocessError):
                        result['cuda_frames'] = False
                    if result['cuda_frames']:
                        capabilities[kind] = True
                        continue
                try:
                    run = subprocess.run(build_command(inputs, target, recipe, device),
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6)
                    output = target / 'master.m3u8' if kind == 'hls' else target
                    capabilities[kind] = run.returncode == 0 and output.is_file() and output.stat().st_size > 0
                except (OSError, subprocess.SubprocessError):
                    pass
            result['encoding'] = any(value for kind, value in capabilities.items() if kind != 'thumbnail')
            result['thumbnails'] = capabilities['thumbnail']
            if all(capabilities.values()):
                result['message'] = 'All preview checks passed. Unsupported source formats still use CPU.'
            elif result['encoding']:
                result['message'] = 'Some preview checks passed. Other tasks will use CPU automatically.'
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return result


def open_beneath(root, relative, *, directory=False, create=False):
    """Walk with directory descriptors. Refuse symlinks, including race swaps."""
    parts = relative.split('/')
    if not parts or any(part in {'', '.', '..'} or '\x00' in part for part in parts):
        raise ValueError('Invalid media path.')
    descriptor = os.dup(root) if isinstance(root, int) else os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            flags = os.O_NOFOLLOW | os.O_NONBLOCK
            flags |= (os.O_WRONLY | os.O_CREAT | os.O_EXCL) if last and create else os.O_RDONLY
            if not last or directory:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, 0o600, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        info = os.fstat(descriptor)
        if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            raise ValueError('Not a media file or directory.')
        result, descriptor = descriptor, None
        return result
    finally:
        if descriptor is not None:
            os.close(descriptor)


class NativeMedia:
    """Mac-only jobs behind the existing authenticated host bridge.

    FFmpeg writes only in a host-private temporary directory. Completed files
    are copied through no-follow descriptors into an empty engine staging path.
    The engine still owns authorization, cancellation and atomic publication.
    """
    def __init__(self, host):
        self.host = host
        self.jobs = {}
        self.devices = None

    def check(self):
        if sys.platform != 'darwin':
            raise ValueError('Native media processing is available on Mac only.')
        if any(job['finished'] is None for job in self.jobs.values()):
            raise ValueError('Wait for current native media jobs before checking hardware.')
        self.devices = [check_device(device) for device in hardware_devices()]
        return {'devices': self.devices}

    def input_descriptor(self, raw, config):
        if not isinstance(raw, str) or len(raw) > 4096:
            raise ValueError('Invalid media path.')
        if raw.startswith('/app/data/'):
            relative = raw[len('/app/data/'):]
            if relative.split('/')[0] not in {'projects', 'comment_attachments', 'cache'}:
                raise ValueError('Not a media location.')
            return open_beneath(config['VUEIO_DATA_PATH'], relative)
        match = re.fullmatch(r'/storage/root-([0-9]{3})/(.+)', raw)
        if not match:
            raise ValueError('Not a connected media location.')
        record = self.host.home / 'storage.d' / (match[1] + '.root')
        if record.is_symlink() or record.stat().st_size > 8192:
            raise ValueError('Invalid storage record.')
        _, root, mode, marker = record.read_text().splitlines()
        if mode not in {'ro', 'rw'}:
            raise ValueError('Invalid storage mode.')
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = open_beneath(root_fd, '.vueio-storage-id')
            try:
                if os.read(fd, 130).decode('ascii').strip() != marker:
                    raise ValueError('The original media drive is not connected.')
            finally:
                os.close(fd)
            return open_beneath(root_fd, match[2])
        finally:
            os.close(root_fd)

    def start(self, payload):
        if sys.platform != 'darwin' or not isinstance(payload, dict) or set(payload) != {'id', 'input', 'output', 'recipe'}:
            raise ValueError('Invalid native media request.')
        identity = payload['id']
        if not isinstance(identity, str) or not re.fullmatch('[a-f0-9]{32}', identity):
            raise ValueError('Invalid job identity.')
        if identity in self.jobs:
            return self.poll(identity)
        if len(self.jobs) >= 16 or sum(job['process'].poll() is None for job in self.jobs.values()) >= 4:
            raise ValueError('Native media processing is busy.')
        recipe = validate_recipe(payload['recipe'])
        if not self.devices or not self.devices[0].get('capabilities', {}).get(recipe['kind'], False):
            raise ValueError('Check the Mac hardware before using it.')
        output = payload['output']
        if not isinstance(output, str) or len(output) > 4096 or not output.startswith('/app/data/cache/'):
            raise ValueError('Invalid preview output.')
        relative = output[len('/app/data/'):]
        if not re.fullmatch(r'cache/(?:transcodes|thumbnails)/[A-Za-z0-9_.-]+', relative) or '.part' not in relative:
            raise ValueError('Only temporary previews can be written.')
        config = self.host.config()
        data_root = config['VUEIO_DATA_PATH']
        state = Path(config.get('VUEIO_STATE_PATH', ''))
        if not state.is_absolute() or Path(data_root) != state / 'app':
            raise ValueError('Native processing needs a verified Vue data folder.')
        state_fd = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            marker_fd = open_beneath(state_fd, '.vueio-storage-id')
            try:
                if os.read(marker_fd, 130).decode('ascii').strip() != config.get('VUEIO_STATE_ID'):
                    raise ValueError('The original Vue data drive is not connected.')
            finally:
                os.close(marker_fd)
            # Keep the verified drive open through destination selection.
            parent = relative if recipe['kind'] == 'hls' else relative.rsplit('/', 1)[0]
            output_fd = open_beneath(state_fd, 'app/' + parent, directory=True)
        finally:
            os.close(state_fd)
        input_fds = []
        work = None
        lock = None
        try:
            import fcntl
            reserve = max(256 * 1024 * 1024, int(config.get('DATA_MIN_FREE_BYTES', 20 * 1024**3)))
            if shutil.disk_usage(self.host.home).free < reserve:
                raise ValueError('Not enough free space for native processing.')
            lock = self.host.lock_file.open('a')
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            paired = recipe['kind'] in ('comparison', 'comparison_export')
            sources = payload['input'] if paired else [payload['input']]
            if not isinstance(sources, list) or len(sources) != (2 + int(recipe.get('artwork', False)) if paired else 1):
                raise ValueError('Invalid media inputs.')
            for source in sources:
                input_fds.append(self.input_descriptor(source, config))
            # Open separately, rather than dup(), so Mac readers do not share
            # a seek offset through /dev/fd. Both opens use the same path guard.
            separate_audio = recipe['kind'] == 'mp4' or (recipe['kind'] == 'hls' and recipe['has_audio'])
            if separate_audio:
                input_fds.append(self.input_descriptor(sources[0], config))
            work = tempfile.TemporaryDirectory(prefix='.native-media-', dir=self.host.home)
            target = Path(work.name) / ('output.jpg' if recipe['kind'] == 'thumbnail' else 'output.mp4')
            if recipe['kind'] == 'hls':
                target = Path(work.name) / 'hls'
                target.mkdir()
            inputs = [f'/dev/fd/{fd}' for fd in input_fds]
            cmd = build_command(inputs if paired else inputs[0], target, recipe, self.devices[0],
                                audio_input_path=inputs[-1] if separate_audio else None,
                                ffmpeg_bin='/opt/homebrew/bin/ffmpeg')
            cmd[0] = '/opt/homebrew/bin/ffmpeg'
            # Never let a playlist or concat document read unrelated host files.
            for input_index in reversed([i for i, item in enumerate(cmd) if item == '-i']):
                cmd[input_index:input_index] = ['-protocol_whitelist', 'file,pipe', '-format_whitelist',
                                               'mov,matroska,webm,avi,mxf,mpegvideo,mpegts,image2,jpeg_pipe,png_pipe,tiff_pipe,exr_pipe,dpx_pipe']
            log = tempfile.TemporaryFile(dir=work.name)
            process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, pass_fds=tuple(input_fds))
            self.jobs[identity] = dict(process=process, work=work, target=target, log=log, output_fd=output_fd,
                                       name=relative.rsplit('/', 1)[-1], lock=lock, heartbeat=time.monotonic(),
                                       reserve=reserve, finished=None, returncode=None, time_us=0)
            return {'id': identity, 'returncode': None, 'time_us': 0}
        except Exception:
            os.close(output_fd)
            if lock: lock.close()
            if work: work.cleanup()
            raise
        finally:
            for fd in input_fds: os.close(fd)

    def poll(self, identity):
        job = self.jobs.get(identity)
        if not job:
            raise ValueError('The native media job is no longer available.')
        job['heartbeat'] = time.monotonic()
        self.finish(job)
        if job['finished'] is None:
            # Bounded tail; the file descriptor is independent of FFmpeg's offset.
            chunk = os.pread(job['log'].fileno(), 8192, max(0, os.fstat(job['log'].fileno()).st_size - 8192)).decode(errors='replace')
            values = re.findall(r'out_time_us=([0-9]+)', chunk)
            if values: job['time_us'] = int(values[-1])
        return {'id': identity, 'returncode': job['returncode'], 'time_us': job['time_us']}

    def cancel(self, identity):
        job = self.jobs.get(identity)
        if job and job['finished'] is None:
            job['process'].terminate()
            try: job['process'].wait(timeout=2)
            except subprocess.TimeoutExpired:
                job['process'].kill()
                job['process'].wait(timeout=2)
            self.finish(job, cancelled=True)
        return {'cancelled': True}

    def finish(self, job, *, cancelled=False):
        if job['finished'] is not None or job['process'].poll() is None:
            return
        code = job['process'].returncode
        try:
            if code == 0 and not cancelled:
                target = job['target']
                files = list(target.iterdir()) if target.is_dir() else [target]
                if not files or len(files) > 100000:
                    raise ValueError('Invalid preview output.')
                for source in files:
                    name = source.name if target.is_dir() else job['name']
                    if target.is_dir() and not re.fullmatch(r'master\.m3u8|variant_[0-3]\.m3u8|segment_[0-3]_[0-9]+\.ts', name):
                        raise ValueError('Invalid preview file.')
                    space = os.fstatvfs(job['output_fd'])
                    if space.f_bavail * space.f_frsize < source.stat().st_size + job['reserve']:
                        raise ValueError('Not enough free space to finish the preview.')
                    descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640, dir_fd=job['output_fd'])
                    with os.fdopen(descriptor, 'wb') as destination, source.open('rb') as origin:
                        shutil.copyfileobj(origin, destination, 1024 * 1024)
            elif cancelled:
                code = -15
        except (OSError, ValueError):
            code = 1
        finally:
            job['returncode'] = code
            job['finished'] = time.monotonic()
            job['log'].close()
            os.close(job['output_fd'])
            job['lock'].close()
            job['work'].cleanup()

    def reap(self):
        for identity, job in list(self.jobs.items()):
            if job['finished'] is None:
                if time.monotonic() - job['heartbeat'] > 45 or shutil.disk_usage(self.host.home).free < job['reserve']:
                    self.cancel(identity)
                else:
                    self.finish(job)
            elif time.monotonic() - job['finished'] > 60:
                del self.jobs[identity]

    def close(self):
        for identity in list(self.jobs):
            self.cancel(identity)
