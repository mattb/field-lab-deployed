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
