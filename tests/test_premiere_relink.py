"""Exercise the real cleanup and bridge journals with a simulated Premiere panel."""
import json
from pathlib import Path
import tempfile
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

    def delete(self, *ids):
        plan = dup.review(self.project)
        return dup.change(self.project, dict(action='delete_selected', selected=list(ids or ['second']),
                                             project='shoot', plan=plan['plan']))

    def assert_redirect(self, op):
        first = next(a for a in op['assets'] if a['asset_id']=='first')
        self.assertEqual(first['path'], str(self.keeper))
        self.assertEqual(first['native_aliases'], [
            dict(asset_id='second', relative_path='20261211/Card B/shot.mp4', redirect=True)])
        self.assertNotIn(str(self.copy), [a['path'] for a in op['assets']])
        self.assertEqual([n['text'] for n in first['notes']], ['Keep the wide shot'])
        self.assertEqual([t['name'] for t in first['tags']], ['Station'])
        self.assertEqual(_sha(self.keeper), self.digest)
        self.assertFalse(self.copy.exists())

    def test_pending_before_verification_replaced_offline_and_late_receipt_preserved(self):
        original = self.bridge.queue_snapshot()
        self.verify_copies()
        self.assertEqual(self.delete(), 1)
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        op = json.loads((self.bridge.exchange/'request.json').read_text())['redirect_request']
        self.assert_redirect(op)
        self.assertNotEqual(op['operation_id'], original['operation_id'])
        self.assertEqual(self.bridge.operation_status(original['operation_id'])['status'], 'cancelled')
        self.bridge.acknowledge(self.receipt(original))
        self.assertEqual(self.bridge.status()['saved_revision'], 0)
        self.assertEqual(len(self.bridge.receipt_history(original['operation_id'])), 1)
        self.bridge.acknowledge(self.receipt(op))
        worker.tick()
        self.assertEqual(self.bridge.status()['pending'], [])

    def test_catalog_read_before_cleanup_commit_cannot_hide_removed_master(self):
        original = self.bridge.queue_snapshot()
        self.verify_copies()
        stale = self.bridge.catalog()
        self.assertEqual(self.delete(), 1)
        with patch.object(self.bridge, 'catalog', return_value=stale):
            self.assertEqual(self.bridge.operation_status(original['operation_id'])['status'], 'cancelled')
        self.assert_redirect(self.bridge.queue_snapshot())

    def check_stale_refresh(self, state):
        original = self.bridge.queue_snapshot()
        self.bridge.acknowledge(dict(self.receipt(original), status=state))
        self.verify_copies()
        self.assertEqual(self.delete(),1)
        with patch('ditnotes.premiere_bridge.atomic_json',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                PremiereJournalWorker(self.project).tick()
        PremiereJournalWorker(self.project).tick()
        fresh = json.loads((self.bridge.exchange/'request.json').read_text())['redirect_request']
        self.assert_redirect(fresh)
        self.assertEqual(len(self.bridge.receipt_history(original['operation_id'])),1)

    def test_stale_error_after_exchange_failure(self):
        self.check_stale_refresh('error')

    def test_stale_conflict_after_exchange_failure(self):
        self.check_stale_refresh('conflict')

    def test_stale_applied_after_exchange_failure(self):
        self.check_stale_refresh('applied')

    def test_dependent_command_does_not_block_new_master_after_cleanup(self):
        self.publish()
        first = self.bridge.queue_snapshot()
        self.bridge.acknowledge(self.receipt(first))
        new = self.project / 'new.mp4'
        new.write_bytes(b'new footage')
        self.records[new.name] = dict(asset_id='new', status='pending', stat=_stat(new),
                                      duration=12, sha256=None, aliases=[],profile_id='test')
        self.publish()
        self.bridge.queue_snapshot()
        command = self.bridge.queue_command('reveal', [dict(asset_id='new',start=0,end=1)])
        for r in self.records.values():
            if r['asset_id']!='new':
                r['sha256']=self.digest
        self.publish()
        self.assertEqual(self.delete(),1)
        next_command = self.bridge.queue_command('reveal',[dict(asset_id='second',start=1,end=2)])
        self.assertEqual(next_command['command']['ranges'][0]['asset_id'],'first')
        self.assertEqual(self.bridge.operation_status(command['operation_id'])['status'],'cancelled')
        request = self.bridge.next_operation(self.pair['token'],self.pair['native_project_path'])
        self.assertNotIn('command',request['redirect_request'])
        self.assert_redirect(request['redirect_request'])
        self.assertEqual({a['asset_id'] for a in request['redirect_request']['assets']},{'first','new'})

    def test_verified_recopy_never_imported(self):
        self.verify_copies()
        original = self.bridge.queue_snapshot()
        self.assertEqual([a['path'] for a in original['assets']], [str(self.keeper)])
        self.bridge.acknowledge(self.receipt(original))
        self.assertEqual(self.delete(),1)
        op = self.bridge.queue_snapshot()
        self.assert_redirect(op)
        self.bridge.acknowledge(self.receipt(op))
        self.assertEqual(self.bridge.queue_snapshot()['operation_id'], op['operation_id'])
        command = self.bridge.queue_command('reveal',[dict(asset_id='second', start=1,end=2)])
        self.assertEqual(command['command']['ranges'][0]['asset_id'], 'first')

    def test_command_selecting_retired_master_cancelled_but_unrelated_command_stays(self):
        original = self.bridge.queue_snapshot()
        self.bridge.acknowledge(self.receipt(original))
        affected = self.bridge.queue_command('selects', [dict(asset_id='second', start=1,end=2)])
        other = self.bridge.queue_command('reveal', [dict(asset_id='first',start=0,end=1)])
        self.verify_copies()
        self.assertEqual(self.delete(),1)
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.assertEqual(self.bridge.operation_status(affected['operation_id'])['status'],'cancelled')
        self.assertEqual(self.bridge.status()['pending'][0]['operation_id'],other['operation_id'])
        self.bridge.acknowledge(self.receipt(other))
        worker.tick()
        self.assert_redirect(json.loads((self.bridge.exchange/'request.json').read_text())['redirect_request'])

    def test_unchecked_sibling_never_sent_for_relink_or_removal(self):
        self.saved_before_verification()
        third = self.project / '20261211/Card C/shot.mp4'
        third.parent.mkdir()
        third.write_bytes(self.keeper.read_bytes())
        self.records[str(third.relative_to(self.project))] = dict(
            self.records[str(self.copy.relative_to(self.project))], asset_id='third', stat=_stat(third))
        self.publish()
        before = _stat(third)
        self.assertEqual(self.delete(),1)
        self.assert_redirect(self.bridge.queue_snapshot())
        self.assertEqual(_stat(third), before)
        self.assertEqual(_sha(third), self.digest)

    def test_legacy_analysis_duration_only_in_catalog(self):
        self.saved_before_verification()
        for record in self.records.values():
            del record['duration']
            record['status'] = 'ready'
        atomic_json(self.notes / '.objects' / self.digest / 'test' / 'result.json', dict(duration=12))
        self.publish()
        self.assertEqual(self.delete(),1)
        self.assert_redirect(self.bridge.queue_snapshot())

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

    def test_legacy_relink_receipts_still_require_correct_master_and_guid(self):
        self.saved_before_verification()
        self.bridge.queue_relink([dict(asset_id='second',keeper_id='first',sha256=self.digest,
                                      path=str(self.keeper),old_path=str(self.copy),duration=12)])
        op = self.bridge.next_operation(self.pair['token'],self.pair['native_project_path'])
        for invalid in (dict(aliases=[]),dict(aliases=[dict(asset_id='first', path=str(self.keeper))]),
                        dict(aliases=[dict(asset_id='second', path=str(self.copy))]),
                        dict(remaining_paths=[str(self.copy)]), dict(relinked=False),
                        dict(assets=[]), dict(project_guid=''), dict(project_guid='other-project')):
            with self.subTest(invalid=invalid):
                receipt = self.receipt(op)
                receipt['readback'].update(invalid)
                with self.assertRaises(ValueError):
                    self.bridge.acknowledge(receipt)
        self.bridge.acknowledge(self.receipt(op))
        self.assertEqual(self.delete(),1)
        self.assert_redirect(self.bridge.queue_snapshot())

    def test_interruption_after_unlink_rebuilds_inventory_without_reimport(self):
        self.saved_before_verification()
        with patch.object(dup, '_catalog', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.delete()
        self.assertFalse(self.copy.exists())
        with _lock(self.notes):
            dup.recover_locked(self.project)
            dup.recover_locked(self.project)
        self.assert_redirect(PremiereBridge(self.project).queue_snapshot())
