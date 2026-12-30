"""Repair late transcripts in already paired projects, including compacted saves."""
import json
import unittest
from unittest.mock import patch

from ditnotes.premiere_bridge import PremiereJournalWorker
from tests import test_premiere_bridge as fixture
from tests.test_premiere_recovery import saved


class LateTranscripts(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp
    tearDown = fixture.BridgeTests.tearDown
    write_catalog = fixture.BridgeTests.write_catalog
    native_words = fixture.ProductionTranscriptBridgeTests.native_words

    def request(self):
        return json.loads((self.bridge.exchange / 'request.json').read_text())

    def test_older_large_save_requeues_once_and_holds_for_capable_panel(self):
        self.cat['inventory_revision'] = 'same'
        self.cat['assets'][0]['transcript_json'] = self.native_words()
        for i in range(156):
            name = f'take-{i}.mp4'
            (self.project / name).write_bytes(b'clip')
            self.cat['assets'].append(dict(id=f'late-{i}', content_id=f'sha-{i}', name=name,
                                           relative_path=name, duration=10, kind='video',
                                           transcript_json=self.native_words()))
        self.write_catalog()
        old = self.bridge.queue_snapshot()
        previous = saved(old)
        report = previous['readback']
        report.update(search_refresh=True, padding='x'*270000, metadata_issues=[
            dict(asset_id=f'late-{i}', step='transcript_read', field='transcript', reason='failed')
            for i in range(156)])
        report['assets'][0].update(transcript_verified=True, transcript_export_hash='a'*64,
            transcript_summary=dict(verified=True, word_count=1, first_text='Hello.', last_text='Hello.',
                                    first_start=1, last_end=2))
        for row, source in zip(report['assets'][1:32], old['assets'][1:32]):
            row.update(membership_only=True, reason='metadata', tags=source['tags'], people=source['people'])
        report['skipped_assets'] = [dict(asset_id=row['asset_id'], reason='metadata')
                                    for row in report['assets'][32:]]
        report['assets'] = report['assets'][:32]
        self.bridge.acknowledge(previous)
        PremiereJournalWorker(self.project).tick()
        envelope = self.request()
        self.assertIsNotNone(envelope)
        repair = envelope['transcript_request']
        self.assertNotEqual(envelope['native_project_path'], repair['native_project_path'])
        self.assertEqual(repair['revision'], 2)
        self.assertEqual(repair['desired_hash'], old['desired_hash'])
        self.assertEqual(repair['assets'], old['assets'])
        self.assertNotIn('retry_imports', repair)
        self.assertNotIn('padding', repair['base_readback'])
        PremiereJournalWorker(self.project).tick()
        self.assertEqual(self.request(), envelope)
        after = saved(repair)
        for asset in after['readback']['assets']:
            asset.update(transcript_verified=False, transcript_deferred='unreadable')
        after['readback'].update(transcript_repair=True, padding='x'*270000,
            metadata_issues=report['metadata_issues'], transcript_counts=dict(unreadable=157, name='private'))
        summary = self.bridge.acknowledge(after)['snapshot_summary']
        self.assertEqual(summary['clips'], 157)
        self.assertEqual(summary['transcript_counts'], {'unreadable':157})
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())
        self.assertEqual(self.bridge.queue_snapshot(retry_skipped=True)['revision'], 3)

    def test_all_held_late_transcripts_repair_once(self):
        self.cat['inventory_revision'] = 'same'
        self.write_catalog()
        self.bridge.acknowledge(saved(self.bridge.queue_snapshot()))
        self.cat['assets'][0]['transcript_json'] = self.native_words()
        self.write_catalog()
        packet = saved(self.bridge.queue_snapshot())
        packet.update(status='unchanged')
        packet['readback'].update(assets=[], skipped_assets=[dict(asset_id='asset-1', reason='metadata')],
                                  metadata_issues=[dict(asset_id='asset-1', step='transcript_read')])
        self.bridge.acknowledge(packet)
        PremiereJournalWorker(self.project).tick()
        repair = self.request()['transcript_request']
        self.assertEqual(repair['revision'], 3)
        packet.update(operation_id=repair['operation_id'], revision=3)
        packet['readback'].update(transcript_repair=True)
        self.bridge.acknowledge(packet)
        PremiereJournalWorker(self.project).tick()
        self.assertIsNone(self.request())

    def test_partial_delivery_cannot_claim_a_verified_transcript(self):
        self.cat['assets'][0]['transcript_json'] = self.native_words()
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        packet = saved(op)
        report = packet['readback']
        asset = report['assets'][0]
        asset.update(transcript_deferred='edited', transcript_verified=False)
        with self.assertRaisesRegex(ValueError, 'transcript'):
            self.bridge.acknowledge(packet)
        report.update(transcript_repair=True)
        for key, value in [('transcript_deferred','unknown'), ('transcript_verified', True),
                           ('transcript_summary', {'verified':True})]:
            with patch.dict(asset,{key:value}), self.assertRaisesRegex(ValueError,'transcript'):
                self.bridge.acknowledge(packet)
        self.assertEqual(self.bridge.acknowledge(packet)['saved_revision'], 1)

    def test_cold_open_offline_sources_get_one_delayed_retry_even_across_restarts(self):
        self.cat['inventory_revision'] = 'same'
        self.cat['assets'][0]['transcript_json'] = self.native_words()
        self.write_catalog()
        def offline(op):
            packet = saved(op)
            packet.update(status='unchanged')
            packet['readback'].update(assets=[], transcript_repair=True,
                                      skipped_assets=[dict(asset_id='asset-1', reason='offline')])
            self.bridge.acknowledge(packet)
        with patch('ditnotes.premiere_bridge.time.time',return_value=1000) as now:
            offline(self.bridge.queue_snapshot())
            worker = PremiereJournalWorker(self.project)
            now.return_value = 1179
            worker.tick()
            self.assertIsNone(self.request())
            now.return_value = 1181
            worker.tick()
            pending = self.request()
            self.assertIsNotNone(pending)
            self.assertEqual(pending['revision'], 2)
            self.assertNotIn('retry_imports', pending)
            worker.tick()
            self.assertEqual(self.request(),pending)
            offline(pending)
            now.return_value = 9000
            PremiereJournalWorker(self.project).tick()
            self.assertIsNone(self.request())
