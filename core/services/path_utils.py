"""Shared filesystem path containment helpers."""

from __future__ import annotations

import os
from pathlib import Path


def is_within(path_value, root_value) -> bool:
    """Return True when path_value resolves inside root_value."""
    try:
        path_resolved = Path(path_value).resolve(strict=False)
        root_resolved = Path(root_value).resolve(strict=False)
    except Exception:
        return False
    try:
        return os.path.commonpath([str(path_resolved), str(root_resolved)]) == str(root_resolved)
    except Exception:
        return False


def paths_overlap(first, second) -> bool:
    """Return True when two paths are equal or one contains the other."""
    try:
        a = Path(first).resolve(strict=False)
        b = Path(second).resolve(strict=False)
    except Exception:
        return False
    a_text = str(a)
    b_text = str(b)
    return a_text == b_text or a_text.startswith(b_text + os.sep) or b_text.startswith(a_text + os.sep)
