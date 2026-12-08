"""Unicode-aware name/path normalization for matching files and torrents."""

from __future__ import annotations

import unicodedata
from pathlib import Path


def normalize_text(value) -> str:
    """Normalize Unicode to NFC and paths to forward slashes."""
    text = str(value or '')
    if not text:
        return ''
    text = unicodedata.normalize('NFC', text)
    return text.replace('\\', '/').strip()


def normalize_name(value) -> str:
    return normalize_text(value).lower()


def basename_of(value) -> str:
    text = normalize_text(value)
    if not text:
        return ''
    return text.rstrip('/').rsplit('/', 1)[-1].lower()


def stem_of(value) -> str:
    base = basename_of(value)
    if not base:
        return ''
    return Path(base).stem.lower()


def path_prefix_related(a, b) -> bool:
    """True when one normalized path equals or contains the other as a directory prefix."""
    left = normalize_name(a).rstrip('/')
    right = normalize_name(b).rstrip('/')
    if not left or not right:
        return False
    return left == right or left.startswith(right + '/') or right.startswith(left + '/')
