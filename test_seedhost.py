"""Seedhost.eu HTTPS /downloads/ resolution and transfer tests without live credentials."""
import ast
import html
import json
import os
import posixpath
import queue
import re
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field, fields
from html.parser import HTMLParser
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import Mock
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse
from uuid import uuid4

import requests


def load_subject(tmp_path):
    source = Path(__file__).with_name('ultimate_downloader.py')
    tree = ast.parse(source.read_text(encoding='utf-8'))
    names = {
        'DownloadTask', '_SeedhostError', '_SeedhostIndexParser',
        '_queue_task_key', '_classify_url', '_url_host', 'url_matches_host',
        'resolve_seedhost', 'resolve_all_links', 'download_worker',
        'download_with_aria2', 'task_from_dict', '_strip_size_suffix',
        '_redact_transfer_error',
    }
    constants = {'_TASK_FIELDS', 'DEBRID_SUPPORTED_HOSTS', 'STREAMING_HOSTS', 'RATE_LIMITED_HOSTS'}
    nodes = [
        node for node in tree.body
        if (isinstance(node, (ast.ClassDef, ast.FunctionDef))
            and (node.name in names or node.name.startswith('_seedhost')))
        or (isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name)
                    and (target.id in constants or target.id.startswith('_SEEDHOST_'))
                    for target in node.targets))
    ]
    namespace = dict(
        globals(),
        COLAB_ROOT=str(tmp_path),
        _seedhost_secrets={},
        seedhost_fields={
            key: SimpleNamespace(value=value)
            for key, value in {
                'USERNAME': 'myuser',
                'PASSWORD': 'private-seedhost-password',
                'URL': 'https://ds12345.seedhost.eu/myuser/downloads/',
            }.items()
        },
        btn_seedhost_test=SimpleNamespace(disabled=False),
        seedhost_status=SimpleNamespace(value=''),
        get_colab_secret=lambda key: '',
        _tb_contextual_filename=lambda path: posixpath.basename(path),
        _tb_file_in_extras_folder=lambda path: '/Extras/' in '/' + path,
        sanitize_filename=lambda name: name.strip(),
        cancel_requested=Mock(return_value=False),
        _cancel_requested=False,
        _disk_free_gb=Mock(return_value=100),
        _wait_for_disk_space=Mock(return_value=True),
        _mark_disk_gave_up=Mock(),
        _register_proc=Mock(),
        _unregister_proc=Mock(),
        _speed_to_mbs=lambda val, unit: float(val),
        DISK_START_GB=5,
        DISK_FLOOR_GB=2,
        DISK_CHECK_SECS=5,
        MAX_THROTTLE_WAITS=2,
        THROTTLE_BACKOFF_SECS=1,
        THROTTLE_MAX_BACKOFF_SECS=2,
        MAX_SERVER_WAITS=2,
        SERVER_BACKOFF_SECS=1,
        SERVER_MAX_BACKOFF_SECS=2,
        progress_lock=Lock(),
        download_stats={},
        print_lock=Lock(),
        print=Mock(),
        _tb_url_refresher=Mock(return_value=None),
        check_duplicate_in_drive=Mock(return_value=False),
        handle_file_processing=Mock(),
        DUPLICATE_SKIP=object(),
        progress_bar=SimpleNamespace(value=0, bar_style='', description=''),
    )
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), namespace)
    return namespace


class FakeResponse:
    def __init__(self, status_code=200, headers=None, text=''):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text
        self.closed = False

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


APACHE_SHOW_INDEX = """<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 3.2 Final//EN">
<html>
 <head><title>Index of /myuser/downloads/My Show</title></head>
 <body>
<h1>Index of /myuser/downloads/My Show</h1>
<table>
<tr><th><a href="?C=N;O=D">Name</a></th><th><a href="?C=M;O=A">Last modified</a></th><th><a href="?C=S;O=A">Size</a></th></tr>
<tr><td><a href="/myuser/downloads/">Parent Directory</a></td><td>&nbsp;</td><td>-</td></tr>
<tr><td><a href="Extras/">Extras/</a></td><td>2026-03-20 12:00</td><td>-</td></tr>
<tr><td><a href="Season%2001/">Season 01/</a></td><td>2026-03-20 12:00</td><td>-</td></tr>
<tr><td><a href=".htaccess">.htaccess</a></td><td>2026-03-20 12:00</td><td>128</td></tr>
<tr><td><a href="https://evil.example/steal.mkv">evil</a></td><td>2026-03-20 12:00</td><td>10M</td></tr>
<tr><td><a href="Show%20E01.mkv">Show E01.mkv</a></td><td>2026-03-20 12:00</td><td>450M</td></tr>
</table>
</body></html>
"""

NGINX_SEASON_INDEX = """<html>
<head><title>Index of /myuser/downloads/My Show/Season 01/</title></head>
<body>
<h1>Index of /myuser/downloads/My Show/Season 01/</h1><hr><pre><a href="../">../</a>
<a href="Show%20S01E02.mkv">Show S01E02.mkv</a>                    20-Mar-2026 12:34          524288000
<a href="Show%20S01E02.en.srt">Show S01E02.en.srt</a>              20-Mar-2026 12:34               4096
</pre><hr></body>
</html>
"""

APACHE_EXTRAS_INDEX = """<html><body><pre>
<a href="../">Parent Directory</a>
<a href="Trailer.mkv">Trailer.mkv</a> 2026-03-20 12:00 12.5M
</pre></body></html>
"""


class SeedhostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp_path = Path(temp.name)
        self.subject = load_subject(self.tmp_path)

    def test_classify_url_matches_only_seedbox_downloads_paths(self):
        classify = self.subject['_classify_url']
        for url in (
            'https://ds12345.seedhost.eu/myuser/downloads/',
            'https://ds12345.seedhost.eu/myuser/downloads/My%20Show/ep01.mkv',
            'https://sh99.seedhost.eu/alice/downloads',
            'http://ds12345.seedhost.eu/myuser/downloads/ep01.mkv',
        ):
            self.assertEqual(classify(url, False), 'seedhost', url)
            self.assertEqual(classify(url, True), 'seedhost', url)

        for unrelated in (
            'https://seedhost.eu/myuser/downloads/',
            'https://www.seedhost.eu/myuser/downloads/',
            'https://ds12345.seedhost.eu/myuser/rutorrent/',
            'https://ds12345.seedhost.eu/myuser/qbittorrent/',
            'https://ds12345.seedhost.eu.evil.test/myuser/downloads/a.mkv',
            'https://evil.test/?x=https://ds12345.seedhost.eu/myuser/downloads/a.mkv',
        ):
            self.assertEqual(classify(unrelated, False), 'direct', unrelated)

    def test_url_validation_rejects_http_credentials_queries_and_traversal(self):
        parse = self.subject['_seedhost_parse_url']
        err = self.subject['_SeedhostError']

        with self.assertRaisesRegex(err, 'HTTPS'):
            parse('http://ds12345.seedhost.eu/myuser/downloads/ep01.mkv')

        with self.assertRaisesRegex(err, 'without credentials'):
            parse('https://user:pass@ds12345.seedhost.eu/myuser/downloads/ep01.mkv')

        with self.assertRaisesRegex(err, 'without query'):
            parse('https://ds12345.seedhost.eu/myuser/downloads/?C=N;O=D')

        for bad in (
            'https://ds12345.seedhost.eu/myuser/downloads/%2e%2e/secret',
            'https://ds12345.seedhost.eu/myuser/downloads/Show/..%2fsecret',
            'https://ds12345.seedhost.eu/myuser/downloads/Show\\ep.mkv',
        ):
            with self.assertRaisesRegex(err, 'invalid file path'):
                parse(bad)

        canonical, host, rel = parse('https://DS12345.seedhost.eu/myuser/downloads/My%20Show/Ep%2001.mkv')
        self.assertEqual(canonical, 'https://ds12345.seedhost.eu/myuser/downloads/My%20Show/Ep%2001.mkv')
        self.assertEqual(host, 'ds12345.seedhost.eu')
        self.assertEqual(rel, 'My Show/Ep 01.mkv')

    def test_auth_validation_and_colab_secret_fallback(self):
        fields = self.subject['seedhost_fields']
        self.assertEqual(self.subject['_seedhost_auth'](), ('myuser', 'private-seedhost-password'))

        fields['USERNAME'].value = ''
        fields['PASSWORD'].value = ''
        self.assertIsNone(self.subject['_seedhost_auth']())

        fields['USERNAME'].value = 'only-user'
        with self.assertRaisesRegex(self.subject['_SeedhostError'], 'both'):
            self.subject['_seedhost_auth']()

        fields['USERNAME'].value = ''
        self.subject['get_colab_secret'] = lambda key: {
            'SEEDHOST_USERNAME': 'secret-user',
            'SEEDHOST_PASSWORD': 'secret-pass',
        }.get(key, '')
        self.subject['_seedhost_refresh_secrets']()
        self.assertEqual(self.subject['_seedhost_auth'](), ('secret-user', 'secret-pass'))

    def test_single_file_resolution_and_405_fallback(self):
        subject = self.subject
        file_url = 'https://ds12345.seedhost.eu/myuser/downloads/Movie%20(2025).mkv'
        session = Mock()
        session.request.side_effect = [
            FakeResponse(405),
            FakeResponse(200, {'Content-Type': 'video/x-matroska', 'Content-Length': str(200 * 1024 ** 2)}),
        ]
        subject['requests'] = SimpleNamespace(
            Session=lambda: nullcontext(session),
            RequestException=requests.RequestException,
        )

        tasks = subject['resolve_seedhost'](file_url)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].url, file_url)
        self.assertEqual(tasks[0].link_type, 'seedhost')
        self.assertEqual(tasks[0].source, 'seedhost')
        self.assertEqual(tasks[0].filename, 'Movie (2025).mkv (200.0 MB)')
        self.assertTrue(tasks[0].selected_by_default)
        # Verify credentials are never stored in serialized DownloadTask
        saved = json.dumps(asdict(tasks[0]))
        self.assertNotIn('private-seedhost-password', saved)

    def test_recursive_folder_resolution_apache_and_nginx_with_redirect_and_dedup(self):
        subject = self.subject
        base = 'https://ds12345.seedhost.eu/myuser/downloads/My%20Show'
        base_dir = base + '/'
        season_dir = base_dir + 'Season%2001/'
        extras_dir = base_dir + 'Extras/'

        seen_paths = []
        subject['_tb_contextual_filename'] = lambda rel: (seen_paths.append(rel), posixpath.basename(rel))[1]

        def fake_request(method, url, **kwargs):
            self.assertFalse(kwargs['allow_redirects'])
            self.assertEqual(kwargs['auth'], ('myuser', 'private-seedhost-password'))
            if url == base:
                return FakeResponse(301, {'Location': base_dir})
            if method == 'HEAD' and url == base_dir:
                return FakeResponse(200, {'Content-Type': 'text/html; charset=UTF-8'})
            if method == 'HEAD' and url == base_dir + 'Show%20E01.mkv':
                return FakeResponse(200, {'Content-Type': 'video/x-matroska', 'Content-Length': str(450 * 1024 ** 2)})
            if method == 'GET' and url == base_dir:
                return FakeResponse(200, {'Content-Type': 'text/html'}, APACHE_SHOW_INDEX)
            if method == 'GET' and url == season_dir:
                return FakeResponse(200, {'Content-Type': 'text/html'}, NGINX_SEASON_INDEX)
            if method == 'GET' and url == extras_dir:
                return FakeResponse(200, {'Content-Type': 'text/html'}, APACHE_EXTRAS_INDEX)
            return FakeResponse(404)

        session = Mock()
        session.request.side_effect = fake_request
        subject['requests'] = SimpleNamespace(
            Session=lambda: nullcontext(session),
            RequestException=requests.RequestException,
        )

        # Paste both the folder URL (without trailing slash) and a file URL inside it
        tasks, youtube, mega, debrid = subject['resolve_all_links'](
            [base, base_dir + 'Show%20E01.mkv'], None, {}, 'rd-key', debrid_service='rd'
        )
        self.assertFalse(youtube or mega or debrid)
        self.assertEqual(
            [t.url for t in tasks],
            [
                base_dir + 'Show%20E01.mkv',
                extras_dir + 'Trailer.mkv',
                season_dir + 'Show%20S01E02.en.srt',
                season_dir + 'Show%20S01E02.mkv',
            ],
        )
        # Extras file is deselected by default; main episodes and subs are selected
        self.assertEqual([t.selected_by_default for t in tasks], [True, False, True, True])
        # Sizes parsed from Apache (450M, 12.5M) and nginx (524288000, 4096)
        self.assertEqual(tasks[0].filename, 'Show E01.mkv (450.0 MB)')
        self.assertEqual(tasks[1].filename, 'Trailer.mkv (12.5 MB)')
        self.assertEqual(tasks[3].filename, 'Show S01E02.mkv (500.0 MB)')
        # Relative paths passed to _tb_contextual_filename exclude /<user>/downloads/
        self.assertTrue(all(not p.startswith('myuser/') and not p.startswith('downloads/') for p in seen_paths))

    def test_redirect_outside_host_or_to_http_is_refused(self):
        subject = self.subject
        url = 'https://ds12345.seedhost.eu/myuser/downloads/ep.mkv'
        for location in (
            'https://evil.example/myuser/downloads/ep.mkv',
            'http://ds12345.seedhost.eu/myuser/downloads/ep.mkv',
        ):
            with self.subTest(location=location):
                session = Mock()
                session.request.return_value = FakeResponse(302, {'Location': location})
                subject['requests'] = SimpleNamespace(
                    Session=lambda: nullcontext(session),
                    RequestException=requests.RequestException,
                )
                with self.assertRaisesRegex(subject['_SeedhostError'], 'refusing to send credentials'):
                    subject['resolve_seedhost'](url)

    def test_auth_errors_surface_actionable_diagnostics(self):
        subject = self.subject
        url = 'https://ds12345.seedhost.eu/myuser/downloads/ep.mkv'
        session = Mock()
        session.request.return_value = FakeResponse(401)
        subject['requests'] = SimpleNamespace(
            Session=lambda: nullcontext(session),
            RequestException=requests.RequestException,
        )
        with self.assertRaisesRegex(subject['_SeedhostError'], 'HTTP 401'):
            subject['resolve_seedhost'](url)

        subject['seedhost_fields']['USERNAME'].value = ''
        subject['seedhost_fields']['PASSWORD'].value = ''
        with self.assertRaisesRegex(subject['_SeedhostError'], 'requires HTTP authentication'):
            subject['resolve_seedhost'](url)

    def test_download_worker_passes_http_auth_to_aria2_and_strips_size_suffix(self):
        subject = self.subject
        task = subject['DownloadTask'](
            url='https://ds12345.seedhost.eu/myuser/downloads/Show%20E01.mkv',
            original_url='https://ds12345.seedhost.eu/myuser/downloads/Show%20E01.mkv',
            filename='Show E01.mkv (450.0 MB)',
            source='seedhost',
            link_type='seedhost',
        )
        downloaded_file = self.tmp_path / 'Show E01.mkv'
        downloaded_file.write_bytes(b'video-bytes')

        launched_cmds = []

        def fake_popen(cmd, **kwargs):
            launched_cmds.append(cmd)
            proc = SimpleNamespace(
                stdout=[f'Download complete: {downloaded_file}\n'],
                returncode=0,
                wait=lambda: 0,
                terminate=Mock(),
            )
            return proc

        subject['subprocess'] = SimpleNamespace(Popen=fake_popen, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT)
        result = subject['download_worker'](task, '')
        self.assertEqual(result.status, 'done')
        self.assertEqual(len(launched_cmds), 1)
        cmd = launched_cmds[0]
        self.assertIn('--http-user', cmd)
        self.assertEqual(cmd[cmd.index('--http-user') + 1], 'myuser')
        self.assertIn('--http-passwd', cmd)
        self.assertEqual(cmd[cmd.index('--http-passwd') + 1], 'private-seedhost-password')
        self.assertEqual(cmd[cmd.index('-o') + 1], 'Show E01.mkv')
        self.assertEqual(cmd[cmd.index('-x') + 1], '8')
        subject['handle_file_processing'].assert_called_once_with(str(downloaded_file), source='seedhost')

    def test_aria2_stops_immediately_on_seedhost_401_and_redacts_basic_auth(self):
        subject = self.subject
        redacted = subject['_redact_transfer_error']('Authorization: Basic dXNlcjpwYXNz https://ds1.seedhost.eu/u/downloads/a.mkv')
        self.assertNotIn('dXNlcjpwYXNz', redacted)
        self.assertIn('Basic [hidden]', redacted)
        self.assertIn('[URL]', redacted)

        calls = []

        def fake_popen(cmd, **kwargs):
            calls.append(cmd)
            return SimpleNamespace(
                stdout=['[ERROR] CUID#7 - Download aborted. URI=https://ds1.seedhost.eu/u/downloads/a.mkv\n',
                        'Exception: [AbstractCommand.cc:351] errorCode=24 Authorization failed. status=401\n'],
                returncode=24,
                wait=lambda: 24,
                terminate=Mock(),
            )

        subject['subprocess'] = SimpleNamespace(Popen=fake_popen, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT)
        task = subject['DownloadTask'](
            url='https://ds12345.seedhost.eu/myuser/downloads/Show%20E01.mkv',
            original_url='https://ds12345.seedhost.eu/myuser/downloads/Show%20E01.mkv',
            filename='Show E01.mkv',
            source='seedhost',
            link_type='seedhost',
        )
        subject['download_worker'](task, '')
        # Should NOT retry 3 times on HTTP 401
        self.assertEqual(len(calls), 1)
        self.assertEqual(task.status, 'failed')
        self.assertIn('Seedhost HTTP authentication failed', task.error)

    def test_connection_button_reports_success_and_missing_url(self):
        subject = self.subject
        session = Mock()
        session.request.return_value = FakeResponse(200, {'Content-Type': 'text/html'})
        subject['requests'] = SimpleNamespace(
            Session=lambda: nullcontext(session),
            RequestException=requests.RequestException,
        )
        subject['_seedhost_test_connection']()
        self.assertEqual(subject['seedhost_status'].value, 'Seedhost HTTPS connected.')
        self.assertFalse(subject['btn_seedhost_test'].disabled)

        subject['seedhost_fields']['URL'].value = ''
        subject['_seedhost_test_connection']()
        self.assertIn('Enter a Seedhost Downloads URL', subject['seedhost_status'].value)


if __name__ == '__main__':
    unittest.main()
