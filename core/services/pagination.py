"""Shared pagination helpers for server-rendered list pages."""

from __future__ import annotations

from math import ceil

PER_PAGE_OPTIONS = (10, 20, 50, 100)


def parse_page_params(args, default_per_page: int = 20):
    """Read page/per_page from a request-like mapping and clamp to safe values."""
    try:
        page = int(args.get('page') or 1)
    except (TypeError, ValueError):
        page = 1
    page = max(1, page)

    try:
        per_page = int(args.get('per_page') or default_per_page)
    except (TypeError, ValueError):
        per_page = default_per_page
    if per_page not in PER_PAGE_OPTIONS:
        per_page = default_per_page

    return {'page': page, 'per_page': per_page, 'per_page_options': list(PER_PAGE_OPTIONS)}


def paginate_query(query, page: int, per_page: int):
    """Return (items, total, total_pages, clamped_page) for a SQLAlchemy query."""
    total = query.count()
    total_pages = max(1, ceil(total / per_page)) if per_page > 0 else 1
    page = min(max(1, int(page or 1)), total_pages)
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    return items, total, total_pages, page
