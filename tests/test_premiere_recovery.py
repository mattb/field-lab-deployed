"""Recovery of historical pre-write pairing failures on a disposable library."""
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from ditnotes.premiere_bridge import PremiereBridge, PremiereJournalWorker
from ditnotes.project_store import ProjectStore
from tests import test_premiere_bridge as bridge_fixture
from tests import test_premiere_http as http_fixture

OLD_FAILURE = ('Error: The paired project was replaced by a different Premiere project\n'
               '    at Object.apply (native.js:136:300)\n    at async sync (main.js:94:28)')


def packet(op, **fields):
    return {key: op[key] for key in ('protocol', 'operation_id', 'project_id',
                                     'desired_hash', 'native_project_path')} | fields


def saved(op, guid='original'):
    return packet(op, status='saved', readback={
        'native_project_guid': guid,
        'assets': [{'asset_id': a['asset_id'], 'path': a['path']} for a in op['assets']]})


def failed(op, **fields):
    return packet(op, status='error', receipt_id='old-1', plugin_build={'plugin_version': '0.1.8'},
                  message=OLD_FAILURE) | fields


class IdentityRecovery(unittest.TestCase):
    setUp = bridge_fixture.BridgeTests.setUp
    tearDown = bridge_fixture.BridgeTests.tearDown
    write_catalog = bridge_fixture.BridgeTests.write_catalog

    def snapshot(self, label):
        with ProjectStore(self.notes/'project.sqlite3', project_id='synthetic') as store:
            store.add_annotation('sha', label)
        return self.bridge.queue_snapshot()

    def stuck(self):
        for n in (1, 2):
            self.bridge.acknowledge(saved(self.snapshot(str(n))))
        op = self.snapshot('Preserve this pending note')
        # Simulate the alpha.18 bridge already having consumed the old receipt.
        with patch.object(self.bridge, '_recover_identity'):
            self.bridge.acknowledge(failed(op))
        (self.bridge.exchange/'receipt.json').write_text(json.dumps(failed(op)))
        self.assertIsNone(self.request())
        return op

    def request(self):
        return json.loads((self.bridge.exchange/'request.json').read_text())

    def poll(self):
        return self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])

    def test_restart_republishes_only_revision_three_and_preserves_history(self):
        op = self.stuck()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        request = self.request()
        self.assertEqual(request, self.poll())
        self.assertEqual(request['identity_request'], op)
        self.assertNotEqual(request['native_project_path'], op['native_project_path'])
        status = worker.bridge.status()
        self.assertEqual((status['state'], status['saved_revision'], status['applied_revision'],
                          status['desired_revision']), ('queued', 2, 2, 3))
        # A slow legacy panel may deliver another failure with a fresh receipt ID.
        worker.bridge.acknowledge(failed(op, receipt_id='old-2'))
        worker.bridge.reconcile()
        self.assertEqual(self.request(), request)
        success = saved(op, 'recovered')
        success['identity'] = {'outcome': 'matched'}
        (self.bridge.exchange/'receipt.json').write_text(json.dumps(success))
        worker.tick()
        self.assertIsNone(self.request())
        self.assertEqual(worker.bridge.status()['saved_revision'], 3)
        self.assertEqual(worker.bridge.status()['last_receipt']['identity'], success['identity'])
        self.assertEqual([r['receipt'] for r in worker.bridge.receipt_history(op['operation_id'])],
                         [failed(op), failed(op, receipt_id='old-2'), success])
        self.assertEqual(self.snapshot('Fourth')['base_readback']['native_project_guid'], 'recovered')

    def test_recovery_interruption_commit_before_exchange_and_new_failure(self):
        op = self.stuck()
        with patch('ditnotes.premiere_bridge.atomic_json', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.bridge.publish()
        restarted = PremiereBridge(self.project)
        restarted.reconcile()
        self.assertEqual(self.request()['identity_request'], op)
        restarted.acknowledge(failed(op, receipt_id='new', identity={'outcome':'different'}))
        for _ in range(3):
            self.assertEqual(restarted.reconcile()['state'], 'error')
            self.assertIsNone(self.poll())
            self.assertIsNone(self.request())
        with restarted._store() as store:
            self.assertEqual(store.db.execute(
                "SELECT count(*) FROM premiere_bridge_events WHERE event_type='identity_retry'").fetchone()[0], 1)

    def test_only_prewrite_snapshot_identity_errors_are_eligible(self):
        op = self.snapshot('First')
        self.bridge.acknowledge(failed(op))
        self.assertIsNone(self.poll())
        self.bridge.retry(op['operation_id'])
        self.bridge.acknowledge(saved(op))
        next_op = self.snapshot('Second')
        for fields in (dict(status='conflict'), dict(message='Other failure'), dict(readback={'assets': []}),
                       dict(message=OLD_FAILURE.splitlines()[0] + ' elsewhere'), dict(identity={'outcome':'different'})):
            self.bridge.acknowledge(failed(next_op, **fields))
            self.assertIsNone(self.poll())
            self.assertIsNone(self.request())
            self.bridge.retry(next_op['operation_id'])
        self.bridge.acknowledge(saved(next_op))
        command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1',start=0,end=1)])
        self.bridge.acknowledge(failed(command))
        self.assertIsNone(self.poll())
        self.assertIsNone(self.request())

    def test_unchanged_catalog_refresh_after_command_or_relink_mismatch(self):
        first = self.snapshot('First')
        self.bridge.acknowledge(saved(first))
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        for kind in ('reveal', 'relink'):
            with self.subTest(kind=kind):
                if kind == 'relink':
                    self.bridge.queue_relink([dict(asset_id='copy', old_path='/copy', path='/original')])
                else:
                    self.bridge.queue_command(kind, [dict(asset_id='asset-1',start=0,end=1)])
                op = self.poll()
                self.bridge.acknowledge(failed(op, identity={'decision':'mismatch','path_matches':True},
                                               message='Check the project.'))
                self.assertEqual(self.bridge.operation_status(op['operation_id'])['status'], 'cancelled')
                worker.tick()
                refresh = self.poll()
                self.assertEqual(refresh['desired_hash'], first['desired_hash'])
                self.assertEqual(refresh['revision'], op['revision']+1)
                self.assertNotIn('relink', refresh)
                self.assertNotIn('command', refresh)
                self.bridge.acknowledge(saved(refresh,'recovered'))
                worker.tick()
                self.assertIsNone(self.poll())

    def test_prequeued_command_uses_identity_of_just_recovered_snapshot(self):
        op = self.stuck()
        command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1',start=0,end=1)])
        self.assertEqual(command['base_readback']['native_project_guid'], 'original')
        self.bridge.acknowledge(saved(op, 'recovered'))
        self.assertEqual(self.poll(), command | {'base_readback': saved(op, 'recovered')['readback']})
        self.assertEqual(self.request(), self.poll())

    def test_command_receipt_does_not_displace_full_snapshot(self):
        first = self.snapshot('First')
        self.bridge.acknowledge(saved(first))
        command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1',start=0,end=1)])
        self.bridge.acknowledge(saved(command, 'other'))
        next_op = self.snapshot('Second')
        self.assertEqual(next_op['base_readback'], saved(first)['readback'])
        # An older queued request could have the sparse command baseline.
        with self.bridge._store() as store, store._transaction():
            store.db.execute("""UPDATE premiere_bridge_operations SET payload=
                json_set(payload, '$.base_readback', json(?)) WHERE operation_id=?""",
                (json.dumps(saved(command,'other')['readback']), next_op['operation_id']))
        self.bridge.acknowledge(failed(next_op))
        self.assertEqual(self.poll()['identity_request'], next_op)

    def add_second_clip(self):
        (self.project/'second.mp4').write_bytes(b'other fixture')
        self.cat['assets'].append(dict(id='second', relative_path='second.mp4', duration=10, kind='video'))
        self.write_catalog()

    def test_partial_save_after_legacy_identity_error_survives_restart_and_compaction(self):
        self.add_second_clip()
        op = self.stuck()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.assertEqual(self.poll()['identity_request'], op)
        receipt = saved(op, 'recovered')
        kept = receipt['readback']['assets'].pop()
        kept['large'] = 'x' * 270000
        skips = [dict(asset_id='asset-1', reason='edited')]
        receipt['readback'].update(assets=[kept], skipped_assets=skips)
        (self.bridge.exchange/'receipt.json').write_text(json.dumps(receipt))
        worker.tick()
        self.assertIsNone(self.poll())
        state = PremiereBridge(self.project).status()
        self.assertEqual(state['saved_revision'], 3)
        self.assertEqual(state['snapshot_summary']['clips'], 1)
        self.assertEqual(state['snapshot_summary']['tag_bins'], 0)
        self.assertEqual(state['snapshot_summary']['skipped_assets'], [dict(skips[0], name='clip.mp4')])
        self.assertEqual(state['last_receipt']['readback']['skipped_assets'], skips)
        self.assertNotIn('assets', state['last_receipt']['readback'])
        worker.tick()
        self.assertIsNone(self.request())
        retry = self.bridge.queue_snapshot(retry_skipped=True)
        self.assertEqual(retry['revision'], 4)
        self.assertEqual(retry['desired_hash'], op['desired_hash'])
        self.assertEqual(retry['base_readback']['skipped_assets'], skips)
        self.assertEqual(retry['base_readback']['native_project_guid'], 'recovered')
        self.assertNotIn('large', retry['base_readback']['assets'][0])
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True), retry)
        self.bridge.acknowledge(saved(retry,'recovered'))
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['revision'], 4)
        self.assertNotIn('skipped_assets', self.bridge.status()['snapshot_summary'])

    def test_invalid_exceptions_cannot_mask_unverified_saves(self):
        self.add_second_clip()
        op = self.snapshot('First')
        skipped = dict(asset_id='second', reason='path')
        receipt = saved(op)
        first, second = receipt['readback']['assets']
        for changes in (
                dict(skipped_assets=[skipped, skipped]), dict(skipped_assets='second'),
                dict(skipped_assets=[dict(skipped, asset_id='other')]), dict(skipped_assets=[dict(skipped, reason='?')]),
                dict(skipped_assets=[dict(skipped, asset_id='asset-1')]), dict(native_project_guid=''),
                dict(assets=[]), dict(assets=[], skipped_assets=[skipped, dict(skipped, asset_id='asset-1')]),
                dict(skipped_aliases=[skipped]), dict(assets=[dict(first, path='/difference')]),
                dict(assets=[first, second])):
            receipt['readback'] = dict(assets=[first], skipped_assets=[skipped], native_project_guid='guid') | changes
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['saved_revision'], 0)
        receipt['readback'] = dict(assets=[first], skipped_assets=[skipped], native_project_guid='guid')
        applied = self.bridge.acknowledge(receipt | dict(status='applied'))
        self.assertEqual((applied['applied_revision'], applied['saved_revision']), (1, 0))
        self.assertIsNone(applied['snapshot_summary'])
        self.bridge.acknowledge(receipt)
        command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1', start=0, end=1)])
        response = saved(command)
        response['readback']['skipped_assets'] = [skipped]
        with self.assertRaises(ValueError):
            self.bridge.acknowledge(response)

    def test_alias_exceptions_do_not_replace_or_discount_primary_clips(self):
        with self.bridge._store() as store, store._transaction():
            store.db.execute("INSERT INTO premiere_aliases VALUES('old','sha','archive/copy.mp4')")
        op = self.snapshot('Alias')
        receipt = saved(op)
        skipped = dict(asset_id='old', reason='alias')
        receipt['readback']['skipped_aliases'] = [skipped]
        state = self.bridge.acknowledge(receipt)
        self.assertEqual(state['snapshot_summary']['clips'], 1)
        self.assertEqual(state['snapshot_summary']['skipped_aliases'], [dict(skipped, name='archive/copy.mp4')])
        self.assertEqual(self.bridge.queue_snapshot()['revision'], 1)
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['revision'], 2)

    def test_source_deferred_take_is_retried_with_repaired_clips(self):
        (self.project/'mic.wav').write_bytes(b'audio fixture')
        self.cat['assets'][0].update(synced_audio=[dict(asset_id='mic', start=0, end=10, offset_seconds=0)])
        self.cat['assets'].append(dict(id='mic', relative_path='mic.wav', duration=10, kind='audio'))
        self.write_catalog()
        op = self.snapshot('First')
        receipt = saved(op)
        receipt['readback']['assets'].pop()
        key = op['synced_takes'][0]['id']
        receipt['readback'].update(skipped_assets=[dict(asset_id='mic', reason='missing')],
                                   synced_takes=[], deferred_takes=[dict(id=key, reason='review')])
        state = self.bridge.acknowledge(receipt)
        self.assertEqual(state['deferred_takes'][0]['reason'], 'source')
        self.assertEqual(self.bridge.queue_snapshot()['revision'], 1)
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['synced_takes'], op['synced_takes'])

    def test_unchanged_advances_queue_and_retains_saved_project_evidence(self):
        self.bridge.acknowledge(saved(self.snapshot('First')))
        pending = self.snapshot('Hold')
        self.add_second_clip()
        queued = self.snapshot('New card')
        result = packet(pending, status='unchanged', readback=dict(native_project_guid='new',
                        assets=[], skipped_assets=[dict(asset_id='asset-1', reason='edited')]))
        state = self.bridge.acknowledge(result)
        self.assertEqual([item['revision'] for item in state['pending']], [3])
        self.assertEqual(state['saved_revision'], 1)
        self.assertTrue(state['snapshot_summary']['unchanged'])
        self.assertEqual(state['snapshot_summary']['skipped_assets'][0]['name'], 'clip.mp4')
        self.assertEqual(self.request()['operation_id'], queued['operation_id'])
        self.assertEqual(self.request()['base_readback']['native_project_guid'], 'original')
        self.assertEqual(self.request()['base_readback']['assets'], saved(pending)['readback']['assets'])
        self.bridge.acknowledge(saved(queued))
        self.assertEqual(self.bridge.acknowledge(result)['saved_revision'], 3)
        self.assertFalse(self.bridge.status()['snapshot_summary'].get('unchanged'))

    def test_first_import_checkpoint_and_next_ingest(self):
        self.cat['inventory_revision'] = 1
        self.write_catalog()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        pending = self.request()
        result = packet(pending, status='unchanged', readback=dict(native_project_guid='new',
                        assets=[], imported_assets=['asset-1'],
                        skipped_assets=[dict(asset_id='asset-1', reason='metadata')]))
        (self.bridge.exchange/'receipt.json').write_text(json.dumps(result))
        worker.tick()
        self.assertIsNone(self.request())
        state = self.bridge.status()
        self.assertEqual(state['state'], 'unchanged')
        self.assertEqual((state['saved_revision'], state['pending']), (0, []))
        self.assertIsNone(state['snapshot_summary']['saved_at'])
        self.assertGreater(state['snapshot_summary']['imports_saved_at'], 0)
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.assertIsNone(self.request())
        second = self.bridge.queue_snapshot(retry_skipped=True)
        self.bridge.acknowledge(packet(second, status='unchanged', readback=dict(
            native_project_guid='new', assets=[], skipped_assets=[dict(asset_id='asset-1', reason='metadata')])))
        self.cat['inventory_revision'] += 1
        self.add_second_clip()
        worker.tick()
        request = self.request()
        self.assertEqual(request['base_readback']['imported_assets'], ['asset-1'])
        self.assertEqual(request['revision'], 3)
        self.assertEqual(self.bridge.acknowledge(saved(request))['saved_revision'], 3)

    def test_rejected_import_and_failed_bin_can_retry(self):
        self.add_second_clip()
        op = self.snapshot('Separate cards')
        result = saved(op)
        result['readback']['assets'].pop()
        result['readback'].update(skipped_assets=[dict(asset_id='second',reason='import')],
                                  skipped_bins=[dict(name='Interview')])
        summary = self.bridge.acknowledge(result)['snapshot_summary']
        self.assertEqual((summary['clips'], summary['tag_bins']), (1,1))
        self.assertEqual(summary['skipped_bins'], [dict(name='Interview')])
        self.assertEqual(self.bridge.queue_snapshot()['revision'], 1)
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['revision'], 2)

    def test_offline_master_history_survives_large_receipt_and_restart(self):
        self.add_second_clip()
        self.bridge.acknowledge(saved(self.snapshot('First import')))
        removed = saved(self.snapshot('After editorial removal'))
        self.assertEqual(removed['readback']['assets'].pop()['asset_id'], 'second')
        removed['readback']['skipped_assets'] = [dict(asset_id='second', reason='missing')]
        self.bridge.acknowledge(removed)

        second = self.project / 'second.mp4'
        away = second.rename(self.project / 'away.mp4')
        offline = self.snapshot('Drive away')
        self.assertEqual([a['asset_id'] for a in offline['assets']], ['asset-1'])
        self.assertEqual(offline['base_readback']['skipped_assets'][0]['reason'], 'missing')
        receipt = saved(offline)
        receipt['readback']['assets'][0]['large'] = 'x' * 270000
        receipt['readback']['absent_assets'] = ['second']
        self.bridge.acknowledge(receipt)

        away.rename(second)
        self.bridge = PremiereBridge(self.project)
        reconnect = self.snapshot('Reconnected')
        self.assertEqual(len(reconnect['assets']), 2)
        self.assertNotIn('large', reconnect['base_readback']['assets'][0])
        self.assertEqual(reconnect['base_readback']['absent_assets'], ['second'])

    def test_missing_source_only_defers_that_source(self):
        self.add_second_clip()
        (self.project / 'clip.mp4').unlink()
        op = self.snapshot('Another card')
        self.assertEqual([a['asset_id'] for a in op['assets']], ['second'])
        summary = self.bridge.acknowledge(saved(op))['snapshot_summary']
        self.assertEqual(summary['skipped_assets'], [dict(asset_id='asset-1', name='clip.mp4', reason='offline')])
        (self.project / 'clip.mp4').write_bytes(b'synthetic fixture media')
        self.assertEqual(len(self.bridge.queue_snapshot()['assets']), 2)

    def test_preview_requested_before_new_card_poll_waits_for_import(self):
        self.bridge.acknowledge(saved(self.snapshot('First')))
        self.cat['inventory_revision'] = 2
        self.add_second_clip()
        command = self.bridge.queue_command('reveal', [dict(asset_id='second', start=0, end=1)])
        self.assertNotIn('command', self.request())
        self.bridge.acknowledge(saved(self.request()))
        self.assertEqual(self.request()['operation_id'], command['operation_id'])
        self.bridge.acknowledge(failed(command, message='Error: The native source item is missing or changed\n at test'))
        self.assertEqual(self.bridge.operation_status(command['operation_id'])['status'], 'cancelled')
        PremiereJournalWorker(self.project).tick()
        self.assertNotIn('command', self.request())

    def test_old_identity_retry_does_not_prevent_search_bin_repair(self):
        op = self.stuck()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.bridge.acknowledge(packet(op, status='conflict',
                                      message='Native Search Bin membership needs validation: Wildlife'))
        self.assertEqual(self.request()['identity_request']['operation_id'], op['operation_id'])
        self.assertEqual(self.bridge.acknowledge(saved(op))['saved_revision'], 3)

    def test_legacy_queue_blockers_replay_once_on_restart(self):
        for fields in [dict(message='Error: Import could not be read back: Camera 2.mov\n at test'),
                       dict(status='conflict',message='Native Search Bin membership needs validation: Wildlife'),
                       dict(status='conflict',message='Your Premiere edits are unchanged.'),
                       dict(status='conflict',message='Premiere edits need review'),
                       dict(identity=dict(decision='changed'), message='Return to the paired project and retry sync.'),
                       dict(identity=dict(decision='mismatch',path_matches=True,matched=637,total=789))]:
            with self.subTest(fields=fields):
                op = self.snapshot(str(fields))
                receipt = failed(op, **fields)
                with patch.object(self.bridge, '_recover_identity'):
                    self.bridge.acknowledge(receipt)
                self.assertIsNone(self.request())
                PremiereJournalWorker(self.project).tick()
                self.assertEqual(self.request()['identity_request']['operation_id'], op['operation_id'])
                self.bridge.acknowledge(receipt)
                self.assertEqual(self.request()['identity_request']['operation_id'], op['operation_id'])
                self.bridge.acknowledge(saved(op))
                self.assertIsNone(self.request())

    def test_no_successes_conflict_retains_previous_baseline(self):
        first = self.snapshot('First')
        self.bridge.acknowledge(saved(first))
        later = self.snapshot('Changed note')
        receipt = saved(later, 'recovered')
        receipt['readback'].update(assets=[], skipped_assets=[dict(asset_id='asset-1', reason='edited')])
        state = self.bridge.acknowledge(receipt | dict(status='conflict'))
        self.assertEqual(state['state'], 'conflict')
        self.assertEqual(state['saved_revision'], 1)
        self.bridge.retry(later['operation_id'])
        self.assertEqual(self.poll()['base_readback']['native_project_guid'], 'original')

    def test_import_failure_holds_same_path_only_until_manual_retry(self):
        op = self.snapshot('First')
        self.add_second_clip()
        future = self.snapshot('New card')
        skipped = [dict(asset_id='asset-1', reason='import')]
        self.bridge.acknowledge(packet(op, status='unchanged', readback=dict(
            native_project_guid='original', assets=[], skipped_assets=skipped)))
        self.assertEqual(self.poll()['operation_id'], future['operation_id'])
        self.assertEqual(self.request()['deferred_imports'], ['asset-1'])
        for n in range(3):
            op = self.poll()
            self.assertEqual(op['deferred_imports'], ['asset-1'])
            result = saved(op)
            result['readback']['assets'] = [a for a in result['readback']['assets'] if a['asset_id']=='second']
            result['readback']['skipped_assets'] = skipped
            summary = self.bridge.acknowledge(result)['snapshot_summary']
            self.assertEqual(summary['clips'], 1)
            self.assertEqual(summary['skipped_assets'], [dict(skipped[0], name='clip.mp4')])
            if n < 2:
                self.snapshot('Edit '+str(n))
        self.bridge.queue_snapshot(retry_skipped=True)
        retry = self.poll()
        self.assertNotIn('deferred_imports', retry)
        self.assertEqual(retry['desired_hash'], op['desired_hash'])
        self.bridge.acknowledge(saved(retry))
        self.snapshot('After repair')
        self.assertNotIn('deferred_imports', self.poll())

    def test_restart_defers_repeated_all_import_failures_until_update(self):
        first = self.snapshot('First')
        def reject(op):
            return packet(op, status='unchanged', readback=dict(native_project_guid='original',
                assets=[], skipped_assets=[dict(asset_id='asset-1', reason='import')]))
        self.bridge.acknowledge(reject(first))
        for i in range(4):
            self.snapshot('Offline change '+str(i))
            worker = PremiereJournalWorker(self.project)
            worker.tick()
            pending = self.request()
            self.assertEqual(pending['deferred_imports'], ['asset-1'])
            worker.bridge.acknowledge(reject(pending))
            worker.tick()
            self.assertIsNone(self.request())
        self.bridge.queue_snapshot(retry_skipped=True)
        self.assertNotIn('deferred_imports', self.request())
        self.bridge.acknowledge(saved(self.request()))
        self.assertEqual(self.bridge.status()['snapshot_summary']['clips'], 1)

    def test_renamed_import_is_eligible_again(self):
        op = self.snapshot('First')
        self.bridge.acknowledge(packet(op, status='unchanged', readback=dict(
            native_project_guid='original', assets=[], skipped_assets=[dict(asset_id='asset-1', reason='import')])))
        (self.project/'clip.mp4').rename(self.project/'new.mp4')
        self.cat['assets'][0]['relative_path'] = 'new.mp4'
        self.write_catalog()
        self.snapshot('Renamed')
        self.assertNotIn('deferred_imports', self.poll())

    def test_source_navigation_completes_without_reporting_a_project_save(self):
        state = self.bridge.acknowledge(saved(self.snapshot('First')))
        last_save = state['last_saved_at']
        for mode in ('source','source','preview_sequence','source'):
            command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1', start=0, end=1)])
            receipt = saved(command)
            receipt['readback']['navigation'] = dict(mode=mode)
            result = self.bridge.acknowledge(receipt)
            self.assertEqual(result['pending'], [])
            self.assertEqual(self.bridge.operation_status(command['operation_id'])['status'], 'saved')
            if mode == 'preview_sequence':
                self.assertGreater(result['last_saved_at'], last_save)
                last_save = result['last_saved_at']
            self.assertEqual(result['last_saved_at'], last_save)
            self.assertEqual(PremiereBridge(self.project).status()['last_saved_at'], last_save)

    def test_restart_releases_old_preview_failure_but_keeps_failed_selects(self):
        self.bridge.acknowledge(saved(self.snapshot('First')))
        for kind, expected in [('reveal','cancelled'), ('selects','error')]:
            command = self.bridge.queue_command(kind, [dict(asset_id='asset-1', start=0, end=1)])
            with patch.object(self.bridge, '_recover_identity'):
                self.bridge.acknowledge(failed(command, message='Source monitor error'))
            self.assertEqual(self.bridge.status()['state'], 'error')
            PremiereJournalWorker(self.project).tick()
            self.assertEqual(self.bridge.operation_status(command['operation_id'])['status'], expected)

    def test_failed_preview_clears_once_and_next_edit_can_sync(self):
        self.bridge.acknowledge(saved(self.snapshot('First')))
        command = self.bridge.queue_command('reveal', [dict(asset_id='asset-1', start=0, end=1)])
        edit = self.snapshot('Edit during preview')
        error = failed(command, message='Source monitor error', preview={'stage':'open'})
        state = self.bridge.acknowledge(error)
        self.assertEqual(state['cancel_event']['code'], 'preview_failed')
        self.assertEqual(state['last_receipt']['preview'], error['preview'])
        result = self.bridge.operation_status(command['operation_id'])
        self.assertEqual(result['status'], 'cancelled')
        self.assertIn('Open preview in Premiere', result['message'])
        self.assertEqual(self.request()['operation_id'], edit['operation_id'])
        self.bridge.acknowledge(saved(edit))
        self.bridge.acknowledge(error)
        self.assertIsNone(self.poll())

    def test_held_clip_does_not_block_unrelated_commands_or_future_sync(self):
        self.add_second_clip()
        self.bridge.acknowledge(saved(self.snapshot('First')))
        op = self.snapshot('Second')
        bad = [dict(asset_id='second', start=0, end=1)]
        blocked = self.bridge.queue_command('reveal', bad)
        good = self.bridge.queue_command('reveal', [dict(asset_id='asset-1', start=0, end=1)])
        receipt = saved(op)
        receipt['readback']['assets'].pop()
        receipt['readback']['skipped_assets'] = [dict(asset_id='second', reason='path')]
        self.bridge.acknowledge(receipt)
        status = self.bridge.operation_status(blocked['operation_id'])
        self.assertEqual(status['status'], 'cancelled')
        self.assertIn('Update Premiere', status['message'])
        self.assertEqual(self.poll()['operation_id'], good['operation_id'])
        with self.assertRaisesRegex(ValueError, 'Update Premiere'):
            self.bridge.queue_command('reveal', bad)
        self.bridge.acknowledge(saved(good))
        self.assertIsNone(self.poll())
        self.bridge.acknowledge(saved(self.bridge.queue_snapshot(retry_skipped=True)))
        self.bridge.queue_command('reveal', bad)


class HTTPIdentityRecovery(unittest.TestCase):
    setUp = http_fixture.PremiereHTTPTests.setUp
    tearDown = http_fixture.PremiereHTTPTests.tearDown
    request = http_fixture.PremiereHTTPTests.request

    def test_http_recovers_prior_error_before_projecting_fresh_footage(self):
        pairing, _ = http_fixture.PremiereHTTPTests.pair_and_queue(self)
        auth = {'Authorization':'Bearer '+pairing['token']}
        url = '/api/premiere/request?' + urlencode({'native_project_path':self.native})
        code, first = self.request(url, headers=auth)
        self.assertEqual(code, 200)
        self.assertEqual(self.request('/api/premiere/receipt', saved(first), auth)[0], 200)
        with ProjectStore(self.project/'_DIT_NOTES/project.sqlite3', project_id='fixture') as store:
            store.add_annotation('sha', 'New note')
        _, second = self.request(url, headers=auth)
        with patch.object(PremiereBridge, '_recover_identity'):
            self.assertEqual(self.request('/api/premiere/receipt', failed(second), auth)[0], 200)
        with patch.object(PremiereBridge, 'queue_snapshot', side_effect=ValueError('Waiting for duration')):
            code, result = self.request(url, headers=auth)
        self.assertEqual(code, 200)
        self.assertEqual(result['identity_request'], second)
        self.assertEqual(self.request('/api/premiere/receipt', saved(second,'new'), auth)[1]['saved_revision'], 2)

    def test_manual_update_retries_unchanged_partial_save_but_poll_does_not(self):
        path = self.project/'_DIT_NOTES/catalog.json'
        cat = json.loads(path.read_text())
        (self.project/'second.mp4').write_bytes(b'other media')
        cat['assets'].append(dict(id='second', relative_path='second.mp4', duration=10, kind='video'))
        path.write_text(json.dumps(cat))
        pairing, _ = http_fixture.PremiereHTTPTests.pair_and_queue(self)
        auth = {'Authorization':'Bearer '+pairing['token']}
        url = '/api/premiere/request?' + urlencode({'native_project_path':self.native})
        _, op = self.request(url, headers=auth)
        response = saved(op)
        response['readback']['assets'].pop()
        response['readback']['skipped_assets'] = [dict(asset_id='second', reason='offline')]
        self.assertEqual(self.request('/api/premiere/receipt', response, auth)[0], 200)
        self.assertEqual(self.request(url, headers=auth), (200, None))
        self.assertEqual(self.request('/api/premiere/queue', {})[1]['desired_revision'], 2)
        self.assertEqual(self.request(url, headers=auth)[1]['revision'], 2)
