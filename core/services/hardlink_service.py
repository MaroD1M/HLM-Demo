"""Hardlink creation, collision protection, cache recovery, and mapping metadata."""

import os
import hashlib
from datetime import datetime, UTC
from pathlib import Path

from core.models import normalize_extension_token


def is_file_stable(file_path: Path, min_age_seconds: int):
    stat = file_path.stat()
    now = datetime.now(UTC).timestamp()
    return now - stat.st_mtime >= max(min_age_seconds, 0)


def file_key_of(file_path: Path):
    stat = file_path.stat()
    seed = f"{file_path.name}|{stat.st_size}|{int(stat.st_mtime)}"
    digest = hashlib.sha256(seed.encode()).hexdigest()
    inode = str(getattr(stat, 'st_ino', 0))
    mtime = datetime.fromtimestamp(stat.st_mtime, tz=UTC)
    return digest, inode, stat.st_size, mtime


def _extension_matches(filename_lower, suffix, ext):
    # Multi-dot tokens (e.g. ".tar.gz") match the end of the full filename;
    # single-dot tokens match only the final suffix.
    if ext.count('.') >= 2:
        return filename_lower.endswith(ext)
    return suffix == ext


def file_extension_allowed(file_path, allowed_exts, excluded_exts=()):
    """Match a file by suffix (case-insensitive).

    Handles names such as ``1.MP42.MP4`` (matches ``.mp4``), compound
    extensions such as ``.tar.gz``, and rejects names whose final suffix is
    not allowed (e.g. ``movie.mp4.part``).
    """
    path = Path(str(file_path))
    filename_lower = path.name.lower()
    suffix = path.suffix.lower()
    allowed = {normalize_extension_token(e) for e in (allowed_exts or ())}
    allowed.discard('')
    excluded = {normalize_extension_token(e) for e in (excluded_exts or ())}
    excluded.discard('')
    if not any(_extension_matches(filename_lower, suffix, ext) for ext in allowed):
        return False, '扩展名不匹配'
    if any(_extension_matches(filename_lower, suffix, ext) for ext in excluded):
        return False, '命中扩展名黑名单'
    return True, ''


_VIDEO_FTYP_BOXES = {b'ftyp', b'styp', b'moov', b'mdat', b'wide', b'free', b'skip'}


def _read_head(file_path, size=800):
    try:
        with open(file_path, 'rb') as handle:
            return handle.read(size)
    except OSError:
        return b''


def _looks_like_ts(data):
    for offset, stride in ((0, 188), (4, 192)):
        if len(data) <= offset or data[offset] != 0x47:
            continue
        positions = [offset + stride, offset + 2 * stride]
        if any(pos < len(data) for pos in positions) and all(
            pos >= len(data) or data[pos] == 0x47 for pos in positions
        ):
            return True
    return False


def looks_like_video(file_path):
    """Detect common video containers by magic bytes (extension-independent)."""
    head = _read_head(file_path)
    if not head:
        return False
    if head.startswith(b'\x1a\x45\xdf\xa3'):  # Matroska / WebM
        return True
    if len(head) >= 12 and head[4:8] in _VIDEO_FTYP_BOXES:  # MP4 / MOV / M4V / 3GP
        return True
    if head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'AVI ':
        return True
    if head.startswith(b'FLV') or head.startswith(b'OggS') or head.startswith(b'.RMF'):
        return True
    if head.startswith(b'\x30\x26\xb2\x75\x8e\x66\xcf\x11'):  # ASF / WMV
        return True
    if head[:4] == b'\x06\x0e\x2b\x34':  # MXF
        return True
    if head[:4] in (b'\x00\x00\x01\xba', b'\x00\x00\x01\xb3'):  # MPEG PS
        return True
    if _looks_like_ts(head):  # MPEG-TS / M2TS
        return True
    return False


def is_excluded_directory(parent_path, exclude_dirs):
    """Match excluded directories by path component (supports nested tokens)."""
    parts = [part.lower() for part in Path(str(parent_path)).parts if part not in ('/', '')]
    for token in exclude_dirs or ():
        text = str(token or '').strip().replace('\\', '/').strip('/').lower()
        if not text:
            continue
        wanted = [part for part in text.split('/') if part]
        if not wanted:
            continue
        width = len(wanted)
        if width == 1:
            if wanted[0] in parts:
                return True
        else:
            for index in range(len(parts) - width + 1):
                if parts[index:index + width] == wanted:
                    return True
    return False


def create_hardlink_for_file(task, file_path, cache_model, map_model, db, safe_unlink, allow_content_sniff=True):
    """Create a safe hardlink and persist cache/mapping metadata."""
    # Cache is keyed by source path; verify the existing link before treating it as processed.
    cache = cache_model.query.filter_by(source_path=str(file_path)).first() if task.use_cache else None
    if task.use_cache and cache:
        mapping = map_model.query.filter_by(source_path=str(file_path)).first()
        if mapping:
            try:
                dest_path = Path(mapping.dest_path) if mapping.dest_path else None
                if dest_path is None or not dest_path.exists():
                    return False, '命中缓存，已跳过'
                if dest_path.samefile(file_path):
                    return False, '命中缓存，已跳过'
            except Exception:
                return False, '命中缓存，已跳过'

    ok, reason = file_extension_allowed(
        file_path,
        task.get_extensions_list(),
        task.get_exclude_extensions_list(),
    )
    if not ok:
        # Unknown/absent extension: fall back to container magic detection.
        if reason == '扩展名不匹配' and allow_content_sniff and looks_like_video(file_path):
            ok = True
        else:
            return False, reason
    if is_excluded_directory(file_path.parent, task.get_exclude_dirs_list()):
        return False, '命中排除目录'
    if not is_file_stable(file_path, task.min_file_age_seconds or 0):
        return False, '文件还在写入中'

    dest_root = Path(task.dest_dir)
    dest_root.mkdir(parents=True, exist_ok=True)
    source_root = Path(task.source_dir)
    if task.create_folder:
        # If file is directly under source root, create a same-name folder in destination.
        folder_name = file_path.stem if file_path.parent == source_root else file_path.parent.name
        dest_dir = dest_root / folder_name
    else:
        dest_dir = dest_root
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / file_path.name

    existing_mapping = map_model.query.filter_by(source_path=str(file_path)).first()
    if existing_mapping and existing_mapping.task_id != task.id:
        return False, '源文件已被其他硬链接任务管理，已跳过'

    key, inode, fsize, mtime = file_key_of(file_path)

    def _persist_link(cache_obj, mapping_obj):
        if cache_obj:
            cache_obj.dest_path = str(dest_file)
        else:
            db.session.add(cache_model(source_path=str(file_path), dest_path=str(dest_file)))

        is_new_mapping = mapping_obj is None
        previous_inode = str(mapping_obj.source_inode) if mapping_obj and mapping_obj.source_inode else ''
        if is_new_mapping:
            mapping_obj = map_model(task_id=task.id, source_path=str(file_path), dest_path=str(dest_file))
            db.session.add(mapping_obj)

        mapping_obj.dest_path = str(dest_file)
        mapping_obj.source_inode = inode
        mapping_obj.file_size = fsize
        mapping_obj.mtime = mtime
        mapping_obj.file_key = key
        mapping_obj.last_seen_at = datetime.now(UTC)
        mapping_obj.deleted_at = None
        if is_new_mapping:
            mapping_obj.source_type = 'pending'
        elif previous_inode and previous_inode != str(inode):
            mapping_obj.source_type = 'pending'
            mapping_obj.torrent_hash = None
            mapping_obj.downloader_id = None
            mapping_obj.backfill_fail_count = 0
            mapping_obj.backfill_last_attempt_at = None
        elif not (mapping_obj.source_type or '').strip():
            mapping_obj.source_type = 'pending'
        return mapping_obj

    if dest_file.exists():
        if dest_file.samefile(file_path):
            _persist_link(cache, existing_mapping)
            return True, '硬链接已存在，已补录映射'

        # Only replace a destination that this task already owns; never overwrite another mapping's target.
        owned_cache = cache_model.query.filter_by(source_path=str(file_path)).first()
        managed = existing_mapping is not None and existing_mapping.dest_path == str(dest_file)
        if not managed and owned_cache is not None and owned_cache.dest_path == str(dest_file):
            managed = True
        occupies_other = (
            map_model.query.filter(map_model.dest_path == str(dest_file), map_model.source_path != str(file_path)).first() is not None
            or cache_model.query.filter(cache_model.dest_path == str(dest_file), cache_model.source_path != str(file_path)).first() is not None
        )
        if occupies_other and not managed:
            return False, '目标路径已被其他映射占用，已跳过以防误删'
        if not managed:
            return False, '目标存在同名文件且非系统托管，已跳过以防误删'

        safe_unlink(dest_file)

    os.link(file_path, dest_file)
    _persist_link(cache, existing_mapping)
    return True, f'{file_path} -> {dest_file}'
