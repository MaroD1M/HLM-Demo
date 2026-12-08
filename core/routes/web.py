"""Server-rendered web routes for tasks, mappings, settings, and diagnostics."""

from pathlib import Path
import json
import os
import time
import secrets
import shutil
from urllib.parse import unquote, urlparse
from datetime import datetime, UTC
from flask import Blueprint, render_template, request, redirect, flash, jsonify, Response, current_app, session
from core.deps import RouteDeps
from core.services.audit_service import build_kv_message, redact_url_credentials, summarize_changed_keys
from core.constants import DEFAULT_EXCLUDE_DIRS, DEFAULT_EXTENSIONS
from core.services.backup_service import restore_sqlite_backup, verify_backup_integrity
from core.services.diagnostics_service import build_support_bundle, collect_diagnostics
from core.services.config_service import (
    get_default_setting_value,
    get_editable_setting_keys,
    get_importable_setting_keys,
    get_setting_scopes,
    validate_setting_value,
)
from core.services.operation_guard_service import build_operation_preview, run_preflight_checks
from core.services.webhook_service import dispatch_webhook
from core.services.pagination import parse_page_params, paginate_query
from core.services.search_utils import contains_pattern

web_bp = Blueprint('web_bp', __name__)


OPERATION_TYPE_LABELS = {
    'hardlink_created': '创建硬链接',
    'hardlink_skipped': '跳过硬链接',
    'hardlink_failed': '硬链接失败',
    'hardlink_scan': '硬链接扫描',
    'hardlink_scan_stopped': '硬链接扫描中止',
    'hardlink_task_created': '新建硬链接任务',
    'hardlink_task_updated': '更新硬链接任务',
    'hardlink_task_toggled': '启用/禁用硬链接任务',
    'hardlink_task_deleted': '删除硬链接任务',
    'task_run': '执行任务',
    'task_updated': '更新任务',
    'task_deleted': '删除任务',
    'task_toggled': '启用/禁用任务',
    'delete_scan': '删除联动扫描',
    'delete_scan_stopped': '删除联动扫描中止',
    'delete_dry_run': '删除联动试运行',
    'delete_scan_anomaly_aborted': '删除联动异常熔断',
    'delete_scan_aborted_root_missing': '删除联动目录缺失中止',
    'delete_detected_manual': '删除联动-检测到手动来源删除',
    'delete_detected_no_downloader': '删除联动-未关联下载器',
    'linked_file_deleted': '删除联动-已删除对侧文件',
    'linked_file_delete_skip': '删除联动-跳过对侧文件',
    'delete_guard_truncated': '删除联动-按阈值截断执行',
    'delete_pending_source': '来源待判定事件',
    'torrent_match_miss': '删除联动-未匹配到种子',
    'torrent_delete_pending': '删除联动-加入待确认',
    'torrent_delete_dry_run': '删除联动-测试删除',
    'torrent_deleted': '删除联动-已删除种子',
    'torrent_delete_failed': '删除联动-删种失败',
    'torrent_delete_disabled': '删除联动-策略禁用删种',
    'pending_delete_confirmed': '确认删种',
    'pending_delete_failed': '确认删种失败',
    'pending_delete_rejected': '驳回待确认',
    'pending_delete_bulk': '批量处理待确认',
    'mapping_record_deleted': '删除映射记录',
    'mapping_backfill_fail_reset': '重置自动关联失败计数',
    'mapping_retry_linked': '映射重试关联成功',
    'backfill_matched': '自动关联匹配成功',
    'backfill_conflict': '自动关联匹配冲突',
    'backfill_skipped': '自动关联跳过',
    'backfill_stopped': '自动关联中止',
    'mapping_deleted': '删除映射',
    'mapping_cleared': '清空映射',
    'cache_record_deleted': '删除缓存记录',
    'cache_deleted': '删除缓存',
    'cache_cleared': '清空缓存',
    'cron_added': '新建定时任务',
    'cron_updated': '更新定时任务',
    'cron_deleted': '删除定时任务',
    'cron_toggled': '启用/禁用定时任务',
    'cron_executed': '定时任务执行',
    'cron_skipped': '定时任务跳过',
    'cron_skipped_already_running': '定时任务跳过（已在运行）',
    'cron_test': '测试任务',
    'downloader_test': '测试下载器',
    'downloader_updated': '更新下载器',
    'notifier_updated': '更新通知器',
    'backfill_metrics': '自动关联指标',
    'job_execute_failed': '任务执行异常',
    'db_backup': '数据库备份',
    'db_backup_restore': '恢复数据库备份',
    'db_backup_restore_preview': '预览数据库恢复',
    'logs_cleared': '清空操作日志',
    'settings_saved': '保存设置',
    'settings_check_update': '检查版本更新',
    'settings_save_failed': '保存设置失败',
    'settings_imported': '导入配置',
    'settings_import_failed': '导入配置失败',
    'settings_exported': '导出配置',
    'settings_snapshot_saved': '保存配置快照',
    'settings_snapshot_rollback': '回滚配置快照',
    'settings_snapshot_deleted': '删除配置快照',
    'diagnostics_support_bundle': '导出支持包',
    'diagnostics_support_bundle_failed': '导出支持包失败',
}


SETTINGS_SAVE_SCOPES = get_setting_scopes()
SETTINGS_SAVE_KEYS = tuple(get_importable_setting_keys())
IMPORTABLE_SETTINGS_KEYS = frozenset(SETTINGS_SAVE_KEYS)



def _op_type_label(op_type):
    key = str(op_type or '').strip()
    if not key:
        return '未归类'
    if key in OPERATION_TYPE_LABELS:
        return OPERATION_TYPE_LABELS[key]
    return '未归类'

def init_web_routes(ctx: RouteDeps):
    HardlinkTask = ctx.HardlinkTask
    DeleteMonitorTask = ctx.DeleteMonitorTask
    Downloader = ctx.Downloader
    Notifier = ctx.Notifier
    HardlinkCache = ctx.HardlinkCache
    FileLinkMap = ctx.FileLinkMap
    OperationLog = ctx.OperationLog
    JobExecutionLog = ctx.JobExecutionLog
    DeletePendingAction = ctx.DeletePendingAction
    AppConfig = ctx.AppConfig
    AppConfigSnapshot = ctx.AppConfigSnapshot
    AdminUser = ctx.AdminUser
    JobQueue = ctx.JobQueue
    RecycleItem = ctx.RecycleItem
    CronJob = ctx.CronJob
    db = ctx.db
    scheduler = ctx.scheduler

    get_config = ctx.get_config
    set_config = ctx.set_config
    log_operation = ctx.log_operation
    validate_path = ctx.validate_path
    validate_host = ctx.validate_host
    validate_cron_expression = ctx.validate_cron_expression

    run_hardlink_once = ctx.run_hardlink_once
    enqueue_job = ctx.enqueue_job
    run_delete_once = ctx.run_delete_once
    run_backfill_once = ctx.run_backfill_once
    run_backfill_for_map_id = ctx.run_backfill_for_map_id
    run_backup_once = ctx.run_backup_once
    run_cron_job = ctx.run_cron_job
    update_cron_job = ctx.update_cron_job
    list_torrents = ctx.list_torrents
    send_notification = ctx.send_notification
    delete_torrent_func = ctx.delete_torrent
    get_release_info = ctx.get_release_info
    request_stop_by_execution = ctx.request_stop_by_execution
    is_run_key_active = ctx.is_run_key_active
    embedded_supervisor_enabled = ctx.embedded_supervisor_enabled
    get_running_executions_snapshot = ctx.get_running_executions_snapshot
    save_config_snapshot = ctx.save_config_snapshot
    restore_config_snapshot = ctx.restore_config_snapshot

    def _wants_json():
        return request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def _safe_referrer():
        ref = (request.referrer or '').strip()
        if not ref:
            return '/'
        parsed = urlparse(ref)
        if parsed.netloc and parsed.netloc != request.host:
            return '/'
        path = parsed.path or '/'
        decoded = unquote(path)
        if not path.startswith('/') or path.startswith('//') or decoded.startswith('//') or '\\' in decoded:
            return '/'
        if parsed.query:
            path = f'{path}?{parsed.query}'
        return path

    def _json_or_redirect(ok, message, redirect_path, html=None, target=None, status=200, extra=None):
        if _wants_json():
            payload = {'ok': ok, 'message': message, 'html': html, 'target': target}
            if extra:
                payload.update(extra)
            return jsonify(payload), status
        flash(message, 'success' if ok else 'danger')
        return redirect(redirect_path)

    def _paths_overlap(first, second):
        try:
            a = Path(first).resolve(strict=False)
            b = Path(second).resolve(strict=False)
        except Exception:
            return False
        a_text = str(a)
        b_text = str(b)
        return a_text == b_text or a_text.startswith(b_text + os.sep) or b_text.startswith(a_text + os.sep)

    def _worker_is_live():
        desired = str(get_config('worker_desired_state', 'running') or 'running').strip().lower()
        if desired == 'stopped':
            return False
        raw = (get_config('worker_last_seen_at', '') or '').strip()
        if not raw:
            return False
        try:
            seen = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if seen.tzinfo is None:
                seen = seen.replace(tzinfo=UTC)
            ttl = int(get_config('worker_heartbeat_ttl_seconds', '45') or '45')
            return (datetime.now(UTC) - seen.astimezone(UTC)).total_seconds() <= max(5, ttl)
        except Exception:
            return False

    def _enqueue_if_worker(job_type, target_id=None, job_name=None, payload=None):
        if not _worker_is_live():
            return None, ''
        row, _created, message = enqueue_job(job_type, target_id=target_id, source='web', job_name=job_name, payload=payload)
        if row:
            log_operation('job_enqueued', 'JobQueue', row.id, job_name or job_type, message)
        return row, message

    def _mapping_reset_cooldown_remaining(map_id):
        try:
            cooldown = int(get_config('mapping_reset_cooldown_seconds', '60') or '60')
        except Exception:
            cooldown = 60
        cooldown = max(0, min(3600, cooldown))
        if cooldown <= 0:
            return 0
        last = OperationLog.query.filter_by(
            operation_type='mapping_backfill_fail_reset',
            target_id=map_id,
        ).order_by(OperationLog.created_at.desc()).first()
        if not last or not last.created_at:
            return 0
        created = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=UTC)
        remaining = cooldown - (datetime.now(UTC) - created.astimezone(UTC)).total_seconds()
        return max(0, int(remaining))

    def _mapping_backfill_running(row):
        keys = [f'backfill_single:{row.id}']
        downloader_id = row.downloader_id
        if not downloader_id:
            fallback = Downloader.query.filter_by(enabled=True, type='qbittorrent').order_by(Downloader.id.asc()).first()
            downloader_id = fallback.id if fallback else None
        if downloader_id:
            keys.append(f'backfill:{downloader_id}')
        for key in keys:
            if is_run_key_active(key):
                return True
        if JobQueue is not None:
            queued = JobQueue.query.filter(
                JobQueue.status.in_(('queued', 'running')),
                JobQueue.run_key.in_(keys),
            ).first()
            if queued:
                return True
        return False

    def _critical_guard():
        expected = (get_config('critical_action_passphrase', '') or '').strip()
        if not expected:
            return True
        provided = (request.form.get('critical_passphrase') or '').strip()
        return secrets.compare_digest(provided.encode('utf-8'), expected.encode('utf-8'))


    def _parse_backfill_metrics_message(message):
        metrics = {}
        text = str(message or '').strip()
        if not text:
            return metrics
        for item in text.split(';'):
            if '=' not in item:
                continue
            k, v = item.split('=', 1)
            key = k.strip()
            val = v.strip()
            if key:
                metrics[key] = val
        return metrics

    def _guard_message(report):
        issues = report.get('issues') or []
        warnings = report.get('warnings') or []
        if issues:
            return '；'.join(issues)
        if warnings:
            return '；'.join(warnings)
        return '预检通过'


    def _fmt_local_dt(dt_obj):
        if not dt_obj:
            return '-'
        try:
            if dt_obj.tzinfo is None:
                dt_obj = dt_obj.replace(tzinfo=ctx.UTC)
            return dt_obj.astimezone(ctx.APP_TZ).strftime('%Y-%m-%d %H:%M:%S')
        except Exception:
            return str(dt_obj)


    def _hardlink_payload():
        q = (request.args.get('q') or '').strip()
        enabled = (request.args.get('enabled') or 'all').strip().lower()
        if enabled not in {'all', 'enabled', 'disabled'}:
            enabled = 'all'

        params = parse_page_params(request.args)

        query = HardlinkTask.query.order_by(HardlinkTask.id.desc())
        if q:
            query = query.filter(HardlinkTask.name.ilike(contains_pattern(q), escape='\\'))
        if enabled == 'enabled':
            query = query.filter(HardlinkTask.enabled.is_(True))
        elif enabled == 'disabled':
            query = query.filter(HardlinkTask.enabled.isnot(True))

        tasks, total_count, total_pages, page = paginate_query(query, params['page'], params['per_page'])

        return {
            'tasks': tasks,
            'downloaders': Downloader.query.all(),
            'notifiers': Notifier.query.all(),
            'default_extensions': get_config('default_extensions', DEFAULT_EXTENSIONS),
            'default_exclude_dirs': get_config('default_exclude_dirs', DEFAULT_EXCLUDE_DIRS),
            'q': q,
            'enabled': enabled,
            'page': page,
            'per_page': params['per_page'],
            'per_page_options': params['per_page_options'],
            'total_pages': total_pages,
            'total_count': total_count,
        }


    def _compat_delete_task(task_id):
        return DeleteMonitorTask.query.filter_by(name=f'[兼容]硬链接任务#{task_id}').first()

    def _invalidate_hardlink_task_state(task):
        map_ids = [row[0] for row in db.session.query(FileLinkMap.id).filter(FileLinkMap.task_id == task.id).all()]
        if map_ids:
            DeletePendingAction.query.filter(DeletePendingAction.file_map_id.in_(map_ids)).delete(synchronize_session=False)
            FileLinkMap.query.filter(FileLinkMap.task_id == task.id).delete(synchronize_session=False)

        legacy = _compat_delete_task(task.id)
        if legacy:
            DeletePendingAction.query.filter_by(task_id=legacy.id).delete(synchronize_session=False)
            db.session.delete(legacy)

        cache_removed = 0
        try:
            source_root = str(Path(task.source_dir).resolve(strict=False))
        except Exception:
            source_root = str(task.source_dir or '')
        for row in HardlinkCache.query.all():
            try:
                source_path = str(Path(row.source_path).resolve(strict=False))
            except Exception:
                continue
            if source_path == source_root or source_path.startswith(source_root + '/'):
                db.session.delete(row)
                cache_removed += 1
        return {'maps': len(map_ids), 'cache': cache_removed, 'compat': 1 if legacy else 0}

    def _resolve_pending_executor(pending):
        # Prefer the current hardlink task config so stale compatibility tasks cannot re-use old credentials.
        fmap = db.session.get(FileLinkMap, pending.file_map_id) if pending.file_map_id else None
        if fmap and fmap.task_id:
            ht = db.session.get(HardlinkTask, fmap.task_id)
            if ht:
                downloader = db.session.get(Downloader, ht.delete_downloader_id) if ht.delete_downloader_id else None
                notifier = db.session.get(Notifier, ht.delete_notifier_id) if ht.delete_notifier_id else None
                return ht.name, downloader, notifier

        if pending.task_id:
            dm = db.session.get(DeleteMonitorTask, pending.task_id)
            if dm:
                return dm.name, getattr(dm, 'downloader', None), getattr(dm, 'notifier', None)
        return '-', None, None

    def _delete_payload():
        pending_q = (request.args.get('pending_q') or '').strip()
        pending_match = (request.args.get('pending_match') or 'all').strip()
        params = parse_page_params(request.args)

        pending_actions_q = DeletePendingAction.query.filter_by(status='pending')
        if pending_q:
            like = contains_pattern(pending_q)
            pending_actions_q = pending_actions_q.filter(
                (DeletePendingAction.deleted_path.like(like, escape='\\')) |
                (DeletePendingAction.torrent_hash.like(like, escape='\\')) |
                (DeletePendingAction.reason.like(like, escape='\\'))
            )
        if pending_match != 'all':
            pending_actions_q = pending_actions_q.filter(DeletePendingAction.match_by == pending_match)

        pending_actions, pending_total_count, pending_total_pages, pending_page = paginate_query(
            pending_actions_q.order_by(DeletePendingAction.created_at.desc()),
            params['page'],
            params['per_page'],
        )
        return {
            'downloaders': Downloader.query.all(),
            'notifiers': Notifier.query.all(),
            'pending_actions': pending_actions,
            'pending_q': pending_q,
            'pending_match': pending_match,
            'pending_total_count': pending_total_count,
            'pending_page': pending_page,
            'pending_total_pages': pending_total_pages,
            'pending_per_page': params['per_page'],
            'pending_per_page_options': params['per_page_options'],
        }

    def _downloader_payload():
        return {'downloaders': Downloader.query.all()}

    def _notifier_payload():
        return {'notifiers': Notifier.query.all()}

    def _cron_human_text(expr):
        parts = (expr or '').split()
        if len(parts) != 5:
            return '格式错误（应为 5 段）'
        minute, hour, day, month, dow = parts
        if day == '*' and month == '*' and dow == '*':
            if minute.isdigit() and hour.isdigit():
                hh = int(hour)
                mm = int(minute)
                if 0 <= hh <= 23 and 0 <= mm <= 59:
                    return f'每天 {hh:02d}:{mm:02d} 执行（24小时制）'
            if hour.startswith('*/') and minute.isdigit():
                step = hour[2:]
                if step.isdigit() and int(step) > 0:
                    return f'每 {int(step)} 小时在 {int(minute):02d} 分执行（24小时制）'
            if minute.startswith('*/') and hour == '*':
                step = minute[2:]
                if step.isdigit() and int(step) > 0:
                    return f'每 {int(step)} 分钟执行一次'
        return '自定义 Cron（可参考下方示例）'

    def _cron_payload():
        jobs = CronJob.query.all()
        cron_next_runs = {}
        cron_last_execs = {}
        for job in jobs:
            next_local = '-'
            sch_job = scheduler.get_job(f'cron_{job.id}')
            if sch_job and getattr(sch_job, 'next_run_time', None):
                next_local = _fmt_local_dt(sch_job.next_run_time)
            cron_next_runs[job.id] = next_local

            # Use cron job id in display query to avoid mixing records when multiple maintenance jobs share task_type/target_id(None).
            last = JobExecutionLog.query.filter_by(source='cron', job_name=job.name, job_type=job.task_type).order_by(JobExecutionLog.started_at.desc()).first()
            if last:
                cron_last_execs[job.id] = {
                    'status': last.status or '-',
                    'started_at': _fmt_local_dt(last.started_at),
                    'message': last.message or '-',
                }
            else:
                cron_last_execs[job.id] = {'status': '-', 'started_at': '-', 'message': '-'}

        return {
            'jobs': jobs,
            'cron_hints': {j.id: _cron_human_text(j.cron_expression) for j in jobs},
            'cron_next_runs': cron_next_runs,
            'cron_last_execs': cron_last_execs,
            'hardlink_tasks': HardlinkTask.query.all(),
            'delete_tasks': DeleteMonitorTask.query.all(),
        }

    JOB_TYPE_LABELS = {
        'hardlink': '硬链接任务',
        'delete': '删除联动',
        'backfill': '映射回填',
        'backfill_single': '单条映射回填',
        'backup': '数据库备份',
    }
    JOB_SOURCE_LABELS = {
        'manual': '手动',
        'web': '页面',
        'cron': '定时',
        'system': '系统',
    }
    JOB_ACTIVE_STATUS = ('queued', 'running')
    JOB_FINISHED_STATUS = ('success', 'failed', 'cancelled')

    def _jobs_payload():
        status_filter = (request.args.get('job_status') or 'all').strip()
        if status_filter not in JOB_FINISHED_STATUS:
            status_filter = 'all'
        active_jobs = JobQueue.query.filter(
            JobQueue.status.in_(JOB_ACTIVE_STATUS),
        ).order_by(JobQueue.priority.desc(), JobQueue.id.asc()).all()
        finished_query = JobQueue.query.filter(JobQueue.status.in_(JOB_FINISHED_STATUS))
        if status_filter != 'all':
            finished_query = finished_query.filter(JobQueue.status == status_filter)
        finished_jobs = finished_query.order_by(JobQueue.id.desc()).limit(10).all()
        return {
            'jobs': active_jobs,
            'active_jobs': active_jobs,
            'finished_jobs': finished_jobs,
            'finished_total': JobQueue.query.filter(JobQueue.status.in_(JOB_FINISHED_STATUS)).count(),
            'job_counts': {
                'queued': JobQueue.query.filter_by(status='queued').count(),
                'running': JobQueue.query.filter_by(status='running').count(),
            },
            'job_status_filter': status_filter,
            'job_type_labels': JOB_TYPE_LABELS,
            'job_source_labels': JOB_SOURCE_LABELS,
        }

    @web_bp.route('/partials/jobs')
    def jobs_partial():
        return render_template('_jobs_panel.html', **_jobs_payload())

    @web_bp.route('/partials/jobs/clear-finished', methods=['POST'])
    def jobs_partial_clear_finished():
        removed = JobQueue.query.filter(JobQueue.status.in_(JOB_FINISHED_STATUS)).delete(synchronize_session=False)
        db.session.commit()
        if removed:
            log_operation('job_queue_history_cleared', 'JobQueue', None, '后台任务历史', f'清理已完成后台任务 {removed} 条')
        return render_template('_jobs_panel.html', **_jobs_payload())

    @web_bp.route('/partials/jobs/<int:job_id>/stop', methods=['POST'])
    def jobs_partial_stop(job_id):
        row = db.session.get(JobQueue, job_id)
        if row and row.status in {'queued', 'running'}:
            row.stop_requested = True
            db.session.commit()
            log_operation('job_queue_stop_requested', 'JobQueue', row.id, row.job_name, '用户请求停止后台任务')
        return render_template('_jobs_panel.html', **_jobs_payload())

    @web_bp.route('/')
    def dashboard():
        hardlink_tasks = HardlinkTask.query.all()
        delete_tasks = DeleteMonitorTask.query.all()
        recent_20 = JobExecutionLog.query.order_by(JobExecutionLog.started_at.desc()).limit(20).all()
        executions = recent_20[:10]
        status_counts = dict(
            db.session.query(JobExecutionLog.status, db.func.count(JobExecutionLog.id))
            .group_by(JobExecutionLog.status).all()
        )
        success_runs = int(status_counts.get('success', 0) or 0)
        failed_runs = int(status_counts.get('failed', 0) or 0)
        finished_20 = [e for e in recent_20 if e.status in {'success', 'failed'}]
        success_20 = len([e for e in finished_20 if e.status == 'success'])
        fail_20 = len([e for e in finished_20 if e.status == 'failed'])
        success_rate_20 = int((success_20 * 100) / len(finished_20)) if finished_20 else 100
        durations = [int(e.duration_ms or 0) for e in finished_20 if int(e.duration_ms or 0) > 0]
        avg_duration_ms_20 = int(sum(durations) / len(durations)) if durations else 0
        p95_duration_ms_20 = 0
        if durations:
            sorted_d = sorted(durations)
            idx = max(0, min(len(sorted_d) - 1, int(len(sorted_d) * 0.95) - 1))
            p95_duration_ms_20 = sorted_d[idx]

        fail_logs = OperationLog.query.filter_by(success=False).order_by(OperationLog.created_at.desc()).limit(200).all()
        fail_type_counter = {}
        for row in fail_logs:
            key = str(row.operation_type or 'unknown').strip() or 'unknown'
            fail_type_counter[key] = fail_type_counter.get(key, 0) + 1
        fail_type_top = []
        for op_key, cnt in sorted(fail_type_counter.items(), key=lambda x: x[1], reverse=True)[:5]:
            fail_type_top.append({
                'key': op_key,
                'label': _op_type_label(op_key),
                'count': cnt,
            })

        running_snaps = get_running_executions_snapshot()
        running_ids = {x.get('execution_id') for x in running_snaps if x.get('execution_id')}
        stale_running_ids = {e.id for e in executions if e.status == 'running' and e.id not in running_ids}

        pending_count = FileLinkMap.query.filter(FileLinkMap.source_type == 'pending', FileLinkMap.deleted_at.is_(None)).count()
        try:
            pending_warn_threshold = int((get_config('pending_source_warn_threshold', '200') or '200').strip())
        except Exception:
            pending_warn_threshold = 200
        pending_warn_threshold = max(1, pending_warn_threshold)
        pending_is_warn = pending_count >= pending_warn_threshold
        latest_pending_event = OperationLog.query.filter_by(operation_type='delete_pending_source').order_by(OperationLog.created_at.desc()).first()

        return render_template(
            'dashboard.html',
            hardlink_tasks=hardlink_tasks,
            delete_tasks=delete_tasks,
            downloaders=Downloader.query.all(),
            notifiers=Notifier.query.all(),
            cron_jobs=CronJob.query.all(),
            recent_logs=OperationLog.query.order_by(OperationLog.created_at.desc()).limit(10).all(),
            recent_executions=executions,
            running_count=len(running_snaps),
            total_tasks=len(hardlink_tasks) + len(delete_tasks),
            hardlink_count=len(hardlink_tasks),
            delete_count=len(delete_tasks),
            downloader_count=Downloader.query.count(),
            notifier_count=Notifier.query.count(),
            success_runs=success_runs,
            failed_runs=failed_runs,
            running_executions=running_snaps,
            stale_running_ids=stale_running_ids,
            success_rate_20=success_rate_20,
            success_20=success_20,
            fail_20=fail_20,
            avg_duration_ms_20=avg_duration_ms_20,
            p95_duration_ms_20=p95_duration_ms_20,
            fail_type_top=fail_type_top,
            pending_count=pending_count,
            pending_warn_threshold=pending_warn_threshold,
            pending_is_warn=pending_is_warn,
            latest_pending_event=latest_pending_event,
            operation_type_labeler=_op_type_label,
        )

    @web_bp.route('/executions/retry/<int:execution_id>', methods=['POST'])
    def execution_retry(execution_id):
        e = db.session.get(JobExecutionLog, execution_id)
        if not e:
            return _json_or_redirect(False, '执行记录不存在', '/', status=404)

        job_type = None
        target_id = e.target_id
        deep_retry = False
        if e.job_type in {'batch_hardlink', 'hardlink_scan'} and e.target_id:
            job_type = 'hardlink'
        elif e.job_type in {'delete_scan', 'delete_monitor_scan'} and e.target_id:
            job_type = 'delete'
        elif e.job_type == 'backfill_mapping_single' and e.target_id:
            job_type = 'backfill_single'
            deep_retry = '深度重试' in (e.job_name or '')
        elif e.job_type in {'backfill_mapping', 'backfill_torrent_mapping'}:
            job_type = 'backfill'
        elif e.job_type == 'db_backup':
            job_type = 'backup'
            target_id = None
        else:
            return _json_or_redirect(False, f'该任务类型暂不支持重试: {e.job_type}', '/', status=400)
        payload = {'deep_retry': deep_retry} if job_type == 'backfill_single' else None
        row, queue_msg = _enqueue_if_worker(job_type, target_id=target_id, job_name=f'重试:{e.job_name}', payload=payload)
        if row:
            return _json_or_redirect(True, f'{queue_msg}，已提交后台重试（任务 #{row.id}）', '/')
        if job_type == 'hardlink':
            ok, msg = run_hardlink_once(target_id)
        elif job_type == 'delete':
            ok, msg = run_delete_once(target_id)
        elif job_type == 'backfill':
            ok, msg = run_backfill_once(target_id)
        elif job_type == 'backfill_single':
            ok, msg = run_backfill_for_map_id(target_id, deep_retry=deep_retry)
        else:
            ok, msg = run_backup_once()
        return _json_or_redirect(ok, msg, '/', status=200 if ok else 400)

    @web_bp.route('/executions/stop/<int:execution_id>', methods=['POST'])
    def execution_stop(execution_id):
        ok, meta = request_stop_by_execution(execution_id)
        if not ok:
            return _json_or_redirect(True, '任务已结束或未在运行，无需停止', _safe_referrer())
        return _json_or_redirect(True, f"已发送停止请求：{meta.get('job_name','任务')}（请等待当前步骤结束）", _safe_referrer())


    @web_bp.route('/hardlink')
    def hardlink_list():
        return render_template('hardlink.html', **_hardlink_payload())

    @web_bp.route('/hardlink/new')
    def hardlink_new_page():
        return render_template('hardlink_new.html', **_hardlink_payload())

    @web_bp.route('/hardlink/edit/<int:task_id>')
    def hardlink_edit_page(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            flash('任务不存在', 'danger')
            return redirect('/hardlink')
        payload = _hardlink_payload()
        payload['task'] = task
        return render_template('hardlink_edit.html', **payload)

    @web_bp.route('/hardlink/add', methods=['POST'])
    def hardlink_add():
        name = (request.form.get('name') or '').strip()
        source_dir = str(Path(request.form.get('source_dir', '')))
        dest_dir = str(Path(request.form.get('dest_dir', '')))
        extensions = request.form.get('extensions', '').strip() or get_config('default_extensions', DEFAULT_EXTENSIONS)
        exclude_dirs = request.form.get('exclude_dirs', '').strip() or get_config('default_exclude_dirs', DEFAULT_EXCLUDE_DIRS)
        exclude_extensions = (request.form.get('exclude_extensions', '') or '').strip()
        create_folder = request.form.get('create_folder') == 'on'
        use_cache = request.form.get('use_cache') == 'on'
        monitor_source_delete = request.form.get('monitor_source_delete') == 'on'
        monitor_dest_delete = request.form.get('monitor_dest_delete') == 'on'
        delete_downloader_id = request.form.get('delete_downloader_id', type=int)
        delete_notifier_id = request.form.get('delete_notifier_id', type=int)
        delete_cooldown_seconds = request.form.get('delete_cooldown_seconds', type=int)
        delete_max_deletes_per_run = request.form.get('delete_max_deletes_per_run', type=int)
        delete_dry_run = request.form.get('delete_dry_run') == 'on'
        delete_notify_on_delete = request.form.get('delete_notify_on_delete') == 'on'
        delete_notify_on_risky_delete = request.form.get('delete_notify_on_risky_delete') == 'on'

        if not name:
            return _json_or_redirect(False, '任务名称不能为空', '/hardlink', status=400)
        if len(name) > 100:
            return _json_or_redirect(False, '任务名称不能超过 100 个字符', '/hardlink', status=400)
        if len(extensions) > 500:
            return _json_or_redirect(False, '扩展名白名单不能超过 500 个字符', '/hardlink', status=400)
        if len(exclude_dirs) > 500:
            return _json_or_redirect(False, '排除目录不能超过 500 个字符', '/hardlink', status=400)
        if len(exclude_extensions) > 500:
            return _json_or_redirect(False, '排除扩展名不能超过 500 个字符', '/hardlink', status=400)
        for label, val in [('源目录', source_dir), ('目标目录', dest_dir)]:
            ok, msg = validate_path(val)
            if not ok:
                return _json_or_redirect(False, f'{label}无效: {msg}', '/hardlink', status=400)
        if _paths_overlap(source_dir, dest_dir):
            return _json_or_redirect(False, '源目录与目标目录不能相同或互相包含', '/hardlink', status=400)

        min_file_age = request.form.get('min_file_age_seconds', type=int)
        if min_file_age is None or min_file_age < 0 or min_file_age > 86400:
            return _json_or_redirect(False, '最小文件年龄必须在 0-86400 秒之间', '/hardlink', status=400)
        if delete_cooldown_seconds is None or delete_cooldown_seconds < 0 or delete_cooldown_seconds > 86400:
            return _json_or_redirect(False, '删除联动冷却秒数必须在 0-86400 秒之间', '/hardlink', status=400)
        if delete_max_deletes_per_run is None or delete_max_deletes_per_run < 1 or delete_max_deletes_per_run > 1000:
            return _json_or_redirect(False, '删除联动单次最大删除必须在 1-1000 之间', '/hardlink', status=400)

        task = HardlinkTask(
            name=name,
            source_dir=source_dir,
            dest_dir=dest_dir,
            extensions=extensions,
            exclude_dirs=exclude_dirs,
            exclude_extensions=exclude_extensions,
            create_folder=create_folder,
            use_cache=use_cache,
            min_file_age_seconds=min_file_age,
            monitor_source_delete=monitor_source_delete,
            monitor_dest_delete=monitor_dest_delete,
            delete_downloader_id=delete_downloader_id,
            delete_notifier_id=delete_notifier_id,
            delete_cooldown_seconds=delete_cooldown_seconds,
            delete_max_deletes_per_run=delete_max_deletes_per_run,
            delete_dry_run=delete_dry_run,
            delete_notify_on_delete=delete_notify_on_delete,
            delete_notify_on_risky_delete=delete_notify_on_risky_delete,
        )
        db.session.add(task)
        db.session.commit()
        log_operation('hardlink_task_created', 'HardlinkTask', task.id, task.name)
        payload = _hardlink_payload()
        html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '硬链接任务已添加（定时扫描模式）', '/hardlink', html=html, target='hardlinkJobsPanel')


    @web_bp.route('/hardlink/update/<int:task_id>', methods=['POST'])
    def hardlink_update(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)

        name = (request.form.get('name') or '').strip()
        source_dir = str(Path(request.form.get('source_dir', '')))
        dest_dir = str(Path(request.form.get('dest_dir', '')))
        extensions = request.form.get('extensions', '').strip() or get_config('default_extensions', DEFAULT_EXTENSIONS)
        exclude_dirs = request.form.get('exclude_dirs', '').strip() or get_config('default_exclude_dirs', DEFAULT_EXCLUDE_DIRS)
        exclude_extensions = request.form.get('exclude_extensions', '')
        create_folder = request.form.get('create_folder') == 'on'
        use_cache = request.form.get('use_cache') == 'on'
        monitor_source_delete = request.form.get('monitor_source_delete') == 'on'
        monitor_dest_delete = request.form.get('monitor_dest_delete') == 'on'
        delete_downloader_id = request.form.get('delete_downloader_id', type=int)
        delete_notifier_id = request.form.get('delete_notifier_id', type=int)
        delete_cooldown_seconds = request.form.get('delete_cooldown_seconds', type=int)
        delete_max_deletes_per_run = request.form.get('delete_max_deletes_per_run', type=int)
        delete_dry_run = request.form.get('delete_dry_run') == 'on'
        delete_notify_on_delete = request.form.get('delete_notify_on_delete') == 'on'
        delete_notify_on_risky_delete = request.form.get('delete_notify_on_risky_delete') == 'on'
        min_file_age = request.form.get('min_file_age_seconds', type=int)

        if not name:
            return _json_or_redirect(False, '任务名称不能为空', '/hardlink', status=400)
        if len(name) > 100:
            return _json_or_redirect(False, '任务名称不能超过 100 个字符', '/hardlink', status=400)
        if len(extensions) > 500:
            return _json_or_redirect(False, '扩展名白名单不能超过 500 个字符', '/hardlink', status=400)
        if len(exclude_dirs) > 500:
            return _json_or_redirect(False, '排除目录不能超过 500 个字符', '/hardlink', status=400)
        if len(exclude_extensions) > 500:
            return _json_or_redirect(False, '排除扩展名不能超过 500 个字符', '/hardlink', status=400)
        for label, val in [('源目录', source_dir), ('目标目录', dest_dir)]:
            ok, msg = validate_path(val)
            if not ok:
                return _json_or_redirect(False, f'{label}无效: {msg}', '/hardlink', status=400)
        if _paths_overlap(source_dir, dest_dir):
            return _json_or_redirect(False, '源目录与目标目录不能相同或互相包含', '/hardlink', status=400)
        if min_file_age is None or min_file_age < 0 or min_file_age > 86400:
            return _json_or_redirect(False, '最小文件年龄必须在 0-86400 秒之间', '/hardlink', status=400)
        if delete_cooldown_seconds is None or delete_cooldown_seconds < 0 or delete_cooldown_seconds > 86400:
            return _json_or_redirect(False, '删除联动冷却秒数必须在 0-86400 秒之间', '/hardlink', status=400)
        if delete_max_deletes_per_run is None or delete_max_deletes_per_run < 1 or delete_max_deletes_per_run > 1000:
            return _json_or_redirect(False, '删除联动单次最大删除必须在 1-1000 之间', '/hardlink', status=400)

        path_changed = (
            task.source_dir != source_dir
            or task.dest_dir != dest_dir
            or bool(task.create_folder) != bool(create_folder)
        )
        invalidated = {'maps': 0, 'cache': 0, 'compat': 0}
        if path_changed:
            invalidated = _invalidate_hardlink_task_state(task)

        task.name = name
        task.source_dir = source_dir
        task.dest_dir = dest_dir
        task.extensions = extensions
        task.exclude_dirs = exclude_dirs
        task.exclude_extensions = exclude_extensions
        task.create_folder = create_folder
        task.use_cache = use_cache
        task.min_file_age_seconds = min_file_age
        task.monitor_source_delete = monitor_source_delete
        task.monitor_dest_delete = monitor_dest_delete
        task.delete_downloader_id = delete_downloader_id
        task.delete_notifier_id = delete_notifier_id
        task.delete_cooldown_seconds = delete_cooldown_seconds
        task.delete_max_deletes_per_run = delete_max_deletes_per_run
        task.delete_dry_run = delete_dry_run
        task.delete_notify_on_delete = delete_notify_on_delete
        task.delete_notify_on_risky_delete = delete_notify_on_risky_delete
        db.session.commit()
        log_operation(
            'hardlink_task_updated',
            'HardlinkTask',
            task.id,
            task.name,
            f"path_changed={path_changed}; maps={invalidated['maps']}; cache={invalidated['cache']}; compat={invalidated['compat']}",
        )

        payload = _hardlink_payload()
        html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
        message = '硬链接任务已更新并生效'
        if path_changed:
            message += f"；路径配置变更，已清理旧映射 {invalidated['maps']} 条、缓存 {invalidated['cache']} 条；旧目标目录文件不会自动移动"
        return _json_or_redirect(True, message, '/hardlink', html=html, target='hardlinkJobsPanel')

    @web_bp.route('/hardlink/toggle/<int:task_id>', methods=['POST'])
    def hardlink_toggle(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)
        task.enabled = not task.enabled
        db.session.commit()
        log_operation('hardlink_task_toggled', 'HardlinkTask', task.id, task.name, f"状态: {'已启用' if task.enabled else '已禁用'}")
        payload = _hardlink_payload()
        html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'任务 {task.name} 已{"启用" if task.enabled else "禁用"}', '/hardlink', html=html, target='hardlinkJobsPanel')

    @web_bp.route('/hardlink/delete/<int:task_id>', methods=['POST'])
    def hardlink_delete(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)
        task_name = task.name
        invalidated = _invalidate_hardlink_task_state(task)
        CronJob.query.filter_by(task_type='batch_hardlink', target_id=task.id).delete(synchronize_session=False)
        db.session.delete(task)
        db.session.commit()
        log_operation(
            'hardlink_task_deleted',
            'HardlinkTask',
            task_id,
            task_name,
            f"maps={invalidated['maps']}; cache={invalidated['cache']}; compat={invalidated['compat']}",
        )
        payload = _hardlink_payload()
        html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '任务已删除（仅删除任务与映射，不删除真实文件）', '/hardlink', html=html, target='hardlinkJobsPanel')

    @web_bp.route('/hardlink/enqueue/<int:task_id>', methods=['POST'])
    def hardlink_enqueue(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)
        row, _created, message = enqueue_job('hardlink', target_id=task.id, source='web')
        if not row:
            return _json_or_redirect(False, message, '/hardlink', status=400)
        log_operation('job_enqueued', 'JobQueue', row.id, task.name, message)
        payload = _hardlink_payload()
        html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'{message}（任务 #{row.id}）', '/hardlink', html=html, target='hardlinkJobsPanel')

    @web_bp.route('/hardlink/batch/<int:task_id>', methods=['POST'])
    @web_bp.route('/hardlink/execute/<int:task_id>', methods=['POST'])
    def hardlink_execute(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)
        if task.enabled and _worker_is_live():
            row, _created, message = enqueue_job('hardlink', target_id=task.id, source='web')
            if row:
                log_operation('job_enqueued', 'JobQueue', row.id, task.name, message)
                payload = _hardlink_payload()
                html = render_template('_hardlink_jobs_panel.html', **payload) if _wants_json() else None
                return _json_or_redirect(True, f'{message}，已提交后台执行（任务 #{row.id}）', '/hardlink', html=html, target='hardlinkJobsPanel')
        report = run_preflight_checks('hardlink', task=task, get_config=get_config)
        if not report['ok']:
            return _json_or_redirect(False, f'执行前检查失败: {_guard_message(report)}', '/hardlink', status=400)
        ok, msg = run_hardlink_once(task_id)
        if _wants_json():
            payload = _hardlink_payload()
            html = render_template('_hardlink_jobs_panel.html', **payload)
            return _json_or_redirect(ok, msg, '/hardlink', html=html if ok else None, target='hardlinkJobsPanel', status=200 if ok else 400)
        return _json_or_redirect(ok, msg, '/hardlink')

    @web_bp.route('/hardlink/preflight/<int:task_id>', methods=['POST'])
    def hardlink_preflight(task_id):
        task = db.session.get(HardlinkTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/hardlink', status=404)
        report = build_operation_preview('hardlink', task=task, get_config=get_config)
        msg = _guard_message(report)
        if _wants_json():
            return jsonify({'ok': report['ok'], 'message': msg, 'report': report})
        flash(msg, 'success' if report['ok'] else 'danger')
        return redirect('/hardlink')

    @web_bp.route('/delete-monitor')
    def delete_monitor_list():
        return render_template('delete_monitor.html', **_delete_payload())

    @web_bp.route('/delete-monitor/add', methods=['POST'])
    def delete_monitor_add_legacy():
        return _json_or_redirect(False, '删除联动任务入口已收敛，请到硬链接任务中配置删除联动', '/delete-monitor', status=400)


    @web_bp.route('/delete-monitor/update/<int:task_id>', methods=['POST'])
    def delete_monitor_update_legacy(task_id):
        return _json_or_redirect(False, '删除联动任务入口已收敛，请到硬链接任务中配置删除联动', '/delete-monitor', status=400)


    @web_bp.route('/delete-monitor/run/<int:task_id>', methods=['POST'])
    def delete_monitor_run_legacy(task_id):
        return _json_or_redirect(False, '独立删除任务已收敛，请改为执行硬链接任务', '/delete-monitor', status=400)


    @web_bp.route('/delete-monitor/toggle/<int:task_id>', methods=['POST'])
    def delete_monitor_toggle_legacy(task_id):
        return _json_or_redirect(False, '独立删除任务已收敛，请到硬链接任务中配置', '/delete-monitor', status=400)


    @web_bp.route('/delete-monitor/delete/<int:task_id>', methods=['POST'])
    def delete_monitor_delete_legacy(task_id):
        return _json_or_redirect(False, '独立删除任务已收敛，请到硬链接任务中配置', '/delete-monitor', status=400)


    @web_bp.route('/delete-monitor/pending/confirm/<int:pending_id>', methods=['POST'])
    def delete_pending_confirm(pending_id):
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/delete-monitor', status=403)
        pending = db.session.get(DeletePendingAction, pending_id)
        if not pending or pending.status != 'pending':
            return _json_or_redirect(False, '待确认记录不存在或已处理', '/delete-monitor', status=404)

        task_name, downloader, _notifier = _resolve_pending_executor(pending)
        if not downloader:
            return _json_or_redirect(False, '关联下载器不可用', '/delete-monitor', status=400)

        torrent_hash = (pending.torrent_hash or '').strip()
        if not torrent_hash:
            pending.status = 'rejected'
            pending.confirmed_at = db.func.now()
            db.session.commit()
            return _json_or_redirect(False, '待确认记录缺少种子哈希，已驳回', '/delete-monitor', status=400)

        ok = delete_torrent_func(downloader, torrent_hash)
        pending.status = 'confirmed' if ok else 'failed'
        pending.confirmed_at = db.func.now()
        db.session.commit()

        log_operation('pending_delete_confirmed' if ok else 'pending_delete_failed', 'DeletePendingAction', pending.id, task_name, f'手动确认删除种子 {torrent_hash}', ok)
        payload = _delete_payload()
        html = render_template('_delete_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(ok, '已确认删除并执行' if ok else '执行删除失败', '/delete-monitor', html=html if ok else None, target='deleteJobsPanel', status=200 if ok else 400)


    @web_bp.route('/delete-monitor/pending/bulk', methods=['POST'])
    def delete_pending_bulk():
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/delete-monitor', status=403)
        report = build_operation_preview('delete_pending_bulk', get_config=get_config)
        if not report['ok']:
            return _json_or_redirect(False, f'执行前检查失败: {_guard_message(report)}', '/delete-monitor', status=400)
        action = (request.form.get('bulk_action') or '').strip()
        ids = request.form.getlist('pending_ids')
        if not ids:
            return _json_or_redirect(False, '请先勾选待确认项', '/delete-monitor', status=400)
        if action not in {'confirm', 'reject'}:
            return _json_or_redirect(False, '无效的批量操作', '/delete-monitor', status=400)

        done = 0
        failed = 0
        for raw_id in ids:
            try:
                pid = int(raw_id)
            except Exception:
                failed += 1
                continue

            pending = db.session.get(DeletePendingAction, pid)
            if not pending or pending.status != 'pending':
                failed += 1
                continue

            if action == 'reject':
                pending.status = 'rejected'
                pending.confirmed_at = db.func.now()
                done += 1
                db.session.commit()
                continue

            _task_name, downloader, _notifier = _resolve_pending_executor(pending)
            torrent_hash = (pending.torrent_hash or '').strip()
            if not downloader or not torrent_hash:
                pending.status = 'failed'
                pending.confirmed_at = db.func.now()
                failed += 1
                db.session.commit()
                continue

            ok = delete_torrent_func(downloader, torrent_hash)
            pending.status = 'confirmed' if ok else 'failed'
            pending.confirmed_at = db.func.now()
            if ok:
                done += 1
            else:
                failed += 1
            db.session.commit()

        db.session.commit()
        msg = f'批量处理完成：成功 {done}，失败 {failed}'
        log_operation('pending_delete_bulk', 'DeletePendingAction', None, action, msg, failed == 0)
        payload = _delete_payload()
        html = render_template('_delete_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, msg, '/delete-monitor', html=html, target='deleteJobsPanel')

    @web_bp.route('/delete-monitor/pending/preview', methods=['POST'])
    def delete_pending_preview():
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/delete-monitor', status=403)
        report = build_operation_preview('delete_pending_bulk', get_config=get_config)
        return _json_or_redirect(True, _guard_message(report), '/delete-monitor')

    @web_bp.route('/delete-monitor/pending/reject/<int:pending_id>', methods=['POST'])
    def delete_pending_reject(pending_id):
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/delete-monitor', status=403)
        pending = db.session.get(DeletePendingAction, pending_id)
        if not pending or pending.status != 'pending':
            return _json_or_redirect(False, '待确认记录不存在或已处理', '/delete-monitor', status=404)
        pending.status = 'rejected'
        pending.confirmed_at = db.func.now()
        db.session.commit()
        log_operation('pending_delete_rejected', 'DeletePendingAction', pending.id, str(pending.task_id), f'手动驳回待确认记录 #{pending.id}')
        payload = _delete_payload()
        html = render_template('_delete_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '已驳回该待确认项', '/delete-monitor', html=html, target='deleteJobsPanel')

    @web_bp.route('/downloader')
    def downloader_list():
        return render_template('downloader.html', **_downloader_payload())

    @web_bp.route('/downloader/add', methods=['POST'])
    def downloader_add():
        name = (request.form.get('name') or '').strip()
        host = (request.form.get('host') or '').rstrip('/')
        port = request.form.get('port', type=int)
        if not name:
            return _json_or_redirect(False, '下载器名称不能为空', '/downloader', status=400)
        ok, msg = validate_host(host)
        if not ok:
            return _json_or_redirect(False, f'主机地址无效: {msg}', '/downloader', status=400)
        if port is None or port < 1 or port > 65535:
            return _json_or_redirect(False, '端口号必须在 1-65535', '/downloader', status=400)

        session_ttl_seconds = request.form.get('session_ttl_seconds', type=int)
        if session_ttl_seconds is not None and (session_ttl_seconds < 60 or session_ttl_seconds > 86400):
            return _json_or_redirect(False, '会话复用时长必须在 60-86400 秒', '/downloader', status=400)
        password = request.form.get('password') or ''
        if len(password) > 300:
            return _json_or_redirect(False, '密码过长（最大 300 字符）', '/downloader', status=400)

        d = Downloader(name=name, type=request.form.get('type', 'qbittorrent'), host=host, port=port, username=request.form.get('username'), proxy_url=(request.form.get('proxy_url') or '').strip() or None, category=(request.form.get('category') or '').strip(), session_ttl_seconds=session_ttl_seconds)
        d.set_password(password)
        db.session.add(d)
        db.session.commit()
        payload = _downloader_payload()
        html = render_template('_downloader_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '下载器已添加', '/downloader', html=html, target='downloaderJobsPanel')

    @web_bp.route('/downloader/test/<int:downloader_id>', methods=['POST'])
    def downloader_test(downloader_id):
        d = db.session.get(Downloader, downloader_id)
        if not d:
            return _json_or_redirect(False, '下载器不存在', '/downloader', status=404)
        torrents = list_torrents(d)
        ok = torrents is not None
        msg = f'连接成功，种子数: {len(torrents)}' if ok else '连接失败，请检查配置'
        log_operation('downloader_test', 'Downloader', d.id, d.name, msg, ok)
        if _wants_json():
            payload = _downloader_payload()
            html = render_template('_downloader_jobs_panel.html', **payload)
            return _json_or_redirect(ok, msg, '/downloader', html=html if ok else None, target='downloaderJobsPanel', status=200 if ok else 400)
        return _json_or_redirect(ok, msg, '/downloader')


    @web_bp.route('/downloader/update/<int:downloader_id>', methods=['POST'])
    def downloader_update(downloader_id):
        d = db.session.get(Downloader, downloader_id)
        if not d:
            return _json_or_redirect(False, '下载器不存在', '/downloader', status=404)

        name = (request.form.get('name') or '').strip()
        host = (request.form.get('host') or '').rstrip('/')
        port = request.form.get('port', type=int)
        if not name:
            return _json_or_redirect(False, '下载器名称不能为空', '/downloader', status=400)
        ok, msg = validate_host(host)
        if not ok:
            return _json_or_redirect(False, f'主机地址无效: {msg}', '/downloader', status=400)
        if port is None or port < 1 or port > 65535:
            return _json_or_redirect(False, '端口号必须在 1-65535', '/downloader', status=400)

        session_ttl_seconds = request.form.get('session_ttl_seconds', type=int)
        if session_ttl_seconds is not None and (session_ttl_seconds < 60 or session_ttl_seconds > 86400):
            return _json_or_redirect(False, '会话复用时长必须在 60-86400 秒', '/downloader', status=400)
        new_password = request.form.get('password') or ''
        if len(new_password) > 300:
            return _json_or_redirect(False, '密码过长（最大 300 字符）', '/downloader', status=400)

        d.name = name
        d.type = request.form.get('type', 'qbittorrent')
        d.host = host
        d.port = port
        d.username = request.form.get('username')
        d.proxy_url = (request.form.get('proxy_url') or '').strip() or None
        d.category = (request.form.get('category') or '').strip()
        d.session_ttl_seconds = session_ttl_seconds
        if new_password.strip():
            d.set_password(new_password)
        db.session.commit()
        log_operation('downloader_updated', 'Downloader', d.id, d.name)
        payload = _downloader_payload()
        html = render_template('_downloader_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '下载器已更新并生效', '/downloader', html=html, target='downloaderJobsPanel')

    @web_bp.route('/downloader/toggle/<int:downloader_id>', methods=['POST'])
    def downloader_toggle(downloader_id):
        d = db.session.get(Downloader, downloader_id)
        if not d:
            return _json_or_redirect(False, '下载器不存在', '/downloader', status=404)
        d.enabled = not d.enabled
        db.session.commit()
        payload = _downloader_payload()
        html = render_template('_downloader_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'下载器 {d.name} 已{"启用" if d.enabled else "禁用"}', '/downloader', html=html, target='downloaderJobsPanel')

    @web_bp.route('/downloader/delete/<int:downloader_id>', methods=['POST'])
    def downloader_delete(downloader_id):
        d = db.session.get(Downloader, downloader_id)
        if not d:
            return _json_or_redirect(False, '下载器不存在', '/downloader', status=404)
        HardlinkTask.query.filter_by(delete_downloader_id=d.id).update({'delete_downloader_id': None}, synchronize_session=False)
        DeleteMonitorTask.query.filter_by(downloader_id=d.id).update({'downloader_id': None}, synchronize_session=False)
        FileLinkMap.query.filter_by(downloader_id=d.id).update({'downloader_id': None}, synchronize_session=False)
        db.session.delete(d)
        db.session.commit()
        payload = _downloader_payload()
        html = render_template('_downloader_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '下载器已删除', '/downloader', html=html, target='downloaderJobsPanel')

    @web_bp.route('/notifier')
    def notifier_list():
        return render_template('notifier.html', **_notifier_payload())

    @web_bp.route('/notifier/add', methods=['POST'])
    def notifier_add():
        name = (request.form.get('name') or '').strip()
        api_key = (request.form.get('api_key') or '').strip()
        if not name or not api_key:
            return _json_or_redirect(False, '通知器名称和API Key不能为空', '/notifier', status=400)
        if len(api_key) > 300:
            return _json_or_redirect(False, 'API Key 过长（最大 300 字符）', '/notifier', status=400)
        n = Notifier(name=name, type=request.form.get('type', 'telegram'), api_key='', chat_id=request.form.get('chat_id'), proxy_url=(request.form.get('proxy_url') or '').strip() or None)
        n.set_api_key(api_key)
        db.session.add(n)
        db.session.commit()
        payload = _notifier_payload()
        html = render_template('_notifier_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '通知器已添加', '/notifier', html=html, target='notifierJobsPanel')

    @web_bp.route('/notifier/test/<int:notifier_id>', methods=['POST'])
    def notifier_test(notifier_id):
        n = db.session.get(Notifier, notifier_id)
        if not n:
            return _json_or_redirect(False, '通知器不存在', '/notifier', status=404)
        ok = send_notification(n, 'Hardlink Manager 测试通知')
        if _wants_json():
            payload = _notifier_payload()
            html = render_template('_notifier_jobs_panel.html', **payload)
            return _json_or_redirect(ok, '发送成功' if ok else '发送失败', '/notifier', html=html if ok else None, target='notifierJobsPanel', status=200 if ok else 400)
        return _json_or_redirect(ok, '发送成功' if ok else '发送失败', '/notifier')


    @web_bp.route('/notifier/update/<int:notifier_id>', methods=['POST'])
    def notifier_update(notifier_id):
        n = db.session.get(Notifier, notifier_id)
        if not n:
            return _json_or_redirect(False, '通知器不存在', '/notifier', status=404)

        name = (request.form.get('name') or '').strip()
        api_key = (request.form.get('api_key') or '').strip()
        if not name:
            return _json_or_redirect(False, '通知器名称不能为空', '/notifier', status=400)
        if len(api_key) > 300:
            return _json_or_redirect(False, 'API Key 过长（最大 300 字符）', '/notifier', status=400)

        n.name = name
        n.type = request.form.get('type', 'telegram')
        if api_key:
            n.set_api_key(api_key)
        n.chat_id = request.form.get('chat_id')
        n.proxy_url = (request.form.get('proxy_url') or '').strip() or None
        db.session.commit()
        log_operation('notifier_updated', 'Notifier', n.id, n.name)
        payload = _notifier_payload()
        html = render_template('_notifier_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '通知器已更新并生效', '/notifier', html=html, target='notifierJobsPanel')

    @web_bp.route('/notifier/toggle/<int:notifier_id>', methods=['POST'])
    def notifier_toggle(notifier_id):
        n = db.session.get(Notifier, notifier_id)
        if not n:
            return _json_or_redirect(False, '通知器不存在', '/notifier', status=404)
        n.enabled = not n.enabled
        db.session.commit()
        payload = _notifier_payload()
        html = render_template('_notifier_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'通知器 {n.name} 已{"启用" if n.enabled else "禁用"}', '/notifier', html=html, target='notifierJobsPanel')

    @web_bp.route('/notifier/delete/<int:notifier_id>', methods=['POST'])
    def notifier_delete(notifier_id):
        n = db.session.get(Notifier, notifier_id)
        if not n:
            return _json_or_redirect(False, '通知器不存在', '/notifier', status=404)
        HardlinkTask.query.filter_by(delete_notifier_id=n.id).update({'delete_notifier_id': None}, synchronize_session=False)
        DeleteMonitorTask.query.filter_by(notifier_id=n.id).update({'notifier_id': None}, synchronize_session=False)
        db.session.delete(n)
        db.session.commit()
        payload = _notifier_payload()
        html = render_template('_notifier_jobs_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '通知器已删除', '/notifier', html=html, target='notifierJobsPanel')


    def _mapping_filter_query(q='', hash_state='all', source_type='all', fail_state='all'):
        mapping_q = FileLinkMap.query.filter(FileLinkMap.deleted_at.is_(None))
        if q:
            like = contains_pattern(q)
            mapping_q = mapping_q.filter(
                (FileLinkMap.source_path.like(like, escape='\\')) |
                (FileLinkMap.dest_path.like(like, escape='\\')) |
                (FileLinkMap.torrent_hash.like(like, escape='\\'))
            )
        if hash_state == 'linked':
            mapping_q = mapping_q.filter(FileLinkMap.torrent_hash.isnot(None))
        elif hash_state == 'unlinked':
            mapping_q = mapping_q.filter(FileLinkMap.torrent_hash.is_(None))
        if source_type == 'manual':
            mapping_q = mapping_q.filter(FileLinkMap.source_type == 'manual')
        elif source_type == 'downloader':
            mapping_q = mapping_q.filter(FileLinkMap.source_type == 'downloader')
        elif source_type == 'pending':
            mapping_q = mapping_q.filter(FileLinkMap.source_type == 'pending')
        if fail_state == 'failed':
            mapping_q = mapping_q.filter(db.func.coalesce(FileLinkMap.backfill_fail_count, 0) > 0)
        elif fail_state == 'permanent':
            mapping_q = mapping_q.filter(db.func.coalesce(FileLinkMap.backfill_fail_count, 0) > 2)
        return mapping_q

    MAPPING_BULK_MAX_ROWS = 500
    MAPPING_RETRY_MAX_ROWS = 100
    MAPPING_CACHE_BULK_MAX_ROWS = 500

    def _bulk_scope_rows(max_rows):
        scope = (request.form.get('scope') or 'page').strip().lower()
        if scope == 'filtered':
            q = (request.form.get('q') or '').strip()
            hash_state = (request.form.get('hash_state') or 'all').strip()
            source_type = (request.form.get('source_type') or 'all').strip()
            fail_state = (request.form.get('fail_state') or 'all').strip()
            query = _mapping_filter_query(q=q, hash_state=hash_state, source_type=source_type, fail_state=fail_state).order_by(FileLinkMap.id.asc())
            total = query.count()
            rows = query.limit(max_rows).all() if max_rows else query.all()
            return rows, scope, total
        raw_ids = request.form.getlist('map_ids')
        ids = []
        for value in raw_ids:
            try:
                ids.append(int(value))
            except Exception:
                continue
        ids = sorted({value for value in ids if value > 0})
        if not ids:
            return [], scope, 0
        rows = FileLinkMap.query.filter(FileLinkMap.id.in_(ids), FileLinkMap.deleted_at.is_(None)).all()
        return rows, scope, len(ids)

    def _bulk_truncated_note(scope, total, count, cap):
        if scope == 'filtered' and total > count:
            return f'；筛选共 {total} 条，本次最多处理 {cap} 条，请重复操作'
        return ''

    def _cache_filter_query(q=''):
        cache_q = HardlinkCache.query
        if q:
            like = contains_pattern(q)
            cache_q = cache_q.filter(
                (HardlinkCache.source_path.like(like, escape='\\')) |
                (HardlinkCache.dest_path.like(like, escape='\\'))
            )
        return cache_q

    def _cache_bulk_scope_rows(max_rows):
        scope = (request.form.get('scope') or 'page').strip().lower()
        if scope == 'filtered':
            q = (request.form.get('q') or '').strip()
            query = _cache_filter_query(q=q).order_by(HardlinkCache.id.asc())
            total = query.count()
            rows = query.limit(max_rows).all() if max_rows else query.all()
            return rows, scope, total
        raw_ids = request.form.getlist('cache_ids')
        ids = []
        for value in raw_ids:
            try:
                ids.append(int(value))
            except Exception:
                continue
        ids = sorted({value for value in ids if value > 0})
        if not ids:
            return [], scope, 0
        rows = HardlinkCache.query.filter(HardlinkCache.id.in_(ids)).all()
        return rows, scope, len(ids)

    def _mapping_payload(page=None, cache_page=None, q=None, hash_state=None, source_type=None, panel_view=None, per_page=None, fail_state=None):
        page = max(page if page is not None else request.args.get('page', 1, type=int), 1)
        cache_page = max(cache_page if cache_page is not None else request.args.get('cache_page', 1, type=int), 1)
        q = (q if q is not None else request.args.get('q') or '').strip()
        hash_state = (hash_state if hash_state is not None else request.args.get('hash_state') or 'all').strip()
        source_type = (source_type if source_type is not None else request.args.get('source_type') or 'all').strip()
        fail_state = (fail_state if fail_state is not None else request.args.get('fail_state') or 'all').strip()
        panel_view = (panel_view if panel_view is not None else request.args.get('panel_view') or 'mapping').strip().lower()
        if panel_view not in {'mapping', 'cache'}:
            panel_view = 'mapping'
        if fail_state not in {'all', 'failed', 'permanent'}:
            fail_state = 'all'
        allowed_per_page = {10, 20, 50, 100}
        per_page_val = per_page if per_page is not None else request.args.get('per_page', 20, type=int)
        if per_page_val not in allowed_per_page:
            per_page_val = 20

        mappings = []
        map_total_pages = 1
        map_total = 0
        caches = []
        cache_total_pages = 1
        cache_total = 0

        if panel_view == 'mapping':
            mapping_q = _mapping_filter_query(q=q, hash_state=hash_state, source_type=source_type, fail_state=fail_state)
            mapping_q = mapping_q.order_by(FileLinkMap.created_at.desc())
            mapping_pg = mapping_q.paginate(page=page, per_page=per_page_val, error_out=False)
            if mapping_pg.pages and page > mapping_pg.pages:
                page = mapping_pg.pages
                mapping_pg = mapping_q.paginate(page=page, per_page=per_page_val, error_out=False)
            mappings = mapping_pg.items
            map_total_pages = max(mapping_pg.pages, 1)
            map_total = int(mapping_pg.total or 0)
        else:
            cache_q = _cache_filter_query(q=q).order_by(HardlinkCache.created_at.desc())
            cache_pg = cache_q.paginate(page=cache_page, per_page=per_page_val, error_out=False)
            if cache_pg.pages and cache_page > cache_pg.pages:
                cache_page = cache_pg.pages
                cache_pg = cache_q.paginate(page=cache_page, per_page=per_page_val, error_out=False)
            caches = cache_pg.items
            cache_total_pages = max(cache_pg.pages, 1)
            cache_total = int(cache_pg.total or 0)

        return {
            'mappings': mappings,
            'map_page': page,
            'map_total_pages': map_total_pages,
            'map_total': map_total,
            'caches': caches,
            'cache_page': cache_page,
            'cache_total_pages': cache_total_pages,
            'cache_total': cache_total,
            'q': q,
            'hash_state': hash_state,
            'source_type': source_type,
            'fail_state': fail_state,
            'panel_view': panel_view,
            'per_page': per_page_val,
            'per_page_options': [10, 20, 50, 100],
        }

    @web_bp.route('/mapping')
    def mapping_list():
        payload = _mapping_payload()
        return render_template('mapping.html', **payload)


    @web_bp.route('/mapping/link/bulk-delete', methods=['POST'])
    def mapping_link_bulk_delete():
        rows, scope, total = _bulk_scope_rows(MAPPING_BULK_MAX_ROWS)
        if not rows:
            message = '筛选结果为空' if scope == 'filtered' else '请先勾选要删除的映射记录'
            return _json_or_redirect(False, message, '/mapping', status=400)

        count = 0
        map_ids = [row.id for row in rows]
        source_paths = [row.source_path for row in rows]
        DeletePendingAction.query.filter(DeletePendingAction.file_map_id.in_(map_ids)).delete(synchronize_session=False)
        HardlinkCache.query.filter(HardlinkCache.source_path.in_(source_paths)).delete(synchronize_session=False)
        for row in rows:
            log_operation('mapping_record_deleted', 'FileLinkMap', row.id, row.source_path, f'批量删除映射: {row.dest_path}', commit=False)
            db.session.delete(row)
            count += 1
        db.session.commit()
        message = f'已批量删除 {count} 条映射记录' + _bulk_truncated_note(scope, total, count, MAPPING_BULK_MAX_ROWS)
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, message, '/mapping', html=html, target='mappingPanel')

    @web_bp.route('/mapping/link/clear', methods=['POST'])
    def mapping_link_clear():
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/mapping', status=403)
        DeletePendingAction.query.delete(synchronize_session=False)
        count = FileLinkMap.query.delete(synchronize_session=False)
        HardlinkCache.query.delete(synchronize_session=False)
        db.session.commit()
        log_operation('mapping_cleared', 'FileLinkMap', None, '全部映射', f'清理 {count} 条映射记录')
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'已清理 {count} 条映射记录', '/mapping', html=html, target='mappingPanel')


    @web_bp.route('/mapping/link/delete', methods=['POST'])
    def mapping_link_delete():
        map_id = request.form.get('map_id', type=int)
        if not map_id:
            return _json_or_redirect(False, 'map_id 不能为空', '/mapping', status=400)
        row = db.session.get(FileLinkMap, map_id)
        if not row:
            return _json_or_redirect(False, '映射记录不存在', '/mapping', status=404)
        src = row.source_path
        dst = row.dest_path
        DeletePendingAction.query.filter_by(file_map_id=row.id).delete(synchronize_session=False)
        HardlinkCache.query.filter_by(source_path=src).delete(synchronize_session=False)
        db.session.delete(row)
        db.session.commit()
        log_operation('mapping_record_deleted', 'FileLinkMap', map_id, src, f'手动删除映射: {dst}')
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '映射记录已删除', '/mapping', html=html, target='mappingPanel')

    @web_bp.route('/mapping/link/retry', methods=['POST'])
    def mapping_link_retry():
        map_id = request.form.get('map_id', type=int)
        if not map_id:
            return _json_or_redirect(False, 'map_id 不能为空', '/mapping', status=400)
        row = db.session.get(FileLinkMap, map_id)
        if not row or row.deleted_at:
            return _json_or_redirect(False, '映射记录不存在或已删除', '/mapping', status=404)
        if row.torrent_hash:
            payload = _mapping_payload()
            html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
            return _json_or_redirect(True, '该映射已关联种子，无需重试', '/mapping', html=html, target='mappingPanel')

        retry_mode = (request.form.get('retry_mode') or 'fast').strip().lower()
        deep_retry = retry_mode == 'deep'

        existing_job = JobQueue.query.filter(
            JobQueue.run_key == f'backfill_single:{map_id}',
            JobQueue.status.in_(('queued', 'running')),
        ).first()
        if existing_job:
            payload = _mapping_payload()
            html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
            return _json_or_redirect(
                True,
                f'该映射已有后台重试任务（#{existing_job.id}），请稍后刷新',
                '/mapping',
                html=html,
                target='mappingPanel',
                extra={'job_id': existing_job.id, 'refresh_after_ms': 3000},
            )

        if deep_retry and _worker_is_live():
            job, _created, queue_msg = enqueue_job(
                'backfill_single',
                target_id=map_id,
                source='web',
                payload={'deep_retry': True},
                job_name='单条映射回填（深度重试）',
            )
            if job:
                log_operation('job_enqueued', 'JobQueue', job.id, '单条映射回填（深度重试）', queue_msg)
                payload = _mapping_payload()
                html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
                return _json_or_redirect(
                    True,
                    f'{queue_msg}，已提交后台深度重试（任务 #{job.id}）',
                    '/mapping',
                    html=html,
                    target='mappingPanel',
                    extra={'job_id': job.id, 'refresh_after_ms': 3000},
                )
            return _json_or_redirect(False, queue_msg or '深度重试入队失败', '/mapping', status=400)

        ok, msg = run_backfill_for_map_id(map_id, deep_retry=deep_retry)
        db.session.refresh(row)
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        if ok and row.torrent_hash:
            log_operation('mapping_retry_linked', 'FileLinkMap', row.id, row.source_path, f'已关联 hash={row.torrent_hash}')
            return _json_or_redirect(True, f'重试成功：已关联种子（{row.torrent_hash}）', '/mapping', html=html, target='mappingPanel')

        reason = ''
        last_log = OperationLog.query.filter(
            OperationLog.target_id == map_id,
            OperationLog.operation_type.in_(('backfill_skipped', 'backfill_conflict')),
        ).order_by(OperationLog.created_at.desc()).first()
        if last_log and last_log.message:
            reason = str(last_log.message).split(';')[0].strip()
        if reason:
            msg = f'{msg}；原因: {reason}'
        if reason == 'candidate_empty_skip_fast':
            msg += '；建议使用深度重试'
        elif reason in {'filelist_no_match', 'candidate_empty_fallback_no_match'}:
            msg += '；请检查 qB 文件名/大小、路径或分类过滤'
        elif reason == 'missing_basename_or_size':
            msg += '；映射记录缺少文件大小，请重新扫描硬链接'
        return _json_or_redirect(False, f'重试完成但未关联成功：{msg}', '/mapping', html=html, target='mappingPanel', status=400)

    @web_bp.route('/mapping/link/reset-fail/<int:map_id>', methods=['POST'])
    def mapping_link_reset_fail(map_id):
        row = db.session.get(FileLinkMap, map_id)
        if not row or row.deleted_at:
            return _json_or_redirect(False, '映射记录不存在或已删除', '/mapping', status=404)
        if _mapping_backfill_running(row):
            return _json_or_redirect(False, '该映射正在回填，请等待完成后再重置', '/mapping', status=409)
        remaining = _mapping_reset_cooldown_remaining(row.id)
        if remaining > 0:
            return _json_or_redirect(False, f'重置过于频繁，请等待 {remaining} 秒后再试', '/mapping', status=429)
        row.backfill_fail_count = 0
        row.backfill_last_attempt_at = None
        db.session.commit()
        log_operation('mapping_backfill_fail_reset', 'FileLinkMap', row.id, row.source_path, '手动重置回填失败计数')
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '回填失败计数已重置，可再次参与回填', '/mapping', html=html, target='mappingPanel')

    @web_bp.route('/mapping/link/reset-fail-bulk', methods=['POST'])
    def mapping_link_reset_fail_bulk():
        rows, scope, total = _bulk_scope_rows(MAPPING_BULK_MAX_ROWS)
        if not rows:
            message = '筛选结果为空' if scope == 'filtered' else '请先勾选要重置的映射记录'
            return _json_or_redirect(False, message, '/mapping', status=400)
        reset = 0
        skipped_running = 0
        skipped_cooldown = 0
        for row in rows:
            if _mapping_backfill_running(row):
                skipped_running += 1
                continue
            if _mapping_reset_cooldown_remaining(row.id) > 0:
                skipped_cooldown += 1
                continue
            row.backfill_fail_count = 0
            row.backfill_last_attempt_at = None
            log_operation('mapping_backfill_fail_reset', 'FileLinkMap', row.id, row.source_path, '批量重置回填失败计数', commit=False)
            reset += 1
        db.session.commit()
        message = f'已重置 {reset} 条失败计数' + _bulk_truncated_note(scope, total, len(rows), MAPPING_BULK_MAX_ROWS)
        if skipped_running:
            message += f'，{skipped_running} 条正在回填已跳过'
        if skipped_cooldown:
            message += f'，{skipped_cooldown} 条处于冷却中已跳过'
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(reset > 0, message, '/mapping', html=html, target='mappingPanel', status=200 if reset > 0 else 400)

    @web_bp.route('/mapping/link/retry-bulk', methods=['POST'])
    def mapping_link_retry_bulk():
        retry_mode = (request.form.get('retry_mode') or 'fast').strip().lower()
        deep_retry = retry_mode == 'deep'
        if deep_retry and not _worker_is_live():
            return _json_or_redirect(False, '批量深度重试需要 worker 在线，请先启动 worker', '/mapping', status=400)
        if not _worker_is_live():
            return _json_or_redirect(False, '批量重试需要 worker 在线；单条快速重试可直接使用', '/mapping', status=400)
        rows, scope, total = _bulk_scope_rows(MAPPING_RETRY_MAX_ROWS)
        if not rows:
            message = '筛选结果为空' if scope == 'filtered' else '请先勾选要重试的映射记录'
            return _json_or_redirect(False, message, '/mapping', status=400)
        job_ids = []
        skipped_linked = 0
        skipped_running = 0
        for row in rows:
            if row.torrent_hash:
                skipped_linked += 1
                continue
            if _mapping_backfill_running(row):
                skipped_running += 1
                continue
            job, _created, queue_msg = enqueue_job(
                'backfill_single',
                target_id=row.id,
                source='web',
                payload={'deep_retry': deep_retry},
                job_name=f'批量映射重试（{"深度" if deep_retry else "快速"}）',
            )
            if job:
                job_ids.append(job.id)
                log_operation('job_enqueued', 'JobQueue', job.id, row.source_path, queue_msg, commit=False)
        db.session.commit()
        message = f'已提交 {len(job_ids)} 条后台映射重试' + _bulk_truncated_note(scope, total, len(rows), MAPPING_RETRY_MAX_ROWS)
        if skipped_linked:
            message += f'，{skipped_linked} 条已关联已跳过'
        if skipped_running:
            message += f'，{skipped_running} 条正在回填已跳过'
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(bool(job_ids), message, '/mapping', html=html, target='mappingPanel', status=200 if job_ids else 400, extra={'job_ids': job_ids, 'refresh_after_ms': 5000})


    @web_bp.route('/mapping/cache/delete', methods=['POST'])
    def mapping_cache_delete():
        source_path = (request.form.get('source_path') or '').strip()
        if not source_path:
            return _json_or_redirect(False, 'source_path 不能为空', '/mapping', status=400)
        row = HardlinkCache.query.filter_by(source_path=source_path).first()
        if not row:
            return _json_or_redirect(False, '缓存记录不存在', '/mapping', status=404)
        db.session.delete(row)
        db.session.commit()
        log_operation('cache_record_deleted', 'HardlinkCache', row.id, source_path, '手动删除缓存记录')
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, '缓存记录已删除，可再次硬链接', '/mapping', html=html, target='mappingPanel')

    @web_bp.route('/mapping/cache/bulk-delete', methods=['POST'])
    def mapping_cache_bulk_delete():
        rows, scope, total = _cache_bulk_scope_rows(MAPPING_CACHE_BULK_MAX_ROWS)
        if not rows:
            message = '筛选结果为空' if scope == 'filtered' else '请先勾选要删除的缓存记录'
            return _json_or_redirect(False, message, '/mapping', status=400)

        count = 0
        for row in rows:
            log_operation('cache_record_deleted', 'HardlinkCache', row.id, row.source_path, '批量删除缓存记录', commit=False)
            db.session.delete(row)
            count += 1
        db.session.commit()
        message = f'已批量删除 {count} 条缓存记录' + _bulk_truncated_note(scope, total, count, MAPPING_CACHE_BULK_MAX_ROWS)
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, message, '/mapping', html=html, target='mappingPanel')


    @web_bp.route('/mapping/cache/clear', methods=['POST'])
    def mapping_cache_clear():
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/mapping', status=403)
        count = HardlinkCache.query.delete()
        db.session.commit()
        log_operation('cache_cleared', 'HardlinkCache', None, '全部缓存', f'清理 {count} 条缓存')
        payload = _mapping_payload()
        html = render_template('_mapping_panel.html', **payload) if _wants_json() else None
        return _json_or_redirect(True, f'已清理 {count} 条缓存', '/mapping', html=html, target='mappingPanel')

    def _recycle_payload():
        items = RecycleItem.query.order_by(RecycleItem.created_at.desc()).limit(300).all()
        return {'items': items, 'settings_passphrase_required': bool((get_config('critical_action_passphrase', '') or '').strip())}

    def _recycle_path_allowed(path_value):
        try:
            target = Path(path_value).resolve(strict=False)
        except Exception:
            return False
        roots = [Path((get_config('delete_recycle_bin_dir', '/app/data/recycle') or '/app/data/recycle')).resolve(strict=False), (Path(current_app.instance_path) / 'recycle').resolve(strict=False)]
        for root in roots:
            try:
                target.relative_to(root)
                return True
            except Exception:
                continue
        return False

    @web_bp.route('/recycle')
    def recycle_list():
        return render_template('recycle.html', **_recycle_payload())

    @web_bp.route('/recycle/restore/<int:item_id>', methods=['POST'])
    def recycle_restore(item_id):
        item = db.session.get(RecycleItem, item_id)
        if not item or item.restored_at:
            return _json_or_redirect(False, '回收站记录不存在或已恢复', '/recycle', status=404)
        if not _recycle_path_allowed(item.recycled_path):
            return _json_or_redirect(False, '回收站路径非法', '/recycle', status=400)
        ok, msg = validate_path(item.original_path)
        if not ok:
            return _json_or_redirect(False, f'原路径不可恢复: {msg}', '/recycle', status=400)
        source = Path(item.recycled_path)
        target = Path(item.original_path)
        if not source.exists() or not source.is_file():
            return _json_or_redirect(False, '回收文件不存在', '/recycle', status=404)
        if target.exists():
            return _json_or_redirect(False, '原路径已存在同名文件，无法自动恢复', '/recycle', status=409)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            item.restored_at = datetime.now(UTC)
            db.session.commit()
            log_operation('recycle_restored', 'RecycleItem', item.id, item.original_path, f'从回收站恢复: {item.recycled_path}')
            return _json_or_redirect(True, '文件已恢复到原路径', '/recycle')
        except Exception as exc:
            db.session.rollback()
            return _json_or_redirect(False, f'恢复失败: {exc}', '/recycle', status=400)

    @web_bp.route('/recycle/delete/<int:item_id>', methods=['POST'])
    def recycle_delete(item_id):
        item = db.session.get(RecycleItem, item_id)
        if not item:
            return _json_or_redirect(False, '回收站记录不存在', '/recycle', status=404)
        if not item.restored_at and not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/recycle', status=403)
        if not _recycle_path_allowed(item.recycled_path):
            return _json_or_redirect(False, '回收站路径非法', '/recycle', status=400)
        try:
            path = Path(item.recycled_path)
            if path.exists() and path.is_file():
                path.unlink()
            db.session.delete(item)
            db.session.commit()
            log_operation('recycle_deleted', 'RecycleItem', item_id, item.original_path, '永久删除回收站文件')
            return _json_or_redirect(True, '回收站文件已永久删除', '/recycle')
        except Exception as exc:
            db.session.rollback()
            return _json_or_redirect(False, f'删除失败: {exc}', '/recycle', status=400)

    @web_bp.route('/logs')
    def logs_list():
        page = max(request.args.get('page', 1, type=int), 1)
        exec_page = max(request.args.get('exec_page', 1, type=int), 1)
        q = (request.args.get('q') or '').strip()
        op = (request.args.get('op') or '').strip()
        exec_id = (request.args.get('execution_id') or '').strip()
        success = (request.args.get('success') or 'all').strip()
        exec_status = (request.args.get('exec_status') or 'all').strip()
        panel_view = (request.args.get('panel_view') or 'logs').strip().lower()
        if panel_view not in {'logs', 'executions'}:
            panel_view = 'logs'
        allowed_per_page = {10, 20, 50, 100}
        per_page = request.args.get('per_page', 20, type=int)
        if per_page not in allowed_per_page:
            per_page = 20

        log_q = OperationLog.query
        if q:
            like = contains_pattern(q)
            log_q = log_q.filter(
                (OperationLog.message.like(like, escape='\\')) |
                (OperationLog.target_name.like(like, escape='\\')) |
                (OperationLog.operation_type.like(like, escape='\\')) |
                (OperationLog.target_type.like(like, escape='\\'))
            )
        if op:
            log_q = log_q.filter(OperationLog.operation_type == op)
        if success == 'ok':
            log_q = log_q.filter(OperationLog.success.is_(True))
        elif success == 'fail':
            log_q = log_q.filter(OperationLog.success.is_(False))
        if exec_id:
            try:
                log_q = log_q.filter(OperationLog.execution_id == int(exec_id))
            except Exception:
                pass

        pagination = log_q.order_by(OperationLog.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
        operations = [r[0] for r in db.session.query(OperationLog.operation_type).distinct().order_by(OperationLog.operation_type.asc()).all()]
        operation_options = [(item, _op_type_label(item)) for item in operations]

        executions_q = JobExecutionLog.query.order_by(JobExecutionLog.started_at.desc())
        if exec_status in {'running', 'success', 'failed'}:
            executions_q = executions_q.filter(JobExecutionLog.status == exec_status)
        executions_pg = executions_q.paginate(page=exec_page, per_page=per_page, error_out=False)
        return render_template(
            'logs.html',
            logs=pagination.items,
            page=page,
            total_pages=max(pagination.pages, 1),
            executions=executions_pg.items,
            exec_page=exec_page,
            exec_total_pages=max(executions_pg.pages, 1),
            q=q,
            op=op,
            execution_id=exec_id,
            success=success,
            operations=operations,
            exec_status=exec_status,
            operation_options=operation_options,
            operation_type_labels=OPERATION_TYPE_LABELS,
            operation_type_labeler=_op_type_label,
            panel_view=panel_view,
            per_page=per_page,
            per_page_options=[10, 20, 50, 100],
        )

    @web_bp.route('/logs/clear', methods=['POST'])
    def logs_clear():
        if not _critical_guard():
            log_operation('security_critical_guard_failed', 'OperationLog', None, 'logs_clear', 'critical_guard_failed', False)
            flash('关键操作口令错误，已拒绝清空日志', 'danger')
            return redirect('/logs')
        OperationLog.query.delete()
        db.session.commit()
        log_operation('logs_cleared', 'OperationLog', None, 'logs_clear', 'all_logs_deleted')
        flash('操作日志已清空', 'success')
        return redirect('/logs')

    def _settings_page_payload():
        settings = {c.key: c.value for c in AppConfig.query.all()}
        # Fill missing editable keys with canonical defaults from the config registry.
        for key in get_editable_setting_keys():
            if key not in settings:
                settings[key] = get_default_setting_value(key)
        for secret_key in ('critical_action_passphrase', 'security_2fa_secret', 'webhook_secret', 'api_access_token'):
            settings[secret_key + '_masked'] = '******' if (settings.get(secret_key) or '').strip() else ''
            settings[secret_key] = ''
        release = get_release_info(allow_network=False)
        snapshots = AppConfigSnapshot.query.order_by(AppConfigSnapshot.created_at.desc()).limit(10).all()
        admin_user = AdminUser.query.order_by(AdminUser.id.asc()).first()
        return settings, release, snapshots, admin_user

    @web_bp.route('/settings')
    def settings_page():
        settings, release, snapshots, admin_user = _settings_page_payload()
        return render_template('settings.html', settings=settings, release=release, snapshots=snapshots, admin_user=admin_user)

    @web_bp.route('/settings/devops')
    def settings_devops_page():
        settings, release, snapshots, admin_user = _settings_page_payload()
        return render_template('settings_devops.html', settings=settings, release=release, snapshots=snapshots, admin_user=admin_user)

    secret_keep_keys = {'critical_action_passphrase', 'security_2fa_secret', 'webhook_secret', 'api_access_token'}

    def _save_settings_from_form(form, allowed_keys=None, save_scope=''):
        changed = False
        changed_keys = []
        for key in SETTINGS_SAVE_KEYS:
            if allowed_keys is not None and key not in allowed_keys:
                continue
            if key in secret_keep_keys and (form.get(key + '_clear') or '').strip() == 'true':
                set_config(key, '', commit=False)
                changed = True
                changed_keys.append(key)
                continue
            val = form.get(key)
            if val is None:
                continue
            value = val.strip() if isinstance(val, str) else val

            if key in secret_keep_keys and value == '':
                continue

            ok, checked = validate_setting_value(key, value)
            if not ok:
                db.session.rollback()
                return False, f'{key} {checked}', changed_keys
            value = checked

            set_config(key, value, commit=False)
            changed = True
            changed_keys.append(key)
        if changed:
            db.session.commit()
            if save_scope == 'update':
                dispatch_webhook('settings_changed', {'scope': save_scope or 'all', 'changed_keys': changed_keys}, get_config, logger=current_app.logger)
        return True, '', changed_keys

    @web_bp.route('/settings/save', methods=['POST'])
    def settings_save():
        save_scope = (request.form.get('save_scope') or '').strip()
        allowed_keys = SETTINGS_SAVE_SCOPES.get(save_scope)
        ok, msg, changed_keys = _save_settings_from_form(request.form, allowed_keys=allowed_keys, save_scope=save_scope)
        redirect_to = '/settings/devops' if save_scope == 'update' else '/settings'
        if not ok:
            log_operation(
                'settings_save_failed',
                'AppConfig',
                None,
                save_scope or 'all',
                build_kv_message(scope=save_scope or 'all', error=msg),
                False,
            )
            return _json_or_redirect(False, f'设置保存失败: {msg}', redirect_to, status=400)
        log_operation(
            'settings_saved',
            'AppConfig',
            None,
            save_scope or 'all',
            build_kv_message(scope=save_scope or 'all', changed=summarize_changed_keys(changed_keys), changed_count=len(changed_keys)),
        )
        return _json_or_redirect(True, '设置已保存并生效', redirect_to)



    @web_bp.route('/settings/processes/<process>/<action>', methods=['POST'])
    def settings_process_control(process, action):
        process = (process or '').strip().lower()
        action = (action or '').strip().lower()
        if process not in {'worker', 'scheduler'}:
            return _json_or_redirect(False, '不支持的后台服务', '/settings', status=400)
        if action not in {'start', 'stop', 'restart'}:
            return _json_or_redirect(False, '不支持的操作', '/settings', status=400)
        if not embedded_supervisor_enabled():
            return _json_or_redirect(False, '当前为外部服务模式，请使用 Compose 管理 worker/scheduler', '/settings', status=400)
        desired = 'stopped' if action == 'stop' else 'running'
        set_config(f'{process}_desired_state', desired, commit=False)
        set_config(f'{process}_control_nonce', datetime.now(UTC).isoformat(), commit=False)
        db.session.commit()
        label = {'worker': 'Worker', 'scheduler': 'Scheduler'}[process]
        action_label = {'start': '启动', 'stop': '停止', 'restart': '重启'}[action]
        log_operation('process_control', 'Process', None, label, f'{action_label} {label}')
        return _json_or_redirect(True, f'已提交 {label} {action_label}请求，请稍后查看状态', '/settings')

    @web_bp.route('/settings/check-update', methods=['POST'])
    def settings_check_update():
        info = get_release_info(force_refresh=True)
        log_operation(
            'settings_check_update',
            'AppConfig',
            None,
            'update',
            build_kv_message(local=info.get('local_version', '-'), remote=info.get('remote_version', '-'), message=info.get('message', '-')),
        )
        return _json_or_redirect(True, f"版本检查完成：本地 {info.get('local_version','-')}，远端 {info.get('remote_version','-')}（{info.get('message','-')}）", '/settings/devops')


    @web_bp.route('/settings/export', methods=['GET'])
    def settings_export():
        settings_data = {c.key: c.value for c in AppConfig.query.all()}
        for k in ('critical_action_passphrase', 'security_2fa_secret', 'webhook_secret', 'api_access_token'):
            if settings_data.get(k):
                settings_data[k] = '***'
        for k, value in list(settings_data.items()):
            if isinstance(value, str):
                settings_data[k] = redact_url_credentials(value)
        data = {
            '__meta': {
                'format_version': 1,
                'exported_at': datetime.now(UTC).isoformat(),
                'app_version': (current_app.config.get('APP_VERSION') or 'dev'),
            },
            'settings': settings_data,
        }
        log_operation(
            'settings_exported',
            'AppConfig',
            None,
            'settings_export',
            build_kv_message(export_keys=len(settings_data)),
        )
        return Response(json.dumps(data, ensure_ascii=False, indent=2), mimetype='application/json', headers={'Content-Disposition': 'attachment; filename=hlm-settings.json'})

    @web_bp.route('/settings/import', methods=['POST'])
    def settings_import():
        f = request.files.get('config_file')
        if not f:
            log_operation('settings_import_failed', 'AppConfig', None, 'settings_import', 'missing_file', False)
            flash('请上传配置文件', 'danger')
            return redirect('/settings')
        try:
            raw = f.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError('config file too large')
            payload = json.loads(raw.decode('utf-8'))
        except Exception:
            log_operation('settings_import_failed', 'AppConfig', None, 'settings_import', 'invalid_json', False)
            flash('配置文件格式错误或超过 2MB', 'danger')
            return redirect('/settings')
        if isinstance(payload, dict) and isinstance(payload.get('settings'), dict):
            payload_settings = payload.get('settings') or {}
        elif isinstance(payload, dict):
            # Backward compatibility: old flat export payload.
            payload_settings = payload
        else:
            log_operation('settings_import_failed', 'AppConfig', None, 'settings_import', 'payload_not_object', False)
            return _json_or_redirect(False, '配置导入失败: 顶层必须是对象', '/settings', status=400)
        allowed = IMPORTABLE_SETTINGS_KEYS
        applied = 0
        changed = False
        for k, v in payload_settings.items():
            if k in allowed and v is not None and v != '***':
                value = str(v)
                ok, checked = validate_setting_value(k, value)
                if not ok:
                    db.session.rollback()
                    log_operation('settings_import_failed', 'AppConfig', None, 'settings_import', build_kv_message(key=k, error=checked), False)
                    return _json_or_redirect(False, f'配置导入失败: {k} {checked}', '/settings', status=400)
                set_config(k, checked, commit=False)
                changed = True
                applied += 1
        if changed:
            db.session.commit()
            log_operation(
                'settings_imported',
                'AppConfig',
                None,
                'settings_import',
                build_kv_message(applied=applied),
            )
        return _json_or_redirect(True, f'配置导入完成，已更新 {applied} 项', '/settings')

    @web_bp.route('/settings/snapshot/save', methods=['POST'])
    def settings_snapshot_save():
        label = (request.form.get('snapshot_label') or request.form.get('label') or 'snapshot').strip() or 'snapshot'
        note = (request.form.get('snapshot_note') or request.form.get('note') or '').strip()
        row = save_config_snapshot(label=label, note=note, created_by=session.get('login_user') or '')
        log_operation('settings_snapshot_saved', 'AppConfigSnapshot', row.id, row.label, build_kv_message(label=row.label, note=row.note or ''))
        return _json_or_redirect(True, f'配置快照已保存：{row.label}', '/settings')

    @web_bp.route('/settings/snapshot/rollback/<int:snapshot_id>', methods=['POST'])
    def settings_snapshot_rollback(snapshot_id):
        row = db.session.get(AppConfigSnapshot, snapshot_id)
        if not row:
            return _json_or_redirect(False, '快照不存在', '/settings', status=404)
        ok, msg = restore_config_snapshot(row)
        if ok:
            log_operation('settings_snapshot_rollback', 'AppConfigSnapshot', row.id, row.label, msg, ok)
        return _json_or_redirect(ok, msg, '/settings', status=200 if ok else 400)

    @web_bp.route('/settings/snapshot/delete/<int:snapshot_id>', methods=['POST'])
    def settings_snapshot_delete(snapshot_id):
        row = db.session.get(AppConfigSnapshot, snapshot_id)
        if not row:
            return _json_or_redirect(False, '快照不存在', '/settings', status=404)
        label = row.label
        db.session.delete(row)
        db.session.commit()
        log_operation('settings_snapshot_deleted', 'AppConfigSnapshot', snapshot_id, label, '已删除配置快照')
        return _json_or_redirect(True, f'已删除快照：{label}', '/settings')

    @web_bp.route('/diagnostics/backfill-metrics')
    def diagnostics_backfill_metrics():
        rows = OperationLog.query.filter_by(operation_type='backfill_metrics').order_by(OperationLog.created_at.desc()).limit(10).all()
        items = [{
            'created_at': row.created_at.isoformat() if row.created_at else None,
            'metrics': _parse_backfill_metrics_message(row.message),
            'message': row.message or '',
        } for row in rows]
        return jsonify({'ok': True, 'items': items})


    @web_bp.route('/diagnostics')
    def diagnostics_page():
        panel_view = (request.args.get('panel_view') or 'overview').strip().lower()
        if panel_view not in {'overview', 'backfill'}:
            panel_view = 'overview'
        def _diagnostics_release_info(*args, **kwargs):
            kwargs['allow_network'] = False
            return get_release_info(*args, **kwargs)

        payload = collect_diagnostics(
            db=db,
            current_app=current_app,
            get_config=get_config,
            get_release_info=_diagnostics_release_info,
            get_running_executions_snapshot=get_running_executions_snapshot,
            models={
                'OperationLog': OperationLog,
                'FileLinkMap': FileLinkMap,
                'AppConfig': AppConfig,
                'JobExecutionLog': JobExecutionLog,
                'AppConfigSnapshot': AppConfigSnapshot,
                'HardlinkTask': HardlinkTask,
                'DeleteMonitorTask': DeleteMonitorTask,
                'Downloader': Downloader,
                'Notifier': Notifier,
                'CronJob': CronJob,
            },
            panel_view=panel_view,
            probe_network=(request.args.get('probe') == '1'),
        )
        return render_template('diagnostics.html', **payload)

    @web_bp.route('/diagnostics/backup/restore/<path:backup_name>', methods=['POST'])
    def diagnostics_backup_restore(backup_name):
        if not _critical_guard():
            return _json_or_redirect(False, '关键操作口令错误', '/diagnostics', status=403)
        backup_dir = Path((get_config('backup_dir', '/app/data/backups') or '/app/data/backups').strip()).resolve()
        backup_path = (backup_dir / backup_name).resolve(strict=False)
        try:
            backup_path.relative_to(backup_dir)
        except Exception:
            log_operation('db_backup_restore', 'System', None, backup_name, '备份路径越界', False)
            return _json_or_redirect(False, '备份路径非法', '/diagnostics', status=400)
        if get_running_executions_snapshot():
            return _json_or_redirect(False, '当前仍有任务在运行，请等待任务结束后再恢复数据库', '/diagnostics', status=400)
        active_job = JobQueue.query.filter(JobQueue.status.in_(('queued', 'running'))).first()
        if active_job:
            return _json_or_redirect(False, '后台队列仍有排队/运行中任务，请等待清空后再恢复数据库', '/diagnostics', status=400)
        db_file = Path(current_app.instance_path) / 'hardlink_manager.db'
        ok_check, msg_check = verify_backup_integrity(backup_path)
        if not ok_check:
            log_operation('db_backup_restore', 'System', None, backup_name, msg_check, False)
            return _json_or_redirect(False, f'恢复前检查失败: {msg_check}', '/diagnostics', status=400)

        paused = False
        embedded_processes = bool(embedded_supervisor_enabled())
        previous_desired = {}
        if embedded_processes:
            for name in ('worker', 'scheduler'):
                previous_desired[name] = str(get_config(f'{name}_desired_state', 'running') or 'running')
                set_config(f'{name}_desired_state', 'stopped', commit=False)
                set_config(f'{name}_control_nonce', datetime.now(UTC).isoformat(), commit=False)
            db.session.commit()
            for _ in range(30):
                worker_pid = str(get_config('worker_pid', '') or '')
                scheduler_pid = str(get_config('scheduler_pid', '') or '')
                if not worker_pid and not scheduler_pid:
                    break
                time.sleep(0.5)
        else:
            try:
                if scheduler.running:
                    scheduler.pause()
                    paused = True
            except Exception:
                paused = False
        try:
            db.session.remove()
            try:
                db.engine.dispose()
            except Exception:
                pass
            try:
                keep_last = max(1, int(get_config('backup_keep_last', '7') or '7'))
            except Exception:
                keep_last = 7
            ok, msg = restore_sqlite_backup(
                str(db_file),
                str(backup_path),
                create_fallback_backup=True,
                fallback_backup_dir=str(backup_dir / 'restore-preflight'),
                keep_last=keep_last,
            )
        finally:
            try:
                db.session.remove()
                db.engine.dispose()
            except Exception:
                pass
            if paused:
                try:
                    scheduler.resume()
                except Exception:
                    pass
            if embedded_processes:
                for name, desired in previous_desired.items():
                    set_config(f'{name}_desired_state', desired or 'running', commit=False)
                    set_config(f'{name}_control_nonce', datetime.now(UTC).isoformat(), commit=False)
                db.session.commit()
        if ok:
            msg = f'{msg}；请重启容器以确保全部连接与状态使用恢复后的数据库'
        try:
            log_operation('db_backup_restore', 'System', None, backup_name, msg, ok)
        except Exception as exc:
            current_app.logger.warning('restore audit log failed: %s', exc)
        return _json_or_redirect(ok, msg, '/diagnostics', status=200 if ok else 400)

    @web_bp.route('/diagnostics/backup/restore-preview/<path:backup_name>', methods=['GET', 'POST'])
    def diagnostics_backup_restore_preview(backup_name):
        backup_dir = Path((get_config('backup_dir', '/app/data/backups') or '/app/data/backups').strip()).resolve()
        backup_path = (backup_dir / backup_name).resolve(strict=False)
        in_dir = True
        try:
            backup_path.relative_to(backup_dir)
        except Exception:
            in_dir = False
        ok, msg = verify_backup_integrity(backup_path) if in_dir else (False, '备份路径非法')
        payload = {
            'ok': ok,
            'message': msg,
            'backup_name': backup_name,
            'backup_path': str(backup_path),
            'backup_dir': str(backup_dir),
            'fallback_backup_dir': str(backup_dir / 'restore-preflight'),
        }
        log_operation('db_backup_restore_preview', 'System', None, backup_name, build_kv_message(ok=ok, message=msg), ok)
        return jsonify(payload), (200 if ok else 400)

    @web_bp.route('/diagnostics/support-bundle', methods=['GET'])
    def diagnostics_support_bundle():
        panel_view = (request.args.get('panel_view') or 'overview').strip().lower()
        if panel_view not in {'overview', 'backfill'}:
            panel_view = 'overview'
        bundle_format = (request.args.get('format') or 'zip').strip().lower()
        try:
            payload = collect_diagnostics(
                db=db,
                current_app=current_app,
                get_config=get_config,
                get_release_info=get_release_info,
                get_running_executions_snapshot=get_running_executions_snapshot,
                models={
                    'OperationLog': OperationLog,
                    'FileLinkMap': FileLinkMap,
                    'AppConfig': AppConfig,
                    'JobExecutionLog': JobExecutionLog,
                    'AppConfigSnapshot': AppConfigSnapshot,
                    'HardlinkTask': HardlinkTask,
                    'DeleteMonitorTask': DeleteMonitorTask,
                    'Downloader': Downloader,
                    'Notifier': Notifier,
                    'CronJob': CronJob,
                },
                panel_view=panel_view,
            )
            content, filename, mime_type, _ = build_support_bundle(payload, bundle_format=bundle_format)
            log_operation('diagnostics_support_bundle', 'System', None, filename, build_kv_message(format=bundle_format, size=len(content)), True)
            return Response(
                content,
                mimetype=mime_type,
                headers={
                    'Content-Disposition': f'attachment; filename={filename}',
                    'X-HLM-Support-Bundle-Status': 'ok',
                },
            )
        except Exception as exc:
            current_app.logger.exception('diagnostics_support_bundle_failed: %s', exc)
            fallback = {
                'generated_at': datetime.now(UTC).isoformat(),
                'panel_view': panel_view,
                'health_summary': {'status': 'degraded', 'label': '需要关注', 'detail': f'支持包生成失败: {exc}'},
                'counts': {},
                'storage': {},
                'schema': {},
                'release': {},
                'checks': [],
                'running_rows': [],
                'pending_events': [],
                'backfill_metrics_rows': [],
                'backup_files': [],
                'config_rows': [],
                'recent_operations': [],
                'recent_job_rows': [],
            }
            content, filename, mime_type, _ = build_support_bundle(fallback, bundle_format=bundle_format)
            log_operation('diagnostics_support_bundle_failed', 'System', None, filename, build_kv_message(error=str(exc), format=bundle_format, size=len(content)), False)
            return Response(
                content,
                mimetype=mime_type,
                headers={
                    'Content-Disposition': f'attachment; filename={filename}',
                    'X-HLM-Support-Bundle-Status': 'degraded',
                    'X-HLM-Support-Bundle-Error': 'generation_failed',
                },
            )

    @web_bp.route('/delete-monitor/test/<int:task_id>', methods=['POST'])
    def delete_monitor_test(task_id):
        task = db.session.get(DeleteMonitorTask, task_id)
        if not task:
            return _json_or_redirect(False, '任务不存在', '/delete-monitor', status=404)
        monitor_root = str(Path(task.directory).resolve(strict=False))
        rows = FileLinkMap.query.filter(FileLinkMap.deleted_at.is_(None)).all()
        hits = 0
        for row in rows:
            sp = str(Path(row.source_path or '').resolve(strict=False))
            dp = str(Path(row.dest_path or '').resolve(strict=False))
            if sp.startswith(monitor_root + '/') or sp == monitor_root or dp.startswith(monitor_root + '/') or dp == monitor_root:
                s_exists = Path(row.source_path or '').exists()
                d_exists = Path(row.dest_path or '').exists()
                if (not s_exists) or (not d_exists):
                    hits += 1
        return _json_or_redirect(True, f'测试完成：当前可能触发联动 {hits} 条（仅估算，不执行删除）', '/delete-monitor')

    @web_bp.route('/cron')
    def cron_list():
        return render_template('cron.html', **_cron_payload())

    @web_bp.route('/cron/add', methods=['POST'])
    def cron_add():
        name = (request.form.get('name') or '').strip()
        task_type = (request.form.get('task_type') or '').strip()
        target_id = request.form.get('target_id', type=int)
        cron_expression = (request.form.get('custom_cron') or request.form.get('cron_expression') or '').strip()
        if not name:
            return _json_or_redirect(False, '任务名称不能为空', '/cron', status=400)
        if not validate_cron_expression(cron_expression):
            return _json_or_redirect(False, 'Cron 表达式格式错误（应为 5 段，例如 0 3 * * *）', '/cron', status=400)

        allowed_types = {'batch_hardlink', 'backfill_mapping', 'clean_logs', 'clean_cache', 'clean_backfill_failures', 'db_backup'}
        if task_type not in allowed_types:
            return _json_or_redirect(False, '不支持的任务类型', '/cron', status=400)
        if task_type == 'batch_hardlink' and (not target_id or not db.session.get(HardlinkTask, target_id)):
            return _json_or_redirect(False, '请选择有效的硬链接任务', '/cron', status=400)
        if task_type in {'clean_logs', 'clean_cache', 'clean_backfill_failures', 'backfill_mapping', 'db_backup'}:
            target_id = None

        c = CronJob(name=name, task_type=task_type, target_id=target_id, cron_expression=cron_expression, description=request.form.get('description'))
        db.session.add(c)
        db.session.commit()
        update_cron_job(c.id)

        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(True, '定时任务已添加', '/cron', html=html, target='cronJobsPanel')
        return _json_or_redirect(True, '定时任务已添加', '/cron')

    @web_bp.route('/cron/update/<int:job_id>', methods=['POST'])
    def cron_update(job_id):
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)

        name = (request.form.get('name') or '').strip()
        task_type = (request.form.get('task_type') or c.task_type or '').strip()
        target_id = request.form.get('target_id', type=int)
        cron_expression = (request.form.get('custom_cron') or request.form.get('cron_expression') or '').strip()
        if not name:
            return _json_or_redirect(False, '任务名称不能为空', '/cron', status=400)
        if not validate_cron_expression(cron_expression):
            return _json_or_redirect(False, 'Cron 表达式格式错误（应为 5 段，例如 0 3 * * *）', '/cron', status=400)

        allowed_types = {'batch_hardlink', 'backfill_mapping', 'clean_logs', 'clean_cache', 'clean_backfill_failures', 'db_backup'}
        if task_type not in allowed_types:
            return _json_or_redirect(False, '不支持的任务类型', '/cron', status=400)
        if task_type == 'batch_hardlink' and (not target_id or not db.session.get(HardlinkTask, target_id)):
            return _json_or_redirect(False, '请选择有效的硬链接任务', '/cron', status=400)
        if task_type in {'clean_logs', 'clean_cache', 'clean_backfill_failures', 'backfill_mapping', 'db_backup'}:
            target_id = None

        c.name = name
        c.task_type = task_type
        c.target_id = target_id
        c.cron_expression = cron_expression
        c.description = request.form.get('description')
        db.session.commit()
        update_cron_job(c.id)

        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(True, '定时计划已更新', '/cron', html=html, target='cronJobsPanel')
        return _json_or_redirect(True, '定时计划已更新', '/cron')

    @web_bp.route('/cron/run/<int:job_id>', methods=['POST'])
    def cron_run_once(job_id):
        db_file = Path(current_app.instance_path) / 'hardlink_manager.db'
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)

        if c.task_type == 'batch_hardlink':
            task = db.session.get(HardlinkTask, c.target_id) if c.target_id else None
            if not task:
                return _json_or_redirect(False, '关联硬链接任务不存在', '/cron', status=404)
            report = run_preflight_checks('hardlink', task=task, get_config=get_config)
            if not report['ok']:
                return _json_or_redirect(False, f'执行前检查失败: {_guard_message(report)}', '/cron', status=400)
            row, queue_msg = _enqueue_if_worker('hardlink', target_id=c.target_id, job_name=c.name)
            if row:
                ok, msg = True, f'{queue_msg}，已提交后台执行（任务 #{row.id}）'
            else:
                ok, msg = run_hardlink_once(c.target_id)
        elif c.task_type == 'backfill_mapping':
            row, queue_msg = _enqueue_if_worker('backfill', target_id=c.target_id, job_name=c.name)
            if row:
                ok, msg = True, f'{queue_msg}，已提交后台执行（任务 #{row.id}）'
            else:
                ok, msg = run_backfill_once(c.target_id)
        elif c.task_type == 'db_backup':
            report = run_preflight_checks('backup', db_path=str(db_file))
            if not report['ok']:
                return _json_or_redirect(False, f'备份前检查失败: {_guard_message(report)}', '/cron', status=400)
            row, queue_msg = _enqueue_if_worker('backup', job_name=c.name)
            if row:
                ok, msg = True, f'{queue_msg}，已提交后台执行（任务 #{row.id}）'
            else:
                ok, msg = run_backup_once()
        else:
            run_cron_job(c.id)
            ok, msg = True, f'已触发任务: {c.name}'

        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(ok, msg, '/cron', html=html if ok else None, target='cronJobsPanel', status=200 if ok else 400)
        return _json_or_redirect(ok, msg, '/cron')

    @web_bp.route('/cron/test/<int:job_id>', methods=['POST'])
    def cron_test(job_id):
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)
        if c.task_type != 'clean_backfill_failures':
            return _json_or_redirect(False, '该任务类型暂不支持测试', '/cron', status=400)

        from datetime import UTC, datetime, timedelta

        days = int(get_config('backfill_failure_retention_days', '7') or '7')
        days = max(1, min(90, days))
        cutoff = datetime.now(UTC) - timedelta(days=days)
        count = FileLinkMap.query.filter(
            FileLinkMap.torrent_hash.is_(None),
            FileLinkMap.deleted_at.is_(None),
            db.func.coalesce(FileLinkMap.backfill_fail_count, 0) > 2,
            FileLinkMap.backfill_last_attempt_at.is_not(None),
            FileLinkMap.backfill_last_attempt_at < cutoff,
        ).count()
        return _json_or_redirect(True, f'测试完成：将重置 {count} 条（>{days}天，仅测试不写入）', '/cron')

    @web_bp.route('/cron/backup-now', methods=['POST'])
    def backup_now():
        db_file = Path(current_app.instance_path) / 'hardlink_manager.db'
        report = run_preflight_checks('backup', db_path=str(db_file))
        if not report['ok']:
            return _json_or_redirect(False, f'备份前检查失败: {_guard_message(report)}', '/cron', status=400)
        row, queue_msg = _enqueue_if_worker('backup', job_name='手动数据库备份')
        if row:
            ok, msg = True, f'{queue_msg}，已提交后台执行（任务 #{row.id}）'
        else:
            ok, msg = run_backup_once()
        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(ok, msg, '/cron', html=html if ok else None, target='cronJobsPanel', status=200 if ok else 400)
        return _json_or_redirect(ok, msg, '/cron')

    @web_bp.route('/cron/backup-preview', methods=['POST'])
    def backup_preview():
        db_file = Path(current_app.instance_path) / 'hardlink_manager.db'
        report = build_operation_preview('backup', db_path=str(db_file))
        return _json_or_redirect(True, _guard_message(report), '/cron')

    @web_bp.route('/cron/preview/<int:job_id>', methods=['POST'])
    def cron_preview(job_id):
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)
        if c.task_type == 'batch_hardlink':
            task = db.session.get(HardlinkTask, c.target_id) if c.target_id else None
            if not task:
                return _json_or_redirect(False, '关联硬链接任务不存在', '/cron', status=404)
            report = build_operation_preview('hardlink', task=task, get_config=get_config)
            return _json_or_redirect(True, _guard_message(report), '/cron')
        if c.task_type == 'db_backup':
            db_file = Path(current_app.instance_path) / 'hardlink_manager.db'
            report = build_operation_preview('backup', db_path=str(db_file))
            return _json_or_redirect(True, _guard_message(report), '/cron')
        if c.task_type == 'clean_backfill_failures':
            from datetime import UTC, datetime, timedelta

            days = int(get_config('backfill_failure_retention_days', '7') or '7')
            days = max(1, min(90, days))
            cutoff = datetime.now(UTC) - timedelta(days=days)
            count = FileLinkMap.query.filter(
                FileLinkMap.torrent_hash.is_(None),
                FileLinkMap.deleted_at.is_(None),
                db.func.coalesce(FileLinkMap.backfill_fail_count, 0) > 2,
                FileLinkMap.backfill_last_attempt_at.is_not(None),
                FileLinkMap.backfill_last_attempt_at < cutoff,
            ).count()
            return _json_or_redirect(True, f'预览完成：将重置 {count} 条（>{days}天）', '/cron')
        return _json_or_redirect(False, '该任务类型暂不支持预览', '/cron', status=400)

    @web_bp.route('/cron/toggle/<int:job_id>', methods=['POST'])
    def cron_toggle(job_id):
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)
        c.enabled = not c.enabled
        db.session.commit()
        update_cron_job(c.id)
        state = '启用' if c.enabled else '禁用'
        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(True, f'任务 {c.name} 已{state}', '/cron', html=html, target='cronJobsPanel')
        return _json_or_redirect(True, f'任务 {c.name} 已{state}', '/cron')

    @web_bp.route('/cron/delete/<int:job_id>', methods=['POST'])
    def cron_delete(job_id):
        c = db.session.get(CronJob, job_id)
        if not c:
            return _json_or_redirect(False, '定时任务不存在', '/cron', status=404)
        db.session.delete(c)
        db.session.commit()
        if _wants_json():
            payload = _cron_payload()
            html = render_template('_cron_jobs_panel.html', **payload)
            return _json_or_redirect(True, '定时任务已删除', '/cron', html=html, target='cronJobsPanel')
        return _json_or_redirect(True, '定时任务已删除', '/cron')

    return web_bp
