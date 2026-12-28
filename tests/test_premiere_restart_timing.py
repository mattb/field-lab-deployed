"""Replay a stalled pre-queue projection across a Library restart."""
import json
import time
import unittest
from unittest.mock import patch

from ditnotes.catalog_index import Snapshots
from ditnotes.premiere_bridge import PremiereBridge, PremiereJournalWorker
from ditnotes.server import create_server
from tests import test_multivolume as volume_fixture
from tests import test_premiere_bridge as fixture
from tests.test_premiere_recovery import saved


class RestartTimingTests(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp
    tearDown = fixture.BridgeTests.tearDown
    write_catalog = fixture.BridgeTests.write_catalog

    def new_worker(self):
        return PremiereJournalWorker(self.project, Snapshots(self.project).inventory)

    def poll(self):
        return self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])

    def test_saved_three_stalled_before_enqueue_restarts_without_repairing(self):
        self.cat['inventory_revision'] = 'shoot-day'
        self.write_catalog()
        for revision in (1, 2, 3):
            with self.bridge._store() as store:
                store.add_annotation('sha', f'Edit {revision}')
            result = self.bridge.acknowledge(saved(self.bridge.queue_snapshot()))
            self.assertEqual(result['saved_revision'], revision)

        with self.bridge._store() as store:
            person = store.assign_clip_person('sha', name='Sam')['person_id']
        self.cat['assets'][0]['transcript'][0]['end'] = 10.15
        self.write_catalog()
        # The previous release aborted before an operation existed. Nothing
        # changes on disk between this failure and the upgraded worker's tick.
        old = self.new_worker()
        with patch('ditnotes.premiere_bridge.build_snapshot',
                   side_effect=ValueError('Source time exceeds clip duration')):
            with self.assertRaisesRegex(ValueError, 'Source time exceeds clip duration'):
                old.tick()
        self.assertEqual(old.bridge.status()['desired_revision'], 3)
        self.assertIsNone(self.poll())

        worker = self.new_worker()
        worker.tick()
        op = self.poll()
        self.assertEqual(op['revision'], 4)
        self.assertEqual(op['base_readback']['native_project_guid'], 'original')
        self.assertEqual(op['assets'][0]['people'], [{'id': person, 'name': 'Sam'}])
        self.assertEqual(worker.bridge.status()['saved_revision'], 3)
        # Premiere remains closed. Restart again, then accept a save through
        # the filesystem exchange. Only one new snapshot should ever appear.
        resumed = self.new_worker()
        resumed.tick()
        self.assertEqual(self.poll(), op)
        receipt = saved(op)
        receipt['readback']['person_bins'] = [{'person_id': person, 'name': 'Sam', 'native_id': 'bin'}]
        (self.bridge.exchange / 'receipt.json').write_text(json.dumps(receipt))
        resumed.tick()
        self.new_worker().tick()
        self.assertIsNone(self.poll())
        status = resumed.bridge.status()
        self.assertEqual((status['saved_revision'], status['desired_revision']), (4, 4))
        self.assertEqual(status['snapshot_summary']['person_bins'], 1)
        self.assertEqual(json.loads((self.notes / 'catalog.json').read_text()), self.cat)


class ServerTimingTests(unittest.TestCase):
    """Exercise startup of both production journal wrappers without polling the panel."""
    setUp = volume_fixture.MultiVolumeTests.setUp
    probe = volume_fixture.MultiVolumeTests.probe
    project = volume_fixture.MultiVolumeTests.project

    def check_startup(self, **options):
        root = self.project('annex')
        notes = root / '_DIT_NOTES'
        asset = dict(id='clip', content_id='same-content', relative_path='clip.mp4',
                     name='clip.mp4', duration=10, kind='video',
                     highlights=[{'seconds': 11, 'note': 'Outside clip'}])
        catalog = dict(project={'id': 'annex-project'}, inventory_revision='latest', assets=[asset])
        (notes / 'catalog.json').write_text(json.dumps(catalog))
        bridge = PremiereBridge(root, Snapshots(root).inventory)
        bridge.prepare(root / 'Paired.prproj')
        with bridge._store() as store:
            store.assign_clip_person('same-content', name='Lee')
        with patch('ditnotes.server.SearchBackend', volume_fixture.FakeBackend):
            server = create_server(root, 0, self.base, **options)
        self.addCleanup(server.server_close)
        worker = server.premiere_worker
        deadline = time.monotonic() + 5
        while worker.last_checked_at is None and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertIsNotNone(worker.last_checked_at)
        self.assertIsNone(worker.error)
        op = json.loads((bridge.exchange / 'request.json').read_text())
        self.assertEqual(op['assets'][0]['people'][0]['name'], 'Lee')
        self.assertEqual(worker.bridge.timing_repairs['omitted'], 1)

    def test_mounted_startup(self):
        self.check_startup(check_project=lambda: None)

    def test_registered_shoot_startup(self):
        self.check_startup(shoot_library=self.library)
