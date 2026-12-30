"""Saved sync summaries and previous diagnostic sessions contain no editorial content."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from ditnotes.diagnostics import Diagnostics, premiere_summary, prior_session


class PremiereSupportTests(unittest.TestCase):
    def snapshot(self):
        rows = [dict(asset_id='1'*32+'::'+f'{i:012x}'+'a'*20, name='PRIVATE.mov',
                     field='FieldLabManifest', step='manifest', reason='invalid',
                     values={'transcript': 'PRIVATE'}) for i in range(216)]
        rows[-1].update(step='marker_verify', field='marker', reason='mismatch')
        groups = {}
        for kind, prefix in [('tag', 'tag_'), ('person', 'human_')]:
            groups[kind] = dict(expected=216, matched=186, missing=29, unavailable=1, unexpected=0,
                                name='PRIVATE', examples=[
                                    dict(asset_id=row['asset_id'], id=prefix+'b'*32,
                                         name='PRIVATE', reason='missing') for row in rows[:29]])
        return dict(metadata_issues=rows, membership_only=rows, bin_membership=groups,
                    transcript_counts={'absent': 156, 'imported': 154, 'verified': 404, 'edited': 1,
                                       'unreadable': 0, 'import': 1, 'verify': 1, 'missing': 0},
                    search_repair=dict(attempted=200, refreshed=199, failed=1, tag_before=118, person_before=0))

    def test_partial_repair_export_and_restart(self):
        source = self.snapshot()
        with TemporaryDirectory() as d:
            root = Path(d)
            server = SimpleNamespace(project=root, tool_root=root, metadata=None, shoot_library=None)
            tracker = Diagnostics()
            tracker.start_history(root)
            try:
                tracker.response(SimpleNamespace(path='/api/premiere/status'),
                                 dict(state='saved', snapshot_summary=source), 200)
                data = tracker.export(server)['premiere']
            finally:
                tracker.close()
            self.assertEqual(data['membership_only_count'], 216)
            issues = data['metadata_issues']
            self.assertEqual(data['transcript_counts'], source['transcript_counts'])
            self.assertEqual(data['search_repair'], source['search_repair'])
            self.assertEqual(issues['steps'], {'manifest': 215, 'marker_verify': 1})
            self.assertEqual(issues['fields'], {'FieldLabManifest': 215, 'marker': 1})
            self.assertEqual(issues['reasons'], {'invalid': 215, 'mismatch': 1})
            self.assertEqual(len(issues['examples']), 24)
            self.assertEqual(issues['examples'][0], dict(asset_id='0'*12, field='FieldLabManifest',
                                                         step='manifest', reason='invalid'))
            for kind in ('tag', 'person'):
                group = data['bin_membership'][kind]
                self.assertEqual((group['matched'], group['missing'], group['unexpected'],
                                  group['unavailable']), (186, 29, 0, 1))
                self.assertEqual(len(group['examples']), 24)
                self.assertEqual(group['examples'][0], dict(asset_id='0'*12, id='b'*12, reason='missing'))
            self.assertNotIn('PRIVATE', json.dumps(data))
            self.assertNotIn('PRIVATE', (root/'diagnostics-history.json').read_text())
            other = Diagnostics()
            other.start_history(root)
            try:
                prior = other.sessions[-1]['premiere']
                self.assertEqual(prior['transcript_counts'], source['transcript_counts'])
                self.assertEqual(prior['search_repair'], source['search_repair'])
                self.assertEqual(prior['metadata_issues']['steps'], issues['steps'])
                self.assertEqual(prior['membership_only_count'], 216)
                self.assertEqual(prior['bin_membership']['person']['missing'], 29)
                self.assertEqual(len(prior['bin_membership']['person']['examples']), 4)
            finally:
                other.close()

    def test_untrusted_receipt_and_history_are_sanitized(self):
        source = self.snapshot()
        source['metadata_issues'] = [None, dict(step=[]), dict(step='PRIVATE'),
            dict(step='membership_verify', reason='PRIVATE', field='PRIVATE', asset_id='PRIVATE')]
        source['bin_membership'] = dict(PRIVATE={}, tag=dict(matched=True, expected='PRIVATE'),
            person=dict(expected=100, matched=-1, missing=2**53, examples=[
                {}, None, dict(reason=['missing']), dict(reason='PRIVATE'), dict(reason='unavailable',
                    asset_id='/PRIVATE', id='tag_PRIVATE', file='PRIVATE')]))
        source['search_repair'] = dict(attempted=-2, refreshed=True, failed='PRIVATE', tag_before=0, name='PRIVATE')
        source['transcript_counts'] = dict(absent=156, imported=True, edited=-1, missing='PRIVATE',
                                           verified=2**53, error='PRIVATE', PRIVATE=888)
        receipt = dict(status='conflict', readback=source)
        packet = premiere_summary(dict(last_receipt=receipt, snapshot_summary=self.snapshot()))
        self.assertEqual(packet['metadata_issues'], dict(steps=dict(membership_verify=1),
                                                         examples=[dict(step='membership_verify')]))
        self.assertEqual(packet['bin_membership'], dict(person=dict(expected=100,
            examples=[dict(reason='unavailable')])))
        self.assertEqual(packet['search_repair'], dict(tag_before=0))
        self.assertNotIn('PRIVATE', json.dumps(packet))
        self.assertEqual(packet['transcript_counts'], dict(absent=156))
        packet['transcript_counts'].update(unreadable='PRIVATE', PRIVATE=887)
        packet['search_repair']['attempted'] = 'PRIVATE'
        packet['metadata_issues']['steps'].update(PRIVATE=99, markers=False)
        packet['metadata_issues']['examples'][0].update(field='PRIVATE')
        packet['bin_membership']['person']['examples'][0].update(id='PRIVATE')
        packet['membership_only_count'] = 'PRIVATE'
        replay = prior_session(dict(premiere=packet, failures=[], edits=[], progress={}, audio={}))
        self.assertNotIn('PRIVATE', json.dumps(replay))
        self.assertEqual(replay['premiere']['transcript_counts'], dict(absent=156))
        self.assertNotIn('markers', replay['premiere']['metadata_issues']['steps'])
        self.assertNotIn('membership_only_count', replay['premiere'])

    def test_legacy_save_never_implies_a_successful_bin_audit(self):
        summary = premiere_summary(dict(snapshot_summary=dict(clips=671, tag_bins=25)))
        for key in ('membership_only_count', 'metadata_issues', 'bin_membership', 'search_repair', 'transcript_counts'):
            self.assertNotIn(key, summary)
