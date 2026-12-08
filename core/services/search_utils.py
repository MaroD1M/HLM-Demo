"""Helpers for safe SQL LIKE searching with user-provided text."""

from __future__ import annotations


def escape_like(value) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    text = str(value or '')
    return text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def contains_pattern(value) -> str:
    """Build a `%text%` LIKE pattern with wildcards escaped."""
    return f"%{escape_like(value)}%"
