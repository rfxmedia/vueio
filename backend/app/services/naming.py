from __future__ import annotations

import re
from pathlib import PurePosixPath


def slugify(value: str | None, fallback: str) -> str:
    normalized = str(value or '').strip().lower()
    normalized = re.sub(r'[^a-z0-9]+', '-', normalized).strip('-')
    return normalized or fallback


def safe_name_part(value: str | None, fallback: str) -> str:
    normalized = re.sub(r'[^A-Za-z0-9._-]+', '-', str(value or '').strip()).strip('-._')
    return normalized or fallback


# Characters that Windows, macOS or Linux refuse in file names.
_UNSAFE_FILE_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_WINDOWS_RESERVED_NAMES = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{n}' for n in range(1, 10)), *(f'LPT{n}' for n in range(1, 10))}


def readable_file_name_part(value: str | None, fallback: str, *, max_length: int = 120) -> str:
    """Keep a name as people wrote it (spaces, accents), without characters file systems refuse."""
    normalized = _UNSAFE_FILE_CHARACTERS.sub('-', str(value or ''))
    normalized = re.sub(r'\s+', ' ', normalized).strip(' .-')[:max_length].rstrip(' .-')
    return normalized or fallback


def legacy_version_notes(label: str | None, notes: str | None) -> str | None:
    """Keep descriptive labels, including those on uploads still in progress during an upgrade."""
    text = (label or '').strip()
    if not text or re.fullmatch(r'[vV]?[0-9]+', text) or text in (notes or '').splitlines():
        return notes
    return f'{notes}\n\n{text}' if notes else text


def number_legacy_versions(versions: list[dict], latest_label: str | None) -> list[dict]:
    """Number one shot in creation order, keeping its selected latest version last."""
    # Already numbered shots may have been reordered before the upgrade.
    if latest_label in (None, str(len(versions))) and {v['label'] for v in versions} == {
        str(n) for n in range(1, len(versions) + 1)
    }:
        return []
    changed = []
    for number, item in enumerate(sorted(versions, key=lambda v: v['label'] == latest_label), 1):
        if item['label'] != str(number):
            item['notes'] = legacy_version_notes(item['label'], item.get('notes'))
            item['label'] = str(number)
            changed.append(item)
    return changed


def version_tag(label: str | None) -> str:
    """The version as the tracker shows it: 8 becomes V8, v008 becomes V008."""
    raw = str(label or '').strip()
    if re.fullmatch(r'\d+', raw):
        return f'V{raw}'
    if raw[:1] in ('v', 'V') and raw[1:2].isdigit():
        return f'V{raw[1:]}'
    return raw


def tracker_extra_file_name(shot_name: str | None, label: str | None, extra_name: str | None, source_name: str) -> str:
    """Name an extra for download: the plate's name with the extra's name added, such as glow shot_V8_Alpha matte.mov."""
    plate = tracker_version_file_name(shot_name, label, source_name)
    extension = PurePosixPath(source_name or '').suffix
    stem = plate[:-len(extension)] if extension and plate.endswith(extension) else plate
    return f'{stem.rstrip("_")}_{readable_file_name_part(extra_name, "Extra", max_length=80)}{extension}'


def tracker_version_file_name(shot_name: str | None, label: str | None, source_name: str) -> str:
    """Name a shot version for download: the shot's tracker name, the version, the file's extension."""
    extension = PurePosixPath(source_name or '').suffix
    shot_part = readable_file_name_part(shot_name, PurePosixPath(source_name or '').stem or 'shot')
    tag = readable_file_name_part(version_tag(label), '', max_length=40)
    if tag:
        return f'{shot_part}_{tag}{extension}'
    # Windows refuses names such as CON.mp4.
    return f'{shot_part}_{extension}' if shot_part.upper() in _WINDOWS_RESERVED_NAMES else f'{shot_part}{extension}'
