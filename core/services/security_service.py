"""Read-only endpoint policy."""

from __future__ import annotations


READ_ONLY_BLOCKED_PREFIXES = (
    'web_bp.hardlink_',
    'web_bp.delete_monitor_',
    'web_bp.downloader_',
    'web_bp.notifier_',
    'web_bp.mapping_',
    'web_bp.cron_',
    'web_bp.settings_',
    'web_bp.execution_',
    'web_bp.diagnostics_',
    'web_bp.backup_',
)

READ_ONLY_BLOCKED_EXACT = {
    'logout',
    'web_bp.logs_clear',
}


def is_read_only_forbidden_endpoint(endpoint: str | None):
    ep = str(endpoint or '')
    if ep in READ_ONLY_BLOCKED_EXACT:
        return True
    return any(ep.startswith(prefix) for prefix in READ_ONLY_BLOCKED_PREFIXES)
