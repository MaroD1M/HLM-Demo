import uuid
from pathlib import Path

import app as app_module
from core.models import HardlinkTask, normalize_extension_token
from core.services.hardlink_service import file_extension_allowed, is_excluded_directory
from core.services.pagination import parse_page_params
from core.constants import DEFAULT_EXTENSIONS


def test_extension_token_normalization():
    assert normalize_extension_token('MP4') == '.mp4'
    assert normalize_extension_token('*.MKV') == '.mkv'
    assert normalize_extension_token('.avi') == '.avi'
    assert normalize_extension_token('   ') == ''
    task = HardlinkTask(
        name='ext', source_dir='/s', dest_dir='/d',
        extensions='mp4, .MKV;*.avi mov', exclude_extensions='JPG',
    )
    assert task.get_extensions_list() == ['.mp4', '.mkv', '.avi', '.mov']
    assert task.get_exclude_extensions_list() == ['.jpg']


def test_file_extension_matches_last_suffix_case_insensitive():
    ok, _ = file_extension_allowed(Path('1.MP42.MP4'), ['.mp4'], [])
    assert ok is True
    ok, _ = file_extension_allowed(Path('1.mp4.part'), ['.mp4'], [])
    assert ok is False
    ok, message = file_extension_allowed(Path('1.MP4'), ['.mp4'], ['.mp4'])
    assert ok is False and '黑名单' in message
    ok, _ = file_extension_allowed(Path('backup.tar.gz'), ['.tar.gz'], [])
    assert ok is True
    ok, _ = file_extension_allowed(Path('movie.gz'), ['.tar.gz'], [])
    assert ok is False
    for ext in (
        '.mkv', '.mp4', '.webm', '.m4v', '.rmvb', '.ts', '.m2ts', '.tp', '.trp',
        '.m2t', '.ogm', '.wtv', '.dv', '.divx', '.f4v', '.vob', '.3gp', '.mxf',
    ):
        assert ext in DEFAULT_EXTENSIONS
    # Arbitrary/irregular file names only need a recognised extension.
    ok, _ = file_extension_allowed(Path('a b #1 % weird~.MKV'), ['.mkv'], [])
    assert ok is True
    ok, _ = file_extension_allowed(Path('第01集 乱七八糟.Mp4'), ['.mp4'], [])
    assert ok is True


def test_excluded_directory_matches_path_components():
    assert is_excluded_directory(Path('/media/show/sample'), ['sample']) is True
    assert is_excluded_directory(Path('/media/my.sample.2024'), ['sample']) is False
    assert is_excluded_directory(Path('/media/extras/sample'), ['extras/sample']) is True


def test_parse_page_params_clamps_values():
    params = parse_page_params({'page': '0', 'per_page': '999'})
    assert params['page'] == 1
    assert params['per_page'] == 20
    params = parse_page_params({'page': 'x', 'per_page': '50'})
    assert params['page'] == 1
    assert params['per_page'] == 50


def test_hardlink_search_escapes_like_wildcards():
    token = uuid.uuid4().hex[:6]
    names = {
        'underscore': f'a_b-{token}',
        'shell': f'axb-{token}',
        'percent': f'a%b-{token}',
        'percent_decoy': f'aXb-{token}',
    }
    with app_module.app.app_context():
        rows = [
            HardlinkTask(name=value, source_dir='/tmp/s', dest_dir='/tmp/d', extensions='.mkv', exclude_dirs='sample')
            for value in names.values()
        ]
        app_module.db.session.add_all(rows)
        app_module.db.session.commit()
        ids = [row.id for row in rows]
    try:
        client = app_module.app.test_client()
        response = client.get('/hardlink', query_string={'q': f'a_b-{token}'})
        body = response.get_data(as_text=True)
        assert response.status_code == 200
        assert names['underscore'] in body
        assert names['shell'] not in body

        response = client.get('/hardlink', query_string={'q': f'a%b-{token}'})
        body = response.get_data(as_text=True)
        assert response.status_code == 200
        assert names['percent'] in body
        assert names['percent_decoy'] not in body
    finally:
        with app_module.app.app_context():
            HardlinkTask.query.filter(HardlinkTask.id.in_(ids)).delete(synchronize_session=False)
            app_module.db.session.commit()


def _make_mapping(source_path, dest_path):
    with app_module.app.app_context():
        task = HardlinkTask(
            name='match', source_dir='/downloads', dest_dir='/library',
            extensions='.mp4', exclude_dirs='sample',
        )
        app_module.db.session.add(task)
        app_module.db.session.flush()
        mapping = app_module.FileLinkMap(task_id=task.id, source_path=source_path, dest_path=dest_path)
        app_module.db.session.add(mapping)
        app_module.db.session.commit()
        return task.id, mapping.id


def _drop_mapping(task_id):
    with app_module.app.app_context():
        app_module.FileLinkMap.query.filter_by(task_id=task_id).delete(synchronize_session=False)
        app_module.HardlinkTask.query.filter_by(id=task_id).delete(synchronize_session=False)
        app_module.db.session.commit()


def test_try_match_uses_source_name_and_normalizes_unicode(monkeypatch):
    token = uuid.uuid4().hex[:6]
    source = f'/downloads/caf\u00e9.{token}.MP4'
    task_id, _ = _make_mapping(source, f'/library/{token}.mkv')
    try:
        torrents = [
            {'hash': 'AAA', 'name': f'cafe\u0301.{token}.mp4', 'save_path': '/downloads', 'content_path': f'/downloads/cafe\u0301.{token}.mp4'},
            {'hash': 'BBB', 'name': 'unrelated.release', 'save_path': '/other', 'content_path': '/other/unrelated.release'},
        ]
        monkeypatch.setattr(app_module, 'list_torrents', lambda downloader, use_category=True: torrents)
        with app_module.app.app_context():
            matched_hash, kind = app_module.try_match_torrent_by_mapping_or_name(Path(source), object())
        assert matched_hash == 'AAA'
        assert kind in {'name_exact', 'content_name_exact'}
    finally:
        _drop_mapping(task_id)


def test_try_match_reports_ambiguous_candidates(monkeypatch):
    token = uuid.uuid4().hex[:6]
    source = f'/downloads/1.MP42.{token}.MP4'
    task_id, _ = _make_mapping(source, f'/library/{token}.mkv')
    try:
        torrents = [
            {'hash': 'AAA', 'name': f'1.MP42.{token}.MP4', 'save_path': '/downloads', 'content_path': ''},
            {'hash': 'BBB', 'name': f'1.MP42.{token}.MP4', 'save_path': '/downloads', 'content_path': ''},
        ]
        monkeypatch.setattr(app_module, 'list_torrents', lambda downloader, use_category=True: torrents)
        with app_module.app.app_context():
            matched_hash, kind = app_module.try_match_torrent_by_mapping_or_name(Path(source), object())
        assert matched_hash is None
        assert kind == 'ambiguous_match'
    finally:
        _drop_mapping(task_id)


def _filelist_matcher(files_by_hash):
    def _list(downloader, torrent_hash):
        return files_by_hash.get(torrent_hash)
    return _list


def test_filelist_matching_handles_multi_dot_names_and_size():
    from core.services.backfill_service import _match_by_filelist

    class Row:
        source_path = '/downloads/1.MP42.MP4'
        dest_path = '/library/1.MP42.mkv'
        file_size = 123456

    torrents = [{'hash': 'AAA'}, {'hash': 'BBB'}]
    files = {
        'AAA': [{'name': '1.MP42.MP4', 'size': 123456}],
        'BBB': [{'name': 'something.else.mkv', 'size': 999}],
    }
    matched, reason = _match_by_filelist(Row(), object(), torrents, _filelist_matcher(files))
    assert matched == 'AAA'
    assert reason == 'filelist_exact'


def test_filelist_matching_rejects_size_mismatch_and_conflicts():
    from core.services.backfill_service import _match_by_filelist

    class Row:
        source_path = '/downloads/1.MP42.MP4'
        dest_path = ''
        file_size = 123456

    torrents = [{'hash': 'AAA'}, {'hash': 'BBB'}]
    size_mismatch = {
        'AAA': [{'name': '1.MP42.MP4', 'size': 1}],
        'BBB': [{'name': '1.MP42.MP4', 'size': 2}],
    }
    matched, reason = _match_by_filelist(Row(), object(), torrents, _filelist_matcher(size_mismatch))
    assert matched is None
    assert reason == 'filelist_no_match'

    duplicate = {
        'AAA': [{'name': '1.MP42.MP4', 'size': 123456}],
        'BBB': [{'name': '1.MP42.MP4', 'size': 123456}],
    }
    matched, reason = _match_by_filelist(Row(), object(), torrents, _filelist_matcher(duplicate))
    assert matched is None
    assert reason.startswith('filelist_conflict')


def test_filelist_matching_normalizes_unicode():
    from core.services.backfill_service import _match_by_filelist

    class Row:
        source_path = '/downloads/caf\u00e9.MP4'
        dest_path = ''
        file_size = 55

    torrents = [{'hash': 'AAA'}]
    files = {'AAA': [{'name': 'cafe\u0301.mp4', 'size': 55}]}
    matched, reason = _match_by_filelist(Row(), object(), torrents, _filelist_matcher(files))
    assert matched == 'AAA'
    assert reason == 'filelist_exact'


def test_video_magic_detection(tmp_path):
    from core.services.hardlink_service import looks_like_video

    mkv = tmp_path / 'a.bin'
    mkv.write_bytes(b'\x1a\x45\xdf\xa3' + b'0' * 100)
    assert looks_like_video(mkv) is True

    mp4 = tmp_path / 'b.dat'
    mp4.write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'0' * 100)
    assert looks_like_video(mp4) is True

    avi = tmp_path / 'noext'
    avi.write_bytes(b'RIFF' + b'\x00' * 4 + b'AVI ' + b'0' * 100)
    assert looks_like_video(avi) is True

    ts = tmp_path / 'stream'
    data = bytearray(600)
    data[0] = 0x47
    data[188] = 0x47
    data[376] = 0x47
    ts.write_bytes(bytes(data))
    assert looks_like_video(ts) is True

    text = tmp_path / 'd.txt'
    text.write_bytes(b'hello world' * 50)
    assert looks_like_video(text) is False


def test_create_hardlink_accepts_extensionless_video_by_magic(tmp_path):
    src_dir = tmp_path / 'src'
    dst_dir = tmp_path / 'dst'
    src_dir.mkdir()
    dst_dir.mkdir()
    video = src_dir / 'weirdname'
    video.write_bytes(b'\x1a\x45\xdf\xa3' + b'0' * 200)

    with app_module.app.app_context():
        task = HardlinkTask(
            name='sniff', source_dir=str(src_dir), dest_dir=str(dst_dir),
            extensions='.mkv', exclude_dirs='sample',
            create_folder=False, use_cache=False, min_file_age_seconds=0,
        )
        app_module.db.session.add(task)
        app_module.db.session.commit()
        task_id = task.id
        stored = app_module.db.session.get(HardlinkTask, task_id)
        ok, message = app_module.svc_create_hardlink_for_file(
            stored, video, app_module.HardlinkCache, app_module.FileLinkMap,
            app_module.db, app_module.safe_unlink, allow_content_sniff=True,
        )
        assert ok is True, message
        assert (dst_dir / 'weirdname').exists()
        app_module.FileLinkMap.query.filter_by(task_id=task_id).delete(synchronize_session=False)
        app_module.HardlinkCache.query.filter_by(source_path=str(video)).delete(synchronize_session=False)
        app_module.HardlinkTask.query.filter_by(id=task_id).delete(synchronize_session=False)
        app_module.db.session.commit()


def test_folder_size_fallback_matches_renamed_files():
    from core.services.backfill_service import _match_by_folder_size

    class Row:
        source_path = '/downloads/Show A/1.mp4'
        file_size = 100

    candidates = [{'hash': 'AAA', 'name': 'Show A', 'save_path': '/downloads', 'content_path': '/downloads/Show A'}]
    files_cache = {'AAA': [{'name': 'renamed-a.mp4', 'size': 100}, {'name': 'renamed-b.mp4', 'size': 200}]}
    matched, reason = _match_by_folder_size(Row(), '/downloads/Show A', candidates, lambda d, h: None, files_cache)
    assert matched == 'AAA'
    assert reason == 'folder_size_match'


def test_folder_size_fallback_skips_conflicts_and_unrelated():
    from core.services.backfill_service import _match_by_folder_size

    class Row:
        source_path = '/downloads/Show A/1.mp4'
        file_size = 100

    conflict_candidates = [
        {'hash': 'AAA', 'name': 'Show A', 'save_path': '/downloads', 'content_path': '/downloads/Show A'},
        {'hash': 'BBB', 'name': 'Show A', 'save_path': '/downloads', 'content_path': '/downloads/Show A'},
    ]
    files_cache = {
        'AAA': [{'name': 'a.mp4', 'size': 100}],
        'BBB': [{'name': 'b.mp4', 'size': 100}],
    }
    matched, reason = _match_by_folder_size(Row(), '/downloads/Show A', conflict_candidates, lambda d, h: None, files_cache)
    assert matched is None
    assert reason.startswith('folder_size_conflict')

    unrelated = [{'hash': 'CCC', 'name': 'Other Show', 'save_path': '/downloads', 'content_path': '/downloads/Other Show'}]
    matched, reason = _match_by_folder_size(Row(), '/downloads/Show A', unrelated, lambda d, h: None, {'CCC': [{'name': 'x.mp4', 'size': 100}]})
    assert matched is None
    assert reason == 'folder_size_no_match'
