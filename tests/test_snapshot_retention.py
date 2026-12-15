"""Generated snapshot cleanup is confined to recorded, sealed cache files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ditnotes import catalog_index as index


class SnapshotRetention(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.notes = self.project/'_DIT_NOTES'
        self.snapshots = self.notes/'.catalogs'

    def publish(self, n):
        result = index.build(self.project, {'assets': [], 'counter':n}, None,
                             dict(text='text', clip='clip', reranker='rank'))
        self.assertEqual(index.read_snapshot(self.project)['catalog']['counter'], n)
        return self.snapshots/result['catalog_revision']

    def test_republish_and_interrupted_cleanup(self):
        a, b, c = [self.publish(n) for n in range(3)]
        self.assertEqual(self.publish(0), a)
        with patch.object(Path, 'unlink', side_effect=PermissionError):
            d = self.publish(3)
        self.assertTrue(b.exists())
        e = self.publish(4)
        self.assertEqual(set(self.snapshots.iterdir()), {a, d, e})

    def test_legacy_modified_extra_and_symlink_are_preserved(self):
        legacy = self.publish(0)
        seal = json.loads((legacy/'seal.json').read_text())
        del seal['generated_by']
        (legacy/'seal.json').write_text(json.dumps(seal))
        index._publish_generation(self.notes, legacy.name, index._file_hash(legacy/'seal.json'))
        modified = self.publish(1)
        (modified/'catalog.json').write_text('edited')
        extra = self.publish(2)
        (extra/'notes.txt').write_text('keep')
        link = self.publish(3)
        outside = self.project/'originals'
        link.rename(outside)
        link.symlink_to(outside, target_is_directory=True)
        for n in range(4, 10):
            self.publish(n)
        self.assertTrue((legacy/'vectors.json').exists())
        self.assertEqual((modified/'catalog.json').read_text(), 'edited')
        self.assertEqual((extra/'notes.txt').read_text(), 'keep')
        self.assertTrue(link.is_symlink())
        self.assertTrue((outside/'vectors.json').exists())
