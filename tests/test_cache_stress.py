"""Exercise laptop snapshots with disposable camera files, a WAL and 1,000 stills."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from ditnotes import multivolume, sqlite_safety
from ditnotes.project_store import ProjectStore


class OfflineCacheStress(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.shared = base / 'laptop'
        self.shared.mkdir()
        self.mount = base / 'primary'
        project = self.mount / 'Ingests'
        self.notes = project / '_DIT_NOTES'
        self.frames = self.notes / 'frames'
        self.frames.mkdir(parents=True)
        self.online = True
        profile = dict(volume_mount=str(self.mount), volume_uuid='FIXTURE', project_root=str(project))
        registry = dict(schema=1, shoot_id='test', active_primary='a', profiles={'a': profile})
        (self.shared / 'shoot.json').write_text(json.dumps(registry))
        self.media = project / 'camera.MP4'
        self.media.write_bytes(b'private-camera-content')
        self.store = ProjectStore(self.notes / 'project.sqlite3', 'fixture')
        self.addCleanup(self.store.close)
        self.store.add_annotation('content', 'Editor note')
        self.db = self.store.db
        with self.db:
            self.db.execute('CREATE TABLE private_history(text)')
            self.db.execute("INSERT INTO private_history VALUES('private-history-content')")
        self.library = self.open_library()
        self.cache = self.library._root('a')

    def open_library(self):
        def probe(path):
            if not self.online:
                raise OSError('Disconnected')
            return {'mount': str(path), 'uuid': 'FIXTURE'}
        library = multivolume.MultiVolumeLibrary(self.shared, probe=probe)
        self.addCleanup(library.close)
        return library

    def publish(self, count, revision):
        links = [dict(seconds=i, image_url=f'/notes/frames/{i}.jpg') for i in range(count)]
        asset = dict(name=self.media.name, relative_path=self.media.name, id='clip', content_id='content',
                     kind='video', duration=1200, highlights=links)
        catalog = dict(project={'id': 'fixture'}, assets=[asset], inventory_revision=str(revision))
        (self.notes / 'catalog.json').write_text(json.dumps(catalog))

    def frame(self, number):
        return self.library.resolve_image(f'/primaries/a/notes/frames/{number}.jpg')

    def test_annotations_and_incremental_refresh_at_scale(self):
        for i in range(1000):
            (self.frames / f'{i}.jpg').write_bytes(f'{i:04}'.encode() * 1024)
        self.publish(1000, 1)
        self.library.refresh('a')
        first = self.library.cached('a')
        self.assertEqual(len(first['images']), 1000)
        self.assertFalse(self.frame(0).samefile(self.frames / '0.jpg'))

        # Exercise WAL churn without operator edits. No new cache generation.
        with self.db:
            self.db.execute("INSERT INTO private_history VALUES('another entry')")
        self.library.refresh('a')
        self.assertEqual(self.library.cached('a')['root'], first['root'])

        # A note edit updates the JSON while avoiding all image transfers.
        self.store.add_annotation('content', 'New note')
        with patch.object(shutil, 'copyfile', wraps=shutil.copyfile) as copyfile, \
                patch.object(multivolume, '_hash', wraps=multivolume._hash) as checksum:
            self.library.refresh('a')
            self.assertFalse([c for c in copyfile.call_args_list if Path(c.args[0]).suffix == '.jpg'])
            self.assertFalse([c for c in checksum.call_args_list if Path(c.args[0]).suffix == '.jpg'])
        self.assertEqual({a['text'] for a in self.library.cached('a')['state']['annotations']},
                         {'Editor note', 'New note'})

        # A rewritten source can have exactly the same size and mtime.
        changed = self.frames / '1.jpg'
        stat = changed.stat()
        changed.write_bytes(b'new!' * 1024)
        os.utime(changed, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        (self.frames / '999.jpg').unlink()
        self.publish(999, 2)
        self.library.refresh('a')
        self.assertEqual(self.frame(1).read_bytes(), b'new!' * 1024)
        self.assertEqual((first['root'] / 'images/frames/1.jpg').read_bytes(), b'0001' * 1024)
        with self.assertRaises(ValueError):
            self.frame(999)

        # Rotate out the first generation, then read the retained files offline.
        (self.frames / '999.jpg').write_bytes(b'restored')
        self.publish(1000, 3)
        self.library.refresh('a')
        self.assertLessEqual(len(list(self.cache.glob('generation-*'))), 3)
        self.online = False
        self.library = self.open_library()
        self.assertEqual(self.frame(999).read_bytes(), b'restored')
        self.assertEqual(self.frame(0).read_bytes(), b'0000' * 1024)
        self.assertEqual(len(self.library.cached('a')['images']), 1000)
        self.assertEqual(self.media.read_bytes(), b'private-camera-content')
        self.assertEqual(self.db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
        self.assertEqual(self.db.execute('SELECT count(*) FROM private_history').fetchone()[0], 2)
        self.assertFalse(list(self.cache.rglob('*.sqlite3*')))
        self.assertFalse(list(self.cache.rglob('*.MP4')))
        for file in self.cache.rglob('*.json'):
            self.assertNotIn(b'private-history-content', file.read_bytes())

    def test_failed_publish_then_corruption_and_reconnect(self):
        source = self.frames / '0.jpg'
        source.write_bytes(b'original')
        self.publish(1, 1)
        self.library.refresh('a')
        pointer = self.cache / 'current.json'
        before = pointer.read_bytes()
        self.store.add_annotation('content', 'Retained on drive')

        # Exit the writer without finally blocks to exercise real restart recovery.
        child = """
import os, sys
from ditnotes.multivolume import MultiVolumeLibrary
def interrupt(phase):
    if phase == 'before_cache_publish':
        os._exit(91)
library = MultiVolumeLibrary(sys.argv[1], probe=lambda p: {'mount': str(p), 'uuid': 'FIXTURE'},
                             checkpoint=interrupt)
library.refresh('a')
"""
        # Mirror the hosted fixture suite's SQLite guard mock across exec.
        if isinstance(sqlite_safety.require_safe_sqlite, Mock):
            child = "from unittest.mock import patch\npatch('ditnotes.sqlite_safety.require_safe_sqlite').start()\n" + child
        writer = subprocess.run([sys.executable, '-c', child, str(self.shared)],
                                cwd=Path(__file__).resolve().parents[1], timeout=15)
        self.assertEqual(writer.returncode, 91)
        self.assertTrue(list(self.cache.glob('.pending-*')))
        self.assertEqual(pointer.read_bytes(), before)
        self.online = False
        self.library = self.open_library()
        self.assertEqual(self.frame(0).read_bytes(), b'original')
        self.assertEqual(len(self.library.cached('a')['state']['annotations']), 1)
        self.online = True
        self.library.refresh('a')
        self.assertEqual(len(self.library.cached('a')['state']['annotations']), 2)

        # Damage shared laptop cache bytes. Never serve them or alter the primary.
        image = self.frame(0)
        stamp = image.stat()
        image.write_bytes(b'corrupt!')
        os.utime(image, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        with self.assertRaises(ValueError):
            self.frame(0)
        self.assertEqual(source.read_bytes(), b'original')
        # A normal refresh should repair a rejected image without requiring a new edit.
        self.library.refresh('a')
        self.assertEqual(self.frame(0).read_bytes(), b'original')
        self.assertFalse(list(self.cache.glob('.pending-*')))

    def test_pre_upgrade_cache_offline_and_no_hardlink_support(self):
        source = self.frames / '0.jpg'
        source.write_bytes(b'legacy')
        self.publish(1, 1)
        self.library.refresh('a')
        current = self.cache / 'current.json'
        pointer = json.loads(current.read_text())
        path = self.cache / pointer['generation'] / 'seal.json'
        seal = json.loads(path.read_text())
        path.write_text(json.dumps({k: seal[k] for k in ('schema', 'primary_id', 'checksums')}))
        pointer['seal_sha256'] = multivolume._hash(path)
        current.write_text(json.dumps(pointer))
        self.online = False
        self.library = self.open_library()
        self.assertEqual(self.frame(0).read_bytes(), b'legacy')
        self.online = True
        self.library.refresh('a')
        self.store.add_annotation('content', 'Edit on a laptop without hard links')
        with patch.object(os, 'link', side_effect=OSError('Unsupported')) as link:
            self.library.refresh('a')
            link.assert_called()
        self.assertEqual(self.frame(0).read_bytes(), b'legacy')
        self.assertFalse(self.frame(0).samefile(source))
        self.assertEqual(len(self.library.cached('a')['state']['annotations']), 2)
