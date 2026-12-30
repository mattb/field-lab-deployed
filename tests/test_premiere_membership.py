"""Upgrade and restart tests for People and Tag repairs in existing projects."""
import json
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from ditnotes.premiere_bridge import PremiereBridge, PremiereJournalWorker, build_snapshot, canonical, digest
from tests import test_premiere_bridge as fixture
from tests.test_premiere_recovery import saved, packet


class MembershipRepairTests(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp
    tearDown = fixture.BridgeTests.tearDown
    write_catalog = fixture.BridgeTests.write_catalog

    def request(self):
        return json.loads((self.bridge.exchange / 'request.json').read_text())

    def test_alpha28_missing_bins_repair_runs_once_with_updated_panel(self):
        # Recreate a saved v5 operation without the new mapping key.
        with self.bridge._store() as store:
            store.assign_clip_person('sha', name='Casey')
            prior = build_snapshot(self.project, self.cat, store)
            prior['native_project_path'] = self.pair['native_project_path']
            self.assertEqual(prior['projection_version'], 5)
            previous_hash = digest(prior)
            prior['base_readback'] = None
            store.db.execute("""INSERT INTO premiere_bridge_operations
                (operation_id,desired_hash,payload,status,created_at,updated_at)
                VALUES('op_first',?,?,'queued',1,1)""", (previous_hash, canonical(prior)))
            store.db.commit()
        old = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertNotIn('search_first', old)
        previous = saved(old)
        previous['readback']['bin_membership'] = {
            'person': dict(expected=1, matched=0, missing=1, unexpected=0, unavailable=0),
            'tag': dict(expected=2, matched=1, missing=1, unexpected=1, unavailable=0)}
        previous['readback']['metadata_issues'] = [
            dict(asset_id='asset-1', step='transcript_read', field='transcript', reason='failed')]
        previous['readback']['assets'][0]['notes'] = ['x' * 270000]
        self.bridge.acknowledge(previous)
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        envelope = self.request()
        repair = envelope['search_refresh_request']
        self.assertEqual(repair['revision'], 2)
        self.assertTrue(repair['search_first'])
        self.assertNotEqual(envelope['native_project_path'], repair['native_project_path'])
        self.assertEqual(repair['assets'], old['assets'])
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']), envelope)
        PremiereJournalWorker(self.project).tick()
        self.assertEqual(self.request(), envelope)
        self.bridge.acknowledge(saved(repair))
        worker.tick()
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())

    def test_alpha32_stale_results_repair_once_even_when_counts_remain_partial(self):
        self.cat['inventory_revision'] = 'unchanged'
        self.write_catalog()
        old = self.bridge.queue_snapshot()
        previous = saved(old)
        counts = {
            'person': dict(expected=186, matched=0, missing=186, unexpected=0, unavailable=0),
            'tag': dict(expected=585, matched=118, missing=467, unexpected=0, unavailable=0)}
        previous['readback'].update(bin_membership=counts, padding='x'*270000)
        # The installed panel can finish a pending operation during the update.
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.assertEqual(self.request(), old)
        (self.bridge.exchange/'receipt.json').write_text(json.dumps(previous))
        worker.tick()
        envelope = self.request()
        repair = envelope['search_refresh_request']
        self.assertEqual(repair['desired_hash'], old['desired_hash'])
        self.assertEqual(repair['revision'], 2)
        self.assertNotEqual(envelope['native_project_path'], repair['native_project_path'])
        self.assertNotIn('retry_imports', repair)
        self.assertEqual(repair['base_readback']['bin_membership'], counts)
        PremiereJournalWorker(self.project).tick()
        self.assertEqual(self.request(), envelope)

        # An unresolved match must not trigger more writes on every launch.
        after = saved(repair)
        totals = dict(attempted=490, refreshed=480, failed=10, tag_before=118, person_before=0)
        after['readback'].update(bin_membership=counts, search_refresh=True, padding='x'*270000,
                                 search_repair=dict(totals, detail='PRIVATE'))
        self.assertEqual(self.bridge.acknowledge(after)['snapshot_summary']['search_repair'], totals)
        worker.tick()
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())
        self.assertEqual(self.bridge.queue_snapshot()['revision'], 2)
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['revision'], 3)

    def test_matching_alpha32_search_results_need_no_new_save(self):
        op = self.bridge.queue_snapshot()
        receipt = saved(op)
        receipt['readback']['bin_membership'] = {
            'tag': dict(expected=585, matched=585, missing=0, unexpected=0, unavailable=0)}
        self.bridge.acknowledge(receipt)
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())

    def test_unexpected_match_refreshes_once_then_allows_a_manual_retry(self):
        op = self.bridge.queue_snapshot()
        receipt = saved(op)
        receipt['readback']['bin_membership'] = {
            'tag': dict(expected=2, matched=2, missing=0, unexpected=1, unavailable=0)}
        self.bridge.acknowledge(receipt)
        PremiereJournalWorker(self.project).tick()
        refresh = self.request()['search_refresh_request']
        self.assertEqual(refresh['revision'], 2)
        after = saved(refresh)
        after['readback'].update(bin_membership=receipt['readback']['bin_membership'], search_refresh=True)
        self.bridge.acknowledge(after)
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())
        retry = self.bridge.queue_snapshot(retry_skipped=True)
        self.assertTrue(retry['retry_imports'])
        self.assertEqual(retry['revision'], 3)
        self.assertEqual(self.request()['search_first_request']['operation_id'], retry['operation_id'])

    @unittest.skipUnless(Path('/System/Volumes/Data/Users').is_dir() and Path.home().is_relative_to('/Users'),
                         'Requires the macOS Data volume')
    def test_data_firmlink_uses_premiere_visible_paths(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            visible = Path(tmp)
            physical = Path('/System/Volumes/Data') / visible.relative_to('/')
            (physical / '_DIT_NOTES').mkdir()
            (visible / 'clip.mp4').write_bytes(b'clip')
            bridge = PremiereBridge(physical, lambda: self.cat)
            pair = bridge.prepare(physical / 'Edit.prproj')
            self.assertEqual(pair['native_project_path'], str(visible / 'Edit.prproj'))
            bridge.prepare(visible / 'Edit.prproj')
            op = bridge.queue_snapshot()
            self.assertEqual(op['project_root'], str(visible))
            self.assertEqual(op['assets'][0]['path'], str(visible / 'clip.mp4'))
            bridge.acknowledge(saved(op))
            with self.assertRaisesRegex(ValueError, 'inside'):
                bridge.prepare(visible.parent / 'Edit.prproj')

    def test_upgrade_existing_216_skips_once_and_preserve_evidence(self):
        self.cat['inventory_revision'] = 'unchanged'
        for i in range(216):
            name = f'camera-{i}.mov'
            (self.project / name).write_bytes(b'synthetic media')
            self.cat['assets'].append(dict(id=f'held-{i}', content_id=f'content-{i}',
                                           name=name, relative_path=name, duration=20, kind='video'))
        self.write_catalog()
        with patch('ditnotes.premiere_bridge.PREMIERE_PROJECTION_VERSION', 3):
            old = self.bridge.queue_snapshot()
            first = saved(old)
            report = first['readback']
            report['assets'] = report['assets'][:2]
            report['imported_assets'] = [a['asset_id'] for a in old['assets'][2:-1]]
            report['skipped_assets'] = [dict(asset_id=a['asset_id'], reason='metadata')
                                        for a in old['assets'][2:]]
            self.bridge.acknowledge(first)
            second = self.bridge.queue_snapshot(retry_skipped=True)
            previous = saved(second)
            previous['readback'].update(assets=previous['readback']['assets'][:1],
                                        skipped_assets=[dict(asset_id=a['asset_id'], reason='metadata')
                                                        for a in second['assets'][1:]])
            previous['readback']['assets'][0]['notes'] = ['x' * 270000]
            self.bridge.acknowledge(previous)

        worker = PremiereJournalWorker(self.project)
        worker.tick()
        repair = self.request()
        self.assertEqual(repair['projection_version'], 5)
        self.assertEqual(repair['revision'], 3)
        self.assertEqual(repair['assets'], old['assets'])
        self.assertEqual(len(repair['base_readback']['skipped_assets']), 216)
        # One earlier confirmed master, 214 imports, one unproven editor clip.
        self.assertEqual(repair['base_readback']['prior_paths'],
                         {a['asset_id']: a['path'] for a in old['assets'][1:-1]})
        worker.tick()
        self.assertEqual(self.request()['operation_id'], repair['operation_id'])
        self.bridge.acknowledge(saved(repair))
        worker.tick()
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())
        self.assertEqual(self.bridge.status()['saved_revision'], 3)

    def test_old_queue_drains_before_repair_without_replacing_operation(self):
        self.cat['inventory_revision'] = 'same'
        self.write_catalog()
        with patch('ditnotes.premiere_bridge.PREMIERE_PROJECTION_VERSION', 3):
            old = self.bridge.queue_snapshot()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        self.assertEqual(self.request(), old)
        report = saved(old)
        report.update(status='unchanged')
        report['readback'].update(assets=[], imported_assets=['asset-1'],
                                  skipped_assets=[dict(asset_id='asset-1', reason='metadata')])
        (self.bridge.exchange / 'receipt.json').write_text(json.dumps(report))
        worker.tick()
        new = self.request()
        self.assertEqual(new['projection_version'], 5)
        self.assertEqual(new['revision'], 2)
        self.assertEqual(new['base_readback']['prior_paths'], {'asset-1': old['assets'][0]['path']})
        self.bridge.acknowledge(saved(new))
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())

    def test_membership_only_reports_partial_and_retries_on_demand(self):
        with self.bridge._store() as store:
            store.assign_clip_person('sha', name='Casey')
        self.cat['assets'][0]['transcript_json'] = fixture.ProductionTranscriptBridgeTests.native_words(self)
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        source = op['assets'][0]
        self.assertTrue(source['transcript_json'] and source['people'] and source['tags'])
        receipt = saved(op)
        report = receipt['readback']
        asset = report['assets'][0]
        asset.update(membership_only=True, reason='edited', tags=source['tags'], people=[])
        with self.assertRaisesRegex(ValueError, 'tags and people'):
            self.bridge.acknowledge(receipt)
        asset.update(people=source['people'], tags=[])
        with self.assertRaisesRegex(ValueError, 'tags and people'):
            self.bridge.acknowledge(receipt)
        asset.update(tags=source['tags'], padding='x' * 270000)
        report['metadata_issues'] = [dict(asset_id='asset-1', step='read', field='notes', reason='edited')]
        issue = dict(id=source['people'][0]['id'], asset_id='asset-1', reason='unavailable')
        report['bin_membership'] = dict(person=dict(expected=1, matched=0, missing=0, unavailable=1,
                                                    unexpected=0, examples=[issue]))
        summary = self.bridge.acknowledge(receipt)['snapshot_summary']
        self.assertEqual(summary['clips'], 1)
        self.assertEqual(summary['membership_only'], [dict(asset_id='asset-1', name='clip.mp4', reason='edited')])
        self.assertEqual(summary['metadata_issues'][0]['name'], 'clip.mp4')
        self.assertEqual(summary['bin_membership']['person']['examples'], [dict(issue, name='clip.mp4', bin_name='Casey')])
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())
        retry = self.bridge.queue_snapshot(retry_skipped=True)
        self.assertEqual(retry['revision'], 2)
        self.assertTrue(retry['base_readback']['assets'][0]['membership_only'])
        with self.assertRaisesRegex(ValueError, 'transcript readback'):
            self.bridge.acknowledge(saved(retry))

    def test_legacy_pre_upgrade_cannot_claim_membership_only(self):
        with patch('ditnotes.premiere_bridge.PREMIERE_PROJECTION_VERSION', 3):
            old = self.bridge.queue_snapshot()
        report = saved(old)
        report['readback']['assets'][0].update(membership_only=True, reason='metadata',
                                               tags=old['assets'][0]['tags'], people=[])
        with self.assertRaisesRegex(ValueError, 'tags and people'):
            self.bridge.acknowledge(report)

    def test_older_panel_rejection_waits_for_updated_panel(self):
        op = self.bridge.queue_snapshot()
        error = packet(op, status='error', message='Error: Unsupported native projection version')
        self.bridge.acknowledge(error)
        retry = self.request()
        self.assertEqual(retry['membership_request']['operation_id'], op['operation_id'])
        self.assertNotEqual(retry['native_project_path'], op['native_project_path'])
        self.bridge.acknowledge(dict(error, receipt_id='late'))
        PremiereJournalWorker(self.project).tick()
        self.assertEqual(self.request(), retry)
        self.bridge.acknowledge(saved(retry['membership_request']))
        self.assertIsNone(self.request())
