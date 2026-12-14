import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip('playwright.sync_api')
from playwright.sync_api import expect, sync_playwright  # noqa: E402

REPO = Path(__file__).resolve().parents[1]

SEED_CODE = r'''
from datetime import UTC, datetime, timedelta
from app import app, db, init_app
from core.models import CronJob, FileLinkMap, HardlinkTask, JobExecutionLog, JobQueue, OperationLog

init_app()
with app.app_context():
    task = HardlinkTask(name='E2E Cos', source_dir='/media/CosE2E', dest_dir='/media/CosE2E-l', extensions='.mkv', exclude_dirs='sample')
    db.session.add(task)
    db.session.commit()
    now = datetime.now(UTC)
    for i in range(3):
        db.session.add(JobQueue(run_key=f'hardlink:{task.id}:{i}', job_name='硬链接任务', job_type='hardlink', target_id=task.id, source='web', status='success', message='完成', finished_at=now - timedelta(minutes=i * 5)))
        db.session.add(CronJob(name=f'E2E计划{i}', task_type='clean_logs', cron_expression='0 3 * * *', description='e2e', enabled=True))
        db.session.add(FileLinkMap(task_id=task.id, source_path=f'/media/CosE2E/{i}.mp4', dest_path=f'/media/CosE2E-l/{i}.mp4', source_type='pending', file_size=100 + i))
        db.session.add(JobExecutionLog(job_name='E2E执行', job_type='batch_hardlink', source='manual', status='success', message='ok', started_at=now - timedelta(minutes=i * 7), finished_at=now - timedelta(minutes=i * 7) + timedelta(milliseconds=300), duration_ms=300))
        db.session.add(OperationLog(operation_type='hardlink_scan', target_type='System', target_name='E2E Cos', message='完成', success=True, created_at=now - timedelta(minutes=i * 6)))
    db.session.commit()
'''


def _free_port():
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture(scope='module')
def live_server():
    tmp = tempfile.mkdtemp(prefix='hlm-e2e-')
    env = os.environ.copy()
    env.update({
        'HLM_INSTANCE_PATH': tmp,
        'SECRET_KEY': 'e2e-only-secret',
        'HLM_ALLOW_NO_AUTH': 'true',
        'HLM_EMBEDDED_SUPERVISOR': 'false',
        'APP_LOG_DIR': str(Path(tmp) / 'logs'),
        'ACCESS_LOG_ENABLED': 'false',
        'NO_PROXY': '127.0.0.1,localhost',
        'no_proxy': '127.0.0.1,localhost',
    })
    subprocess.run([sys.executable, '-c', SEED_CODE], cwd=REPO, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, '-m', 'gunicorn', '--workers', '1', '--threads', '2', '--bind', f'127.0.0.1:{port}', 'wsgi:application'],
        cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f'http://127.0.0.1:{port}'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        for _ in range(80):
            try:
                with opener.open(base + '/api/health', timeout=1) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError('E2E server failed to start')
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope='module')
def browser():
    pw = sync_playwright().start()
    try:
        try:
            browser = pw.chromium.launch(headless=True, args=['--no-sandbox'])
        except Exception:
            executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or '/usr/bin/chromium'
            browser = pw.chromium.launch(headless=True, executable_path=executable, args=['--no-sandbox'])
    except Exception as exc:  # pragma: no cover - environment dependent
        pw.stop()
        pytest.skip(f'chromium unavailable for Playwright: {exc}')
    yield browser
    browser.close()
    pw.stop()


@pytest.fixture()
def page(browser):
    context = browser.new_context(viewport={'width': 1440, 'height': 1000})
    page = context.new_page()
    yield page
    context.close()


def test_dashboard_job_history_stays_open(live_server, page):
    page.goto(live_server + '/')
    page.wait_for_selector('.job-history')
    page.locator('.job-history > summary').click()
    assert page.locator('.job-history').evaluate('el => el.open') is True
    with page.expect_response(lambda r: 'job_status=success' in r.url):
        page.locator('#jobsPanel button[hx-get*="job_status=success"]').click()
    page.wait_for_timeout(200)
    assert page.locator('.job-history').evaluate('el => el.open') is True


def test_settings_tabs_switch(live_server, page):
    page.goto(live_server + '/settings')
    page.locator('[data-settings-tab="linkage"]').click()
    expect(page.locator('#settings-pane-linkage')).to_be_visible()
    expect(page.locator('#settings-pane-basic')).to_be_hidden()
    page.locator('[data-settings-tab="basic"]').click()
    expect(page.locator('#settings-pane-basic')).to_be_visible()


def test_cron_visual_builder_and_selection_no_shift(live_server, page):
    page.goto(live_server + '/cron')
    page.locator('[data-bs-target="#addCronModal"]').click()
    expect(page.locator('#addCronModal')).to_be_visible()
    page.locator('#addCronModal [data-role="preset"]').select_option('every_hours')
    page.locator('#addCronModal [data-role="hours"]').fill('6')
    page.locator('#addCronModal [data-role="minute"]').fill('0')
    expect(page.locator('#addCronModal [data-role="preview"]')).to_contain_text('每 6 小时')
    page.locator('#addCronModal .btn-close').click()
    expect(page.locator('#addCronModal')).to_be_hidden()

    first = page.locator('.cron-item').first
    before = first.evaluate('el => el.getBoundingClientRect().top + window.scrollY')
    page.locator('.cron-check').first.check()
    expect(page.locator('#cronBatchBar')).to_be_visible()
    after = first.evaluate('el => el.getBoundingClientRect().top + window.scrollY')
    assert abs(before - after) < 1


def test_cron_edit_uses_single_modal(live_server, page):
    page.goto(live_server + '/cron')
    assert page.locator('#editCronModal').count() == 1
    first = page.locator('.cron-item').first
    expected_name = first.locator('.cron-item-title span').first.inner_text()
    first.locator('button[aria-label="更多操作"]').click()
    first.locator('[data-cron-edit]').click()
    expect(page.locator('#editCronModal')).to_be_visible()
    expect(page.locator('#editCronName')).to_have_value(expected_name)
    page.locator('#editCronType').select_option('batch_hardlink')
    expect(page.locator('#editCronTargetWrap')).to_be_visible()
    page.locator('#editCronType').select_option('clean_logs')
    expect(page.locator('#editCronTargetWrap')).to_be_hidden()
    page.locator('#editCronModal .btn-close').click()
    expect(page.locator('#editCronModal')).to_be_hidden()


def test_mapping_selection_bar(live_server, page):
    page.goto(live_server + '/mapping')
    page.locator('.map-check').first.check()
    expect(page.locator('#mapBulkActions')).to_be_visible()


def test_hardlink_wizard_autofill(live_server, page):
    page.goto(live_server + '/hardlink/new')
    page.locator('#hlSource').fill('/media/CosE2E')
    page.locator('#hlSource').blur()
    expect(page.locator('#hlDest')).to_have_value('/media/CosE2E-l')
    expect(page.locator('#hlName')).to_have_value('CosE2E')
    page.get_by_role('button', name='下一步').click()
    expect(page.locator('[data-wizard-step]').nth(1)).to_be_visible()


def test_theme_toggle(live_server, page):
    page.goto(live_server + '/')
    page.locator('#themeToggle').click()
    expect(page.locator('html')).to_have_attribute('data-theme', 'dark')

def test_settings_switch_syncs_hidden_select(live_server, page):
    page.goto(live_server + '/settings')
    row = page.locator('.setting-row').first
    switch = row.locator('.switch-input')
    select = row.locator('select')
    before = select.evaluate('el => el.value')
    row.locator('.switch-track').click()
    after = select.evaluate('el => el.value')
    assert after != before
    assert after == ('true' if switch.is_checked() else 'false')


def test_mobile_logs_use_card_rows(live_server, browser):
    context = browser.new_context(viewport={'width': 390, 'height': 800})
    page = context.new_page()
    try:
        page.goto(live_server + '/logs?panel_view=executions')
        assert page.locator('.list-card-table thead').first.is_hidden()
        assert page.locator('.list-card-table tbody tr').first.is_visible()
    finally:
        context.close()
