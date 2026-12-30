"""Exercise a disposable day's card folders and the normal offline HTTP endpoint."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes.duplicate_diagnostics import investigate, folders
from ditnotes.library import _stat
from tests import test_metadata_api as fixture


class CardScan(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.notes = self.root / '_DIT_NOTES'
        self.notes.mkdir()
        self.day = '20261201'
        self.records = {}
        self.catalog = []
        (self.notes / 'project.json').write_text('{}')

    def put(self, name, data, tracked=True):
        rel = self.day + '/' + name
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if tracked:
            digest = hashlib.sha256(data).hexdigest()
            self.records[rel] = dict(sha256=digest, stat=_stat(path))
            self.catalog.append(dict(relative_path=rel, content_id=digest))
        return path

    def check(self):
        (self.notes / 'state.json').write_text(json.dumps(dict(paths=self.records)))
        (self.notes / 'catalog.json').write_text(json.dumps(dict(assets=self.catalog)))
        return investigate(self.root, self.day, threading.Event(), lambda *args: None)

    def test_day_includes_cards_no_longer_in_catalog(self):
        for card in ('Pocket4P-B-006', 'Pocket4P-B-020'):
            self.put(card + '/clip.LRF', b'preview', False)
        self.put('Pocket4P-B-006/clip.MP4', b'original')
        self.put('Other/relabelled.mp4', b'original')
        self.put('Third/another.mp4', b'original')
        with sqlite3.connect(self.notes / 'project.sqlite3') as conn:
            conn.execute('CREATE TABLE premiere_redirects(relative_path TEXT)')
            conn.execute("INSERT INTO premiere_redirects VALUES ('20261201/Pocket4P-B-020/CLIP.mp4')")
        journal = self.notes / '.quarantine/cleanup.json'
        journal.parent.mkdir()
        journal.write_text('unfinished')
        result = self.check()
        self.assertEqual(
            (result['files'], result['exact_copies'], result['extra_bytes'], result['companions']),
            (5, 3, 23, 1),
        )
        self.assertIn('meets Library checks', str(result))
        self.assertIn('camera previews', str(result))
        self.assertEqual(journal.read_text(), 'unfinished')
        self.assertEqual(folders(self.root), [self.day])
        self.assertTrue((self.root / self.day / 'Pocket4P-B-020/clip.LRF').exists())

    def test_same_name_does_not_imply_equal(self):
        for card, data in zip('ABC', [b'aaa', b'bbb', b'larger']):
            self.put(card + '/shot.mp4', data)
        with patch('ditnotes.duplicate_diagnostics.stream_digest', side_effect=['X', 'Y', 'X']):
            result = self.check()
        self.assertEqual(result['exact_copies'], 0)
        self.assertEqual(result['stream_matches'], 1)
        self.assertIn('different video or audio', str(result))

    def test_stale_missing_unhashed_and_earlier_missing(self):
        a = self.put('A/recording.mov', b'a')
        self.put('B/recording.mov', b'a')
        self.records['20261111/C/recording.mov'] = self.records[self.day + '/A/recording.mov']
        self.put('X/d.MOV', b'xx', False)
        self.put('Y/d.MOV', b'xx')
        self.put('Z/a.MP4', b'hello')
        self.records[self.day + '/Z/a.MP4']['sha256'] = None
        self.put('Z/b.MP4', b'hello')
        self.put('Z/a.wav', b'old')
        self.put('Z/b.wav', b'old')
        self.records[self.day + '/Z/b.wav']['stat']['inode'] = 0
        result = self.check()
        self.assertEqual(result['exact_copies'], 4)
        for reason in [
            'Earliest Library copy',
            'missing from the Library',
            'awaiting a Library check',
            'file changed since last check',
        ]:
            self.assertIn(reason, str(result))
        self.assertEqual(a.read_bytes(), b'a')

    def test_earlier_unindexed_copy_and_closed_database(self):
        self.put('A/early.mp4', b'same', False)
        self.put('B/later.mp4', b'same')
        self.put('C/last.mp4', b'same')
        db = self.notes / 'project.sqlite3'
        conn = sqlite3.connect(db)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE premiere_redirects(relative_path TEXT)')
        conn.close()
        report = self.check()
        self.assertEqual(report['exact_copies'], 2)
        self.assertEqual(
            sum(r['count'] for r in report['findings'] if 'meets Library checks' in r['reason']), 1
        )
        self.assertEqual(list(self.notes.glob('project.sqlite3-*')), [])

    def test_links_and_empty_files(self):
        a = self.put('Card/a.wav', b'keep')
        os.link(a, a.with_name('hardlink.wav'))
        a.with_name('symlink.wav').symlink_to(a)
        self.put('Card/a.jpg', b'', False)
        self.put('Card/b.jpg', b'', False)
        result = self.check()
        self.assertEqual(result['exact_copies'], 0)
        self.assertEqual(result['skipped'], 1)
        with self.assertRaises(ValueError):
            investigate(self.root, '../', threading.Event(), lambda *args: None)


class DiagnosticHTTP(unittest.TestCase):
    setUp = fixture.API.setUp
    tearDown = fixture.API.tearDown
    endpoint = '/api/diagnostics/duplicates'

    def post(self, body, origin=None):
        return fixture.API.request(
            self, self.endpoint, body, origin or f'http://127.0.0.1:{self.server.server_port}'
        )

    def test_only_local_explicit_folder_and_no_recovery(self):
        day = self.project / '20261201'
        day.mkdir()
        for name in ('a.jpg', 'b.jpg'):
            (day / name).write_bytes(b'photo')
        self.assertEqual(self.post(dict(action='folders'), 'https://example.com')[0], 403)
        self.assertEqual(json.loads(self.post(dict(action='folders'))[1])['folders'], [day.name])
        for invalid in ('_DIT_NOTES', '..', '/tmp', '20261201/../'):
            self.assertEqual(self.post(dict(action='check', folder=invalid))[0], 400)
        with patch('ditnotes.duplicates.review', side_effect=AssertionError):
            status, raw = self.post(dict(action='check', folder=day.name))
        self.assertEqual(status, 200)
        result = json.loads(raw.splitlines()[-1])['result']
        self.assertEqual(result['exact_copies'], 1)
        self.assertNotIn(str(day), str(result))

    def test_cancel_during_check_and_quick_export(self):
        day = self.project / '20261201'
        day.mkdir()
        started = threading.Event()
        stopped = threading.Event()

        def slow(project, folder, cancel, progress):
            started.set()
            if cancel.wait(6):
                stopped.set()
            return {}

        body = dict(action='check', folder=day.name)
        port = self.server.server_port
        with patch('ditnotes.duplicate_diagnostics.investigate', side_effect=slow):
            client = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            client.request(
                'POST',
                self.endpoint,
                json.dumps(body),
                {'Origin': f'http://127.0.0.1:{port}', 'Content-Type': 'application/json'},
            )
            response = client.getresponse()
            self.assertTrue(started.wait(2))
            self.assertEqual(self.post(body)[0], 409)
            self.assertEqual(fixture.API.request(self, '/api/diagnostics')[0], 200)
            response.close()
            client.close()
            self.assertTrue(stopped.wait(4))
