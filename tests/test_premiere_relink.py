"""Exercise the real cleanup and bridge journals with a simulated Premiere panel."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from ditnotes import duplicates as dup
from ditnotes.atomic import atomic_json
from ditnotes.library import _catalog, _lock, _sha, _stat
from ditnotes.premiere_bridge import PremiereBridge, PremiereJournalWorker
from ditnotes.project_store import ProjectStore


class PremiereRelinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()
        self.notes = self.project / '_DIT_NOTES'
        self.db = self.notes / 'project.sqlite3'
        self.identity = dict(id='shoot', ingest_paths=['20261210', '20261211'])
        atomic_json(self.notes / 'project.json', self.identity)
        self.keeper = self.project / '20261210/Card A/shot.mp4'
        self.copy = self.project / '20261211/Card B/shot.mp4'
        self.records = {}
        for path, asset in ((self.keeper, 'first'), (self.copy, 'second')):
            path.parent.mkdir(parents=True)
            path.write_bytes(b'synthetic footage')
            self.records[str(path.relative_to(self.project))] = dict(
                asset_id=asset, status='pending', stat=_stat(path), duration=12,
                sha256=None, aliases=[], profile_id='test')
        self.digest = _sha(self.keeper)
        self.publish()
        with ProjectStore(self.db, 'shoot') as store:
            store.add_annotation(self.digest, 'Keep the wide shot')
            store.set_asset_tags(self.digest, ['Station'], 0)
        self.bridge = PremiereBridge(self.project)
        self.pair = self.bridge.prepare(str(self.project / 'Field.prproj'))
        timeout = patch.object(dup, 'RELINK_TIMEOUT', 2)
        timeout.start()
        self.addCleanup(timeout.stop)

    def publish(self):
        atomic_json(self.notes / 'state.json', dict(paths=self.records))
        _catalog(self.notes, self.identity, self.records)

    def verify_copies(self):
        for record in self.records.values():
            record['sha256'] = self.digest
        self.publish()

    def receipt(self, op, *, imported=True):
        receipt = {key: op[key] for key in ('protocol', 'project_id', 'operation_id',
                                            'desired_hash', 'native_project_path')}
        assets = [dict(asset_id=a['asset_id'], path=a['path']) for a in op['assets']]
        receipt.update(status='saved', readback=dict(assets=assets))
        if op['projection_version'] == 4:
            receipt['readback'].update(project_guid='field-guid', remaining_paths=[], relinked=True,
                                       aliases=assets if imported else [])
        else:
            receipt['readback']['native_project_guid'] = 'field-guid'
        return receipt

    def saved_before_verification(self):
        # Duration probes can populate Premiere before content IDs are known.
        initial = self.bridge.queue_snapshot()
        self.assertCountEqual([a['asset_id'] for a in initial['assets']], ['first', 'second'])
        self.bridge.acknowledge(self.receipt(initial))
        self.verify_copies()

    def start_cleanup(self, pool, *, extra=None):
        request = dict(action='delete_selected', selected=['second', *(extra or {})], project='shoot', plan=dup.review(self.project)['plan'])
        result = pool.submit(dup.change, self.project, request)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if result.done():
                self.fail(f'Cleanup returned {result.result()} before Premiere saved')
            op = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
            if op:
                self.assertEqual(op['projection_version'], 4)
                expected = {'second': str(self.copy), **(extra or {})}
                self.assertCountEqual([(a['asset_id'], a['old_path']) for a in op['assets']],
                                      expected.items())
                asset = next(a for a in op['assets'] if a['asset_id'] == 'second')
                self.assertEqual((asset['keeper_id'], asset['path']), ('first', str(self.keeper)))
                self.assertEqual((asset['sha256'], asset['duration']), (self.digest, 12))
                return result, op
            time.sleep(.01)
        self.fail('Premiere received no relink request')

    def test_busy_premiere_waits_before_reading_media(self):
        self.verify_copies()
        initial = self.bridge.queue_snapshot()
        plan = dup.review(self.project)
        self.assertEqual(plan['waiting_for_sync'], 'queued')
        with patch.object(dup, '_identical', side_effect=AssertionError('premature comparison')):
            with self.assertRaisesRegex(ValueError, 'Premiere'):
                dup.change(self.project, dict(action='delete_selected', selected=['second'], project='shoot', plan=plan['plan']))
        self.assertTrue(self.copy.exists())
        self.bridge.acknowledge(self.receipt(initial))
        self.assertIsNone(dup.review(self.project)['waiting_for_sync'])

    def test_verified_recopy_never_imported(self):
        self.verify_copies()
        initial = self.bridge.queue_snapshot()
        self.assertEqual([a['path'] for a in initial['assets']], [str(self.keeper)])
        self.bridge.acknowledge(self.receipt(initial))
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            # A manually imported clip can still reference an unsynced path.
            receipt = self.receipt(op, imported=False)
            receipt['readback']['remaining_paths'] = [str(self.copy)]
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(receipt)
            self.assertEqual(_sha(self.copy), self.digest)
            self.bridge.acknowledge(self.receipt(op, imported=False))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertFalse(self.copy.exists())
        self.assertEqual(_sha(self.keeper), self.digest)

    def test_cancelled_scan_does_not_turn_an_unsynced_path_into_an_import(self):
        self.verify_copies()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, abandoned = self.start_cleanup(pool)
            self.bridge.cancel(abandoned['operation_id'], 'Panel closed')
            with self.assertRaisesRegex(ValueError, 'Premiere'):
                result.result(timeout=3)
            self.assertEqual(_sha(self.copy), self.digest)
            result, retry = self.start_cleanup(pool)
            self.assertNotEqual(abandoned['operation_id'], retry['operation_id'])
            self.bridge.acknowledge(self.receipt(retry, imported=False))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertEqual(_sha(self.keeper), self.digest)
        self.assertFalse(self.copy.exists())

    def add_third_copy(self):
        self.saved_before_verification()
        third = self.project / '20261211/Card C/shot.mp4'
        third.parent.mkdir()
        third.write_bytes(self.keeper.read_bytes())
        self.records[str(third.relative_to(self.project))] = dict(
            self.records[str(self.copy.relative_to(self.project))], asset_id='third', stat=_stat(third))
        self.publish()
        return third

    def test_unchecked_sibling_never_sent_for_relink_or_removal(self):
        third = self.add_third_copy()
        before = _stat(third)
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            self.assertEqual([a['asset_id'] for a in op['assets']], ['second'])
            self.bridge.acknowledge(self.receipt(op))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertFalse(self.copy.exists())
        self.assertEqual(_stat(third), before)
        self.assertEqual(_sha(third), self.digest)
        self.assertEqual(_sha(self.keeper), self.digest)

    def test_mixed_batch_requires_only_the_previously_imported_alias(self):
        third = self.add_third_copy()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool, extra={'third': str(third)})
            receipt = self.receipt(op)
            readback = receipt['readback']
            readback['aliases'] = [a for a in readback['assets'] if a['asset_id'] == 'third']
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(receipt)
            self.assertEqual(_sha(self.copy), self.digest)
            self.assertEqual(_sha(third), self.digest)
            readback['aliases'] = [a for a in readback['assets'] if a['asset_id'] == 'second']
            self.bridge.acknowledge(receipt)
            self.assertEqual(result.result(timeout=3), 2)
        self.assertEqual(_sha(self.keeper), self.digest)
        self.assertFalse(self.copy.exists())
        self.assertFalse(third.exists())

    def test_legacy_analysis_duration_only_in_catalog(self):
        self.saved_before_verification()
        for record in self.records.values():
            del record['duration']
            record['status'] = 'ready'
        atomic_json(self.notes / '.objects' / self.digest / 'test' / 'result.json', dict(duration=12))
        self.publish()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            self.bridge.acknowledge(self.receipt(op))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertFalse(self.copy.exists())
        self.assertEqual(_sha(self.keeper), self.digest)

    def test_worker_republishes_pending_request_after_queue_publish_fails(self):
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        request = self.bridge.exchange / 'request.json'
        self.bridge.acknowledge(self.receipt(json.loads(request.read_text())))
        worker.tick()
        self.verify_copies()
        with patch.object(self.bridge, 'publish', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.bridge.queue_snapshot()
        pending, = self.bridge.status()['pending']
        self.assertIsNone(json.loads(request.read_text()))
        worker.tick()
        published = json.loads(request.read_text())
        self.assertIsNotNone(published, 'Committed operation missing from request.json')
        self.assertEqual(published['operation_id'], pending['operation_id'])
        # Both paths were already sent. Keep them synced until Premiere saves the relink.
        self.assertCountEqual([a['path'] for a in published['assets']], [str(self.keeper), str(self.copy)])
        self.assertEqual(self.bridge.status()['pending'], [pending])

    def test_worker_clears_stale_request_after_save_publish_fails(self):
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        request = self.bridge.exchange / 'request.json'
        status = self.bridge.exchange / 'status.json'
        op = json.loads(request.read_text())
        # A separate HTTP handler commits the save, then loses the disk write.
        # No change to the catalog or receipt file will wake the idle worker.
        with patch.object(self.bridge, 'publish', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.bridge.acknowledge(self.receipt(op))
        self.assertEqual(self.bridge.operation_status(op['operation_id'])['status'], 'saved')
        self.assertEqual(json.loads(request.read_text()), op)
        self.assertEqual(json.loads(status.read_text())['state'], 'queued')
        worker.tick()
        self.assertIsNone(json.loads(request.read_text()))
        self.assertEqual(json.loads(status.read_text())['state'], 'saved')
        self.assertEqual(self.bridge.status()['desired_revision'], op['revision'])

    def test_only_saved_complete_relink_permits_cleanup(self):
        self.saved_before_verification()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            legacy = self.receipt(op)
            del legacy['readback']['aliases']
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(legacy)
            for invalid in (dict(aliases=[]),
                            dict(aliases=[dict(asset_id='first', path=str(self.keeper))]),
                            dict(aliases=[dict(asset_id='second', path=str(self.copy))]),
                            dict(remaining_paths=[str(self.copy)]), dict(relinked=False),
                            dict(assets=[]), dict(project_guid=''), dict(project_guid='other-project')):
                with self.subTest(invalid=invalid):
                    receipt = self.receipt(op)
                    receipt['readback'].update(invalid)
                    with self.assertRaises(ValueError):
                        self.bridge.acknowledge(receipt)
                    self.assertEqual(_sha(self.copy), self.digest)
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(dict(self.receipt(op), status='applied'))
            self.bridge.acknowledge(self.receipt(op))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertFalse(self.copy.exists())
        self.assertEqual(_sha(self.keeper), self.digest)
        self.assertEqual(dup.review(self.project)['groups'], [])
        reopened = PremiereBridge(self.project)
        following = reopened.queue_snapshot()
        asset, = following['assets']
        self.assertEqual(asset['path'], str(self.keeper))
        self.assertEqual(asset['native_aliases'],[dict(asset_id='second',relative_path='20261211/Card B/shot.mp4')])
        self.bridge.acknowledge(self.receipt(following))
        command = self.bridge.queue_command('reveal',[dict(asset_id='second',start=1,end=2)])
        self.assertEqual(command['command']['ranges'][0]['asset_id'],'first')
        self.assertEqual([n['text'] for n in asset['notes']], ['Keep the wide shot'])
        self.assertEqual([t['name'] for t in asset['tags']], ['Station'])

    def test_keeper_replaced_while_premiere_saving_preserves_copy(self):
        self.saved_before_verification()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            self.keeper.write_bytes(b'different footage')
            self.bridge.acknowledge(self.receipt(op))
            try:
                self.assertEqual(result.result(timeout=3), 0)
            except (ValueError, RuntimeError):
                pass  # Rejecting a stale plan is also safe.
        self.assertEqual(_sha(self.copy), self.digest)
        self.assertEqual(self.keeper.read_bytes(), b'different footage')

    def test_interruption_after_unlink_rebuilds_inventory_without_reimport(self):
        self.saved_before_verification()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, op = self.start_cleanup(pool)
            with patch.object(dup, '_catalog', side_effect=OSError('disk full')):
                self.bridge.acknowledge(self.receipt(op))
                with self.assertRaisesRegex(OSError, 'disk full'):
                    result.result(timeout=3)
        self.assertFalse(self.copy.exists())
        with _lock(self.notes):
            dup.recover_locked(self.project)
            dup.recover_locked(self.project)
        self.assertEqual(_sha(self.keeper), self.digest)
        following = PremiereBridge(self.project).queue_snapshot()
        self.assertEqual([a['path'] for a in following['assets']], [str(self.keeper)])

    def test_late_save_after_timeout_cannot_authorize_next_attempt(self):
        self.saved_before_verification()
        with ThreadPoolExecutor(max_workers=1) as pool:
            result, late = self.start_cleanup(pool)
            with self.assertRaisesRegex(ValueError, 'Premiere'):
                result.result(timeout=3)
            self.assertEqual(self.bridge.operation_status(late['operation_id'])['status'], 'cancelled')
            result, fresh = self.start_cleanup(pool)
            self.assertNotEqual(fresh['operation_id'], late['operation_id'])
            self.bridge.acknowledge(self.receipt(late))
            self.assertEqual(self.bridge.operation_status(fresh['operation_id'])['status'], 'queued')
            self.assertEqual(_sha(self.copy), self.digest)
            self.bridge.acknowledge(self.receipt(fresh))
            self.assertEqual(result.result(timeout=3), 1)
        self.assertEqual(_sha(self.keeper), self.digest)
        self.assertFalse(self.copy.exists())
