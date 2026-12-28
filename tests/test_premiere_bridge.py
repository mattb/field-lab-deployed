import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ditnotes.premiere_bridge import PremiereBridge
from ditnotes.project_store import ProjectStore


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        self.notes = self.project / '_DIT_NOTES'
        self.notes.mkdir()
        (self.project / 'clip.mp4').write_bytes(b'synthetic fixture media')
        self.cat = {'project': {'id': 'synthetic'}, 'assets': [
            {'id': 'asset-1', 'content_id': 'sha', 'name': 'clip.mp4', 'relative_path': 'clip.mp4',
             'duration': 10, 'kind': 'video', 'highlights': [{'seconds': 2, 'note': 'A red fox'}],
             'transcript': [{'start': 1, 'end': 3, 'text': 'We saw a fox.'}]}]}
        self.write_catalog()
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.set_asset_tags('sha', ['Wildlife', 'Interview'], 0)
            store.add_annotation('sha', 'Use this detail', start=2, end=4)
            store.add_annotation('sha', 'Whole clip note')
        self.bridge = PremiereBridge(self.project)
        self.pair = self.bridge.prepare(str(self.project / 'Synthetic.prproj'))

    def tearDown(self):
        self.temp.cleanup()

    def write_catalog(self):
        (self.notes / 'catalog.json').write_text(json.dumps(self.cat))

    def receipt(self, op, status='saved', **kwargs):
        return {key: op[key] for key in ('protocol', 'project_id', 'operation_id', 'desired_hash', 'native_project_path')} | {'status': status, 'readback': {'assets': [{'asset_id': 'asset-1', 'path': str(self.project.resolve() / 'clip.mp4')}]}} | kwargs

    def test_people_bins_manual_visible_and_heard_are_distinct(self):
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            face = store.assign_face('sha', 2, None, 'test', .5, bbox=[.1,.1,.5,.5])['face_id']
            store.assign_speaker('sha', 'one', 1, 4, [1,0], 'test', .9)
            visual = store.person_for_evidence('face', face)
            heard = store.person_for_evidence('voice', store.observations('sha')[0]['person_id'])
            store.rename_unified_person(visual, 'Jo')
            store.rename_unified_person(heard, 'Sam')
            store.assign_clip_person('sha', visual)
            manual = store.assign_clip_person('sha', name='Casey')['person_id']
        op = self.bridge.queue_snapshot()
        asset = op['assets'][0]
        self.assertEqual([p['name'] for p in asset['visible_people']], ['Jo'])
        self.assertEqual([p['name'] for p in asset['speakers']], ['Sam'])
        self.assertCountEqual([p['name'] for p in asset['people']], ['Jo','Sam','Casey'])
        receipt = self.receipt(op)
        layout = {'root_id':'root', 'people':[dict(person_id=p['id'],name=p['name'],native_id=p['id'])
                                             for p in asset['people']]}
        receipt['readback'].update(people_layout=layout, person_bins=layout['people'])
        receipt['readback']['assets'][0]['notes'] = ['x' * 270000]
        self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['snapshot_summary']['person_bins'], 3)
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.unassign_clip_person('sha', manual)
            store.combine_people([visual, heard], 'Jo')
        second = self.bridge.queue_snapshot()
        self.assertEqual(second['base_readback']['people_layout'], layout)
        self.assertCountEqual(second['retired_person_ids'], [heard,manual])
        self.assertEqual(second['assets'][0]['people'], [{'id':visual,'name':'Jo'}])

    def test_person_removed_before_first_save_retires_only_the_empty_bin(self):
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            person = store.assign_clip_person('sha', name='Jo')['person_id']
            store.assign_clip_person('on-an-offline-card', name='Sam')
        first = self.bridge.queue_snapshot()
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.unassign_clip_person('sha', person)
        self.bridge.queue_snapshot()
        receipt = self.receipt(first)
        layout = dict(root_id='root', people=[dict(person_id=person, name='Jo', native_id='bin')])
        receipt['readback'].update(native_project_guid='native', people_layout=layout)
        self.bridge.acknowledge(receipt)
        packet = json.loads((self.bridge.exchange / 'request.json').read_text())
        self.assertEqual(packet['base_readback']['people_layout'], layout)
        self.assertEqual(packet['retired_person_ids'], [person])

    def test_tag_changes_project_without_media_reindex(self):
        def saved_tags():
            op = self.bridge.queue_snapshot()
            self.bridge.acknowledge(self.receipt(op))
            return {tag['name']: tag for tag in op['assets'][0]['tags']}, op.get('removed_tag_ids', [])

        tags, removed = saved_tags()
        self.assertEqual(removed, [])
        self.assertEqual(set(tags['Interview']), {'id', 'name'})
        source = tags['Wildlife']['id']
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            def edit(action, **options):
                return store.manage_tags(dict(action=action, base_revision=store.tag_revision, **options))

            edit('create_group', name='Subjects')
            group = store.tag_groups()[0]['id']
            edit('move', tag_id=source, group_id=group)
            self.assertEqual(saved_tags()[0]['Wildlife'],
                             dict(id=source, name='Wildlife', group_id=group, group_name='Subjects'))
            edit('rename_group', group_id=group, name='Topics')
            self.assertEqual(saved_tags()[0]['Wildlife']['group_name'], 'Topics')
            edit('rename', tag_id=source, name='Fish')
            previous, _ = saved_tags()
            self.assertEqual(previous['Fish']['id'], source)
            self.assertNotIn('Wildlife', previous)
            deleted = edit('delete', tag_id=source)
            remaining = {'Interview': tags['Interview']}
            self.assertEqual(saved_tags(), (remaining, [source]))
            edit('undo', event_id=deleted['event_id'])
            self.assertEqual(saved_tags(), (previous, []))
            edit('delete_group', group_id=group)
            self.assertEqual(saved_tags()[0]['Fish'], dict(id=source, name='Fish'))
            edit('merge', tag_id=source, target_id=tags['Interview']['id'])
            self.assertEqual(saved_tags(), (remaining, [source]))

    def test_queued_tag_update_retains_bin_identity_after_large_save(self):
        first = self.bridge.queue_snapshot()
        tag = first['assets'][0]['tags'][0]
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.manage_tags(dict(action='rename', tag_id=tag['id'], name='Fish',
                                   base_revision=store.tag_revision))
        second = self.bridge.queue_snapshot()
        receipt = self.receipt(first)
        bins = [dict(tag_id=tag['id'], name=tag['name'], native_id='bin')]
        layout = dict(root_id='root', groups=[], tags=bins)
        receipt['readback'].update(native_project_guid='native', bins=bins, tag_layout=layout)
        receipt['readback']['assets'][0]['detail'] = 'x' * (257 * 1024)
        self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['snapshot_summary']['tag_bins'], 1)
        delivered = json.loads((self.bridge.exchange / 'request.json').read_text())
        self.assertEqual(delivered['operation_id'], second['operation_id'])
        base = delivered['base_readback']
        self.assertNotIn('detail', base['assets'][0])
        self.assertEqual(base['bins'], bins)
        self.assertEqual(base['tag_layout'], layout)

    def test_upgrade_recovers_legacy_bins_omitted_from_queued_snapshot(self):
        first = self.bridge.queue_snapshot()
        tag = first['assets'][0]['tags'][0]
        bins = [dict(tag_id=tag['id'], name=tag['name'])]
        receipt = self.receipt(first)
        receipt['readback'].update(native_project_guid='native', bins=bins)
        receipt['readback']['assets'][0]['detail'] = 'x' * (257 * 1024)
        self.bridge.acknowledge(receipt)
        with self.bridge._store() as store:
            store.add_annotation('sha', 'A note while Premiere was closed')
        second = self.bridge.queue_snapshot()
        with self.bridge._store() as store, store._transaction():
            store.db.execute("""UPDATE premiere_bridge_operations
                SET payload=json_remove(payload,'$.base_readback.bins') WHERE revision=?""",
                (second['revision'],))
        delivered = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertEqual(delivered['base_readback']['bins'], bins)
        self.assertEqual(delivered['desired_hash'], second['desired_hash'])

    def test_new_metadata_while_take_is_pending_does_not_schedule_that_take_twice(self):
        (self.project/'TX01.wav').write_bytes(b'mic')
        self.cat['assets'][0].update(synced_audio=[dict(asset_id='mic',start=0,end=10,offset_seconds=0)],
                                     timecode_audio=dict(channels=2,ltc_channels=[0],listen_channels=[1]))
        self.cat['assets'].append(dict(id='mic',relative_path='TX01.wav',duration=10,kind='audio'))
        self.write_catalog()
        first = self.bridge.queue_snapshot()
        self.assertEqual(len(first['synced_takes']),1)
        self.cat['assets'][0]['highlights'][0]['note'] = 'Other editorial change'
        self.write_catalog()
        second = self.bridge.queue_snapshot()
        self.assertNotEqual(first['operation_id'],second['operation_id'])
        self.assertEqual(second['synced_takes'],[])

    def test_partial_take_receipt_and_explicit_restore_are_durable(self):
        # Two cameras, one mic. Failure on one camera must never stop the other.
        (self.project/'second.mp4').write_bytes(b'camera two')
        (self.project/'TX01.wav').write_bytes(b'mic')
        route = dict(channels=2, ltc_channels=[0], listen_channels=[1])
        self.cat['assets'].append(dict(id='camera-two',relative_path='second.mp4',duration=10,kind='video'))
        for camera in self.cat['assets']:
            camera.update(synced_audio=[dict(asset_id='mic',start=0,end=10,offset_seconds=0)],timecode_audio=route)
        self.cat['assets'].append(dict(id='mic',relative_path='TX01.wav',duration=10,kind='audio'))
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        first, second = op['synced_takes']
        def packet(operation, successful, deferred):
            response = self.receipt(operation)
            response['readback'].update(
                assets=[dict(asset_id=a['asset_id'],path=a['path']) for a in operation['assets']],
                synced_takes=[dict(id=t['id'], name='Synced', camera_muted=True, camera_mode='isolated',
                                   camera_tracks=2, disabled_tracks=[1],
                                   mics=[dict(asset_id='mic',track=3,start=0,end=10,source_start=0,source_end=10)])
                              for t in successful],
                deferred_takes=[dict(id=t['id'],reason='assembly') for t in deferred])
            return response

        for invalid in [[first, first], [first,second], [dict(id='unknown')]]:
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(packet(op,[second],invalid))
        # Simulate power loss after DB commit and before the exchange refresh.
        receipt = packet(op,[second],[first])
        with patch.object(self.bridge,'publish',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                self.bridge.acknowledge(receipt)
        b = PremiereBridge(self.project)
        state = b.acknowledge(receipt)
        self.assertEqual(state['saved_revision'], op['revision'])
        self.assertEqual(state['deferred_takes'],[dict(id=first['id'],reason='assembly',name='clip.mp4')])
        self.assertEqual(state['delivered_takes'],[dict(id=second['id'],name='second.mp4')])
        self.cat['assets'][0]['highlights'][0]['note']='New metadata'
        self.write_catalog()
        other = b.queue_snapshot()
        self.assertEqual(other['synced_takes'],[])
        b.acknowledge(packet(other,[],[]))
        with self.assertRaises(ValueError):
            b.queue_snapshot(retry_take=first['id'],base_revision=op['revision'])
        with patch.object(b,'publish',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                b.queue_snapshot(retry_take=first['id'],base_revision=other['revision'])
        b = PremiereBridge(self.project)
        b.reconcile()
        retry = json.loads((b.exchange/'request.json').read_text())
        self.assertEqual(retry['synced_takes'],[first])
        state = b.acknowledge(packet(retry,[first],[]))
        self.assertEqual(state['deferred_takes'],[])
        self.assertEqual(len(state['delivered_takes']),2)
        self.assertEqual(b.queue_snapshot()['revision'],retry['revision'])
        restore = b.queue_snapshot(retry_take=second['id'],base_revision=retry['revision'])
        self.assertEqual(restore['synced_takes'],[second])
        b.acknowledge(packet(restore,[second],[]))
        self.assertEqual(b.queue_snapshot()['revision'],restore['revision'])

    def test_legacy_take_receipt_does_not_stall_the_next_import(self):
        (self.project/'TX01.wav').write_bytes(b'mic')
        self.cat['assets'][0]['synced_audio']=[dict(asset_id='mic',start=0,end=10,offset_seconds=0)]
        self.cat['assets'].append(dict(id='mic',relative_path='TX01.wav',duration=10,kind='audio'))
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        with self.bridge._store() as store, store._transaction():
            store.db.execute("UPDATE premiere_bridge_operations SET payload=json_remove(payload,'$.take_labels')")
        receipt = self.receipt(op)
        receipt['readback']['assets'] = [dict(asset_id=a['asset_id'],path=a['path']) for a in op['assets']]
        key = op['synced_takes'][0]['id']
        receipt['readback']['synced_takes'] = [dict(id=key, name='Synced', camera_muted=True,
            mics=[dict(asset_id='mic',track=2,start=0,end=10,source_start=0)])]
        self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['deferred_takes'][0]['id'],key)
        self.cat['assets'][0]['highlights'][0]['note']='Next edit'
        self.write_catalog()
        self.assertGreater(self.bridge.queue_snapshot()['revision'],op['revision'])

    def test_synced_takes_require_per_mic_readback_and_survive_restart(self):
        import copy
        self.cat['assets'][0]['synced_audio'] = []
        for i in range(1, 5):
            filename = f'TX0{i}.WAV'
            (self.project/filename).write_bytes(bytes([i]))
            self.cat['assets'].append(dict(id=str(i), relative_path=filename, kind='audio', duration=30))
            self.cat['assets'][0]['synced_audio'].append(dict(
                asset_id=str(i), start=0, end=10, offset_seconds=-12.16))
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        take, = op['synced_takes']
        self.assertEqual([m['asset_id'] for m in take['mics']], ['1','2','3','4'])
        self.assertRegex(take['id'], '^[a-f0-9]{20}$')
        self.assertEqual(take['camera_id'], 'asset-1')
        receipt = self.receipt(op)
        receipt['readback']['assets'] = [dict(asset_id=a['asset_id'],path=a['path']) for a in op['assets']]
        with self.assertRaisesRegex(ValueError, 'synced'):
            self.bridge.acknowledge(receipt)
        receipt['readback']['synced_takes'] = [dict(id=take['id'], name='Synced', camera_muted=False, camera_tracks=2, camera_mode='combined', disabled_tracks=[],
            mics=[dict(asset_id=str(i), track=i+2, start=0, end=10.004, source_start=12.16, source_end=22.164) for i in range(1,5)])]
        for invalid in (dict(camera_muted=True),dict(mics=[]),dict(id='wrong'),dict(name='')):
            bad = copy.deepcopy(receipt)
            bad['readback']['synced_takes'][0].update(invalid)
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(bad)
        for invalid in (dict(track=4),dict(track=2),dict(track=0),dict(source_start=12.163),dict(source_start=0),dict(end=11),dict(start=True),
                        dict(asset_id='2')):
            bad = copy.deepcopy(receipt)
            bad['readback']['synced_takes'][0]['mics'][0].update(invalid)
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(bad)
        restarted = PremiereBridge(self.project)
        self.assertEqual(restarted.queue_snapshot()['operation_id'], op['operation_id'])
        self.assertEqual(restarted.acknowledge(receipt)['saved_revision'], op['revision'])
        preview = restarted.queue_command('reveal', [dict(asset_id='asset-1', start=1,end=2)])
        self.assertNotIn('synced_takes', preview)
        self.cat['assets'].reverse()
        self.cat['assets'][-1]['synced_audio'].reverse()
        self.write_catalog()
        self.assertEqual(restarted.queue_snapshot()['operation_id'], op['operation_id'])

        self.cat['assets'][-1]['highlights'][0]['note']='An editorial change'
        self.write_catalog()
        change = restarted.queue_snapshot()
        self.assertNotEqual(change['operation_id'], op['operation_id'])
        self.assertEqual(change['synced_takes'], [])

    def test_combined_stereo_must_keep_camera_audio_enabled(self):
        from ditnotes.premiere_bridge import _verify_takes
        take = dict(id='stereo', channels=2, tone=[1], listen=[0], mics=[])
        saved = dict(id='stereo', name='Camera', camera_muted=False, camera_mode='combined', camera_tracks=1, disabled_tracks=[], mics=[])
        _verify_takes([take], [saved])
        with self.assertRaises(ValueError):
            _verify_takes([take], [dict(saved, camera_muted=True)])
        with self.assertRaises(ValueError):
            _verify_takes([take], [dict(saved,disabled_tracks=[1])])

    def test_synced_take_uses_retained_sources_and_ignores_unready_or_bad_ranges(self):
        from ditnotes.premiere_bridge import _synced_takes
        video = dict(id='v', content_id='c', copy_rank=0, kind='video', duration=10, name='v.MOV')
        mic = dict(id='w', content_id='m', copy_rank=0, kind='audio', duration=6, name='TX.WAV')
        overlap = dict(asset_id='w2',offset_seconds=4,start=4,end=10)
        duplicate = dict(video, id='v2', copy_rank=1, synced_audio=[overlap,overlap])
        sources = [video,mic,duplicate,dict(mic,id='w2',copy_rank=1)]
        exported = [dict(a,asset_id=a['id'],path=a['name']) for a in (video,mic)]
        self.assertEqual(_synced_takes(sources, exported[:1]), [])
        take, = _synced_takes(sources, exported)
        self.assertEqual(take['camera_id'], 'v')
        self.assertEqual(take['mics'], [dict(overlap,asset_id='w')])
        video['synced_audio'] = [dict(overlap,asset_id='w')]
        self.assertEqual(_synced_takes([mic,video], exported), [take])
        for invalid in (dict(end=12),dict(start=2),dict(start=10),dict(offset_seconds=float('nan'))):
            video['synced_audio'] = [dict(overlap,asset_id='w',**invalid)]
            self.assertEqual(_synced_takes([mic,video], exported), [])

    def test_raw_osmo_does_not_block_normal_clips(self):
        self.cat['assets'].append(dict(self.cat['assets'][0],id='osmo',relative_path='raw.OSV',
                                      projection='dji-dual-fisheye'))
        self.write_catalog()
        self.assertEqual([a['asset_id'] for a in self.bridge.queue_snapshot()['assets']],['asset-1'])

    def test_large_receipt_retains_evidence_without_replaying_it_on_each_poll(self):
        op = self.bridge.queue_snapshot()
        receipt = self.receipt(op)
        receipt['readback']['assets'][0]['fields'] = {'notes':'x' * 4200000}
        self.bridge.acknowledge(receipt)
        status = self.bridge.status()
        self.assertEqual(status['snapshot_summary']['clips'],1)
        self.assertLess(len(json.dumps(status)),8192)
        self.cat['assets'][0]['duration']=11
        self.write_catalog()
        self.assertNotIn('fields',self.bridge.queue_snapshot()['base_readback']['assets'][0])
        self.assertEqual(self.bridge.receipt_history(op['operation_id'])[0]['receipt'],receipt)

    def test_progressive_import_and_backpressure_while_premiere_closed(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        self.cat['inventory_revision'] = 'first'
        second = dict(self.cat['assets'][0], id='second', content_id='second',
                      relative_path='later.mp4', duration=0)
        self.cat['assets'].append(second)
        self.write_catalog()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        first = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertEqual([a['asset_id'] for a in first['assets']], ['asset-1'])
        (self.project/'later.mp4').write_bytes(b'synthetic')
        second['duration'] = 12
        self.cat['inventory_revision'] = 'next'
        self.write_catalog()
        worker.tick()
        self.assertEqual(self.bridge.status()['desired_revision'], 1)
        self.bridge.acknowledge(self.receipt(first))
        worker.tick()
        next_op = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertEqual([a['asset_id'] for a in next_op['assets']], ['asset-1','second'])

    def test_concurrent_annotation_during_projection_retries_without_stale_snapshot(self):
        from ditnotes.premiere_bridge import build_snapshot
        def edit(*args):
            with ProjectStore(self.notes/'project.sqlite3', project_id='synthetic') as db:
                db.add_annotation('sha', 'Old range', start=111, end=120)
            return build_snapshot(*args)
        with patch('ditnotes.premiere_bridge.build_snapshot', side_effect=edit):
            with self.assertRaisesRegex(ValueError, 'retry'):
                self.bridge.queue_snapshot()
        self.assertFalse(self.bridge.status()['pending'])
        asset = self.bridge.queue_snapshot()['assets'][0]
        self.assertIsNone(next(n for n in asset['notes'] if n['text']=='Old range')['start'])
        with ProjectStore(self.notes/'project.sqlite3', project_id='synthetic') as db:
            self.assertEqual(next(n for n in db.annotations('sha') if n['text']=='Old range')['start'],111)

    def test_new_ai_generation_during_projection_follows_in_next_operation(self):
        from ditnotes.premiere_bridge import build_snapshot, PremiereJournalWorker
        self.cat['inventory_revision'] = 'probed'
        self.cat['assets'][0].update(transcript=[], highlights=[])
        self.write_catalog()
        worker = PremiereJournalWorker(self.project)

        def finish_analysis(*args):
            self.cat['assets'][0]['highlights'] = [{'seconds':1, 'note':'A penguin'}]
            self.cat['inventory_revision'] = 'analysed'
            self.write_catalog()
            return build_snapshot(*args)

        with patch('ditnotes.premiere_bridge.build_snapshot', side_effect=finish_analysis):
            worker.tick()
        first = json.loads((self.bridge.exchange/'request.json').read_text())
        self.assertFalse(any(m['source']=='ai_visual_sample' for m in first['assets'][0]['markers']))
        self.bridge.acknowledge(self.receipt(first))
        worker.tick()
        second = json.loads((self.bridge.exchange/'request.json').read_text())
        self.assertEqual(second['revision'],2)
        self.assertEqual(second['assets'][0]['asset_id'],first['assets'][0]['asset_id'])
        self.assertIn('A penguin', [m['name'] for m in second['assets'][0]['markers']])

    def test_exchange_publication_does_not_hold_operator_write_lock(self):
        from ditnotes.atomic import atomic_json
        import sqlite3
        def publish(path, data):
            if path.name == 'request.json':
                with sqlite3.connect(self.notes/'project.sqlite3', timeout=.1) as editor:
                    editor.execute('BEGIN IMMEDIATE')
            atomic_json(path, data)
        with patch('ditnotes.premiere_bridge.atomic_json', side_effect=publish):
            self.bridge.queue_snapshot()

    def test_snapshot_tags_notes_sparse_markers_and_idempotent_save(self):
        before = (self.project / 'clip.mp4').read_bytes()
        op = self.bridge.queue_snapshot()
        self.assertEqual(op['revision'], 1)
        self.assertEqual(op['assets'][0]['relative_path'], 'clip.mp4')
        self.assertEqual(op['assets'][0]['tags'][0]['name'], 'Wildlife')
        self.assertEqual(len(op['assets'][0]['notes']), 2)
        sample = next(m for m in op['assets'][0]['markers'] if m['source'] == 'ai_visual_sample')
        self.assertEqual(sample['start'], sample['end'])
        self.assertIsNone(op['assets'][0]['transcript_json'])
        self.assertEqual(self.bridge.queue_snapshot()['operation_id'], op['operation_id'])
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']), op)
        state = self.bridge.acknowledge(self.receipt(op, 'applied'), self.pair['token'])
        self.assertEqual(state['saved_revision'], 0)
        self.assertEqual(state['applied_revision'], 1)
        state = self.bridge.acknowledge(self.receipt(op), self.pair['token'])
        self.assertEqual(state['saved_revision'], 1)
        self.assertIsInstance(state['last_saved_at'], float)
        self.assertIsNone(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']))
        self.assertIsNone(json.loads((self.bridge.exchange / 'request.json').read_text()))
        self.assertEqual(self.bridge.acknowledge(self.receipt(op))['saved_revision'], 1)
        self.assertEqual((self.project / 'clip.mp4').read_bytes(), before)

    def test_restart_reconciles_commit_without_json_publication(self):
        with patch('ditnotes.premiere_bridge.atomic_json', side_effect=OSError('power loss')):
            with self.assertRaises(OSError):
                self.bridge.queue_snapshot()
        restarted = PremiereBridge(self.project)
        self.assertEqual(restarted.status()['desired_revision'], 1)
        op = restarted.queue_snapshot()
        self.assertEqual(op['revision'], 1)
        self.assertEqual(json.loads((restarted.exchange / 'request.json').read_text())['operation_id'], op['operation_id'])

    def test_saved_receipt_survives_lost_publication_ack_and_retry(self):
        op = self.bridge.queue_snapshot()
        with patch('ditnotes.premiere_bridge.atomic_json', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.bridge.acknowledge(self.receipt(op))
        restarted = PremiereBridge(self.project)
        self.assertEqual(restarted.status()['saved_revision'], 1)
        restarted.publish()
        self.assertIsNone(json.loads((restarted.exchange / 'request.json').read_text()))
        self.assertEqual(restarted.acknowledge(self.receipt(op))['saved_revision'], 1)

    def test_corrupt_or_foreign_receipt_does_not_change_queue(self):
        op = self.bridge.queue_snapshot()
        for update in ({'project_id': 'other'}, {'desired_hash': 'wrong'}, {'native_project_path': '/foreign.prproj'}, {'protocol': 999}, {'status': 'saved', 'readback': None}):
            with self.assertRaises(ValueError):
                self.bridge.acknowledge(self.receipt(op, **update))
        self.assertEqual(self.bridge.status()['saved_revision'], 0)
        with self.assertRaises(PermissionError):
            self.bridge.acknowledge(self.receipt(op), 'bad token')
        with self.assertRaises(ValueError):
            self.bridge.next_operation(self.pair['token'], '/other.prproj')

    def test_ordered_queue_and_base_native_readback(self):
        first = self.bridge.queue_snapshot()
        self.bridge.acknowledge(self.receipt(first))
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.set_asset_tags('sha', ['Sea ice'], 1)
        second = self.bridge.queue_snapshot()
        self.assertEqual(second['revision'], 2)
        self.assertEqual(second['base_readback'], self.receipt(first)['readback'])
        self.cat['assets'][0]['transcript'][0]['text'] = 'A changed transcript.'
        self.write_catalog()
        third = self.bridge.queue_snapshot()
        with self.assertRaises(ValueError):
            self.bridge.acknowledge(self.receipt(third))
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])['revision'], 2)
        self.bridge.acknowledge(self.receipt(second))
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])['revision'], 3)

    def test_conflict_requires_explicit_retry_stale_receipt_does_not_reblock(self):
        op = self.bridge.queue_snapshot()
        receipt = self.receipt(op, 'conflict', message='Editor changed marker')
        self.bridge.acknowledge(receipt)
        self.assertIsNone(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']))
        (self.bridge.exchange / 'receipt.json').write_text(json.dumps(receipt))
        self.bridge.retry(op['operation_id'])
        self.assertEqual(self.bridge.reconcile()['state'], 'queued')
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])['operation_id'], op['operation_id'])

    def test_reject_outside_paths_symlinks_missing_media_and_skip_bad_highlight(self):
        for relative in ('../outside.mp4', '/absolute.mp4', 'missing.mp4'):
            self.cat['assets'][0]['relative_path'] = relative
            self.write_catalog()
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.bridge.queue_snapshot()
        self.cat['assets'][0]['relative_path'] = 'clip.mp4'
        self.cat['assets'][0]['highlights'][0]['seconds'] = 100
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        self.assertFalse(any(m['source'] == 'ai_visual_sample' for m in op['assets'][0]['markers']))
        self.assertEqual(self.bridge.timing_repairs, {'omitted': 1, 'examples': [
            dict(file='clip.mp4', kind='highlight', action='omitted', start=100, duration=10)]})
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / 'source.mp4'
            external.write_bytes(b'external')
            (self.project / 'link.mp4').symlink_to(external)
            self.cat['assets'][0]['relative_path'] = 'link.mp4'
            self.cat['assets'][0]['highlights'][0]['seconds'] = 1
            self.write_catalog()
            with self.assertRaises(ValueError):
                self.bridge.queue_snapshot()

    def test_timing_export_contains_only_filename_and_times_for_repaired_metadata(self):
        from types import SimpleNamespace
        from ditnotes.diagnostics import Diagnostics
        from ditnotes.premiere_bridge import PremiereJournalWorker
        sub = self.project / 'PrivateFolder'
        sub.mkdir()
        (sub / 'clip.mp4').write_bytes(b'test')
        clip = self.cat['assets'][0]
        clip.update(relative_path='PrivateFolder/clip.mp4', highlights=[None],
                    transcript=[dict(start=9, end=12, text='PrivateWords')] * 30)
        self.write_catalog()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        server = SimpleNamespace(project=self.project, tool_root=self.project, metadata=None,
                                 shoot_library=None, premiere_worker=worker)
        report = Diagnostics().export(server)
        timing = report['premiere_worker']['timing_repairs']
        self.assertEqual((timing['trimmed'], timing['omitted']), (30, 1))
        self.assertEqual(len(timing['examples']), 24)
        self.assertEqual(timing['examples'][1], dict(file='clip.mp4', kind='sentence',
                         action='trimmed', start=9, end=12, duration=10))
        self.assertNotIn('Private', json.dumps(report))
        self.assertNotIn('Use this detail', json.dumps(report))

    def test_projection_upgrade_queues_native_resync_without_reindexing_ai(self):
        first = self.bridge.queue_snapshot()
        current_version = first['projection_version']
        self.assertGreaterEqual(current_version, 1)
        self.bridge.acknowledge(self.receipt(first))
        before_catalog = (self.notes / 'catalog.json').read_bytes()
        before_media = (self.project / 'clip.mp4').read_bytes()
        with patch('ditnotes.premiere_bridge.PREMIERE_PROJECTION_VERSION', current_version + 1):
            upgraded = self.bridge.queue_snapshot()
            self.assertEqual(upgraded['revision'], 2)
            self.assertEqual(upgraded['projection_version'], current_version + 1)
            self.assertNotEqual(upgraded['desired_hash'], first['desired_hash'])
            self.assertEqual(self.bridge.queue_snapshot()['operation_id'], upgraded['operation_id'])
        self.assertEqual((self.notes / 'catalog.json').read_bytes(), before_catalog)
        self.assertEqual((self.project / 'clip.mp4').read_bytes(), before_media)
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            self.assertEqual(store.edit_revision, 3)

    def test_token_rotation_invalidates_old_plugin_without_losing_queue(self):
        op = self.bridge.queue_snapshot()
        old = self.pair['token']
        self.pair = self.bridge.prepare(self.pair['native_project_path'])
        with self.assertRaises(PermissionError):
            self.bridge.authorize(old)
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])['operation_id'], op['operation_id'])

    def test_sigkill_uncommitted_outbox_rolls_back(self):
        source = '''import os,signal,sys
# Disposable contract fixture: subprocess does not inherit the CI parent mock.
from unittest.mock import patch
patch('ditnotes.sqlite_safety.require_safe_sqlite').start()
from ditnotes.premiere_bridge import PremiereBridge
b=PremiereBridge(sys.argv[1]);s=b._store();s.db.execute('BEGIN IMMEDIATE')
s.db.execute("INSERT INTO premiere_bridge_operations(operation_id,desired_hash,payload,status,created_at,updated_at) VALUES('interrupted','x','{}','queued',0,0)")
os.kill(os.getpid(),signal.SIGKILL)
'''
        done = subprocess.run([sys.executable, '-c', source, str(self.project)], cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(done.returncode, -9)
        self.assertEqual(PremiereBridge(self.project).status()['desired_revision'], 0)

    def test_sigkill_after_commit_open_wal_recovers(self):
        source = '''import os,signal,sys
# Disposable contract fixture: subprocess does not inherit the CI parent mock.
from unittest.mock import patch
patch('ditnotes.sqlite_safety.require_safe_sqlite').start()
from ditnotes.premiere_bridge import PremiereBridge
b=PremiereBridge(sys.argv[1]);b.queue_snapshot();s=b._store()
os.kill(os.getpid(),signal.SIGKILL)
'''
        done = subprocess.run([sys.executable, '-c', source, str(self.project)], cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(done.returncode, -9)
        restarted = PremiereBridge(self.project)
        self.assertEqual(restarted.reconcile()['desired_revision'], 1)
        self.assertEqual(restarted.queue_snapshot()['revision'], 1)


if __name__ == '__main__':
    unittest.main()

class JournalWorkerTests(unittest.TestCase):
    setUp = BridgeTests.setUp
    tearDown = BridgeTests.tearDown
    write_catalog = BridgeTests.write_catalog
    receipt = BridgeTests.receipt

    def test_old_seen_receipt_cannot_regress_after_a_newer_applied_ack(self):
        op = self.bridge.queue_snapshot()
        old = self.receipt(op, 'error', receipt_id='attempt-a', message='First failure')
        self.bridge.acknowledge(old)
        self.bridge.retry(op['operation_id'])
        applied = self.receipt(op, 'applied', receipt_id='attempt-b')
        self.bridge.acknowledge(applied)
        self.assertEqual(self.bridge.acknowledge(old)['state'], 'applied')
        new_error = self.receipt(op, 'error', receipt_id='attempt-c', message='First failure')
        self.assertEqual(self.bridge.acknowledge(new_error)['state'], 'error')

    def test_receipt_history_upgrade_seeds_existing_error_before_retry(self):
        op = self.bridge.queue_snapshot()
        old = self.receipt(op, 'error', receipt_id='old-prototype-attempt', message='Old failure')
        self.bridge.acknowledge(old)
        with self.bridge._store() as store:
            with store._transaction():
                store.db.execute('DELETE FROM premiere_bridge_receipts')
                store.db.execute('DELETE FROM premiere_bridge_meta')
        restarted = PremiereBridge(self.project)
        restarted.retry(op['operation_id'])
        restarted.acknowledge(self.receipt(op, 'applied', receipt_id='new-attempt'))
        self.assertEqual(restarted.acknowledge(old)['state'], 'applied')

    def test_worker_reconciles_saved_receipt_and_new_metadata_without_models(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        op = json.loads((self.bridge.exchange / 'request.json').read_text())
        (self.bridge.exchange / 'receipt.json').write_text(json.dumps(self.receipt(op, receipt_id='attempt-a')))
        worker.tick()
        self.assertEqual(self.bridge.status()['saved_revision'], 1)
        self.assertIsNone(json.loads((self.bridge.exchange / 'request.json').read_text()))
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.set_asset_tags('sha', ['After restart'], 1)
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        op = json.loads((self.bridge.exchange / 'request.json').read_text())
        self.assertEqual(op['revision'], 2)
        self.assertEqual(op['assets'][0]['tags'][0]['name'], 'After restart')

    def test_worker_keeps_interruption_and_parse_failure_diagnostics_then_recovers(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        import time
        worker = PremiereJournalWorker(self.project, interval=.05)
        worker.bridge.queue_snapshot()
        (self.bridge.exchange / 'receipt.json').write_text('{incomplete')
        worker.start()
        deadline = time.monotonic() + 2
        while not worker.error and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIsNotNone(worker.error)
        self.assertEqual(self.bridge.status()['saved_revision'], 0)
        (self.bridge.exchange / 'receipt.json').unlink()
        deadline = time.monotonic() + 2
        while worker.error and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIsNone(worker.error)
        start = time.monotonic()
        worker.close()
        self.assertLess(time.monotonic() - start, 1)
        self.assertFalse(worker.status()['running'])

    def test_unpaired_worker_does_not_create_outbox_or_exchange(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        with self.bridge._store() as store:
            with store._transaction():
                store.db.execute('DELETE FROM premiere_bridge_config')
        PremiereJournalWorker(self.project).tick()
        self.assertFalse(self.bridge.exchange.exists())
        self.assertEqual(self.bridge.status()['desired_revision'], 0)

class CommandTests(unittest.TestCase):
    setUp = BridgeTests.setUp
    tearDown = BridgeTests.tearDown
    write_catalog = BridgeTests.write_catalog
    receipt = BridgeTests.receipt

    def initialized(self):
        initial = self.bridge.queue_snapshot()
        self.bridge.acknowledge(self.receipt(initial))
        return initial

    def test_command_is_typed_durable_and_does_not_manufacture_snapshot_revisions(self):
        initial = self.initialized()
        selected = [{'asset_id': 'asset-1', 'start': 2, 'end': 4}]
        command = self.bridge.queue_command('reveal', selected, 'A human result', 'click-1')
        self.assertEqual(command['command'], {'kind': 'reveal', 'ranges': selected, 'name': 'A human result'})
        self.assertEqual(command['revision'], 2)
        self.assertEqual(self.bridge.queue_snapshot()['operation_id'], initial['operation_id'])
        self.assertEqual(self.bridge.status()['desired_revision'], 2)
        restarted = PremiereBridge(self.project)
        restarted.reconcile()
        self.assertEqual(json.loads((self.bridge.exchange / 'request.json').read_text())['command']['kind'], 'reveal')
        self.assertEqual(restarted.queue_command('reveal', selected, 'A human result', 'click-1')['operation_id'], command['operation_id'])
        restarted.acknowledge(self.receipt(command))
        self.assertEqual(restarted.queue_snapshot()['revision'], 1)
        self.assertEqual(restarted.status()['desired_revision'], 2)

    def test_saved_snapshot_summary_survives_command_and_reports_metadata_save_time(self):
        self.assertIsNone(self.bridge.status()['snapshot_summary'])
        initial = self.initialized()
        summary = self.bridge.status()['snapshot_summary']
        self.assertEqual(summary['clips'], 1)
        self.assertEqual(summary['tag_bins'], 2)
        self.assertEqual(summary['revision'], initial['revision'])
        self.assertGreater(summary['saved_at'], 0)
        command = self.bridge.queue_command('reveal', [{'asset_id': 'asset-1', 'start': 1, 'end': 2}])
        self.bridge.acknowledge(self.receipt(command))
        self.assertEqual(self.bridge.status()['snapshot_summary'], summary)
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.set_asset_tags('sha', ['Only one tag now'], 1)
        next_snapshot = self.bridge.queue_snapshot()
        self.assertEqual(self.bridge.status()['snapshot_summary'], summary)
        self.bridge.acknowledge(self.receipt(next_snapshot))
        updated = self.bridge.status()['snapshot_summary']
        self.assertEqual(updated['clips'], 1)
        self.assertEqual(updated['tag_bins'], 1)
        self.assertEqual(updated['revision'], next_snapshot['revision'])
        self.assertGreaterEqual(updated['saved_at'], summary['saved_at'])

    def test_explicit_retry_delivers_only_that_operations_failed_readback_without_changing_hash(self):
        self.initialized()
        command = self.bridge.queue_command('selects', [{'asset_id': 'asset-1', 'start': 2, 'end': 4}])
        self.assertNotIn('previous_attempt_readback', command)
        failed = {'actual': [{'source_in': 0, 'source_out': 2}], 'expected': [{'source_in': 2, 'source_out': 4}]}
        receipt = self.receipt(command, 'conflict', receipt_id='failed-trim-attempt', readback=failed, plugin_build='synthetic-test-build')
        self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['last_receipt']['plugin_build'], 'synthetic-test-build')
        self.assertIsNone(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']))
        self.bridge.retry(command['operation_id'])
        delivered = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertEqual(delivered['previous_attempt_readback'], failed)
        self.assertEqual(delivered['desired_hash'], command['desired_hash'])
        self.assertEqual(delivered['operation_id'], command['operation_id'])
        with self.bridge._store() as store:
            payload = store.db.execute('SELECT payload FROM premiere_bridge_operations WHERE operation_id=?', (command['operation_id'],)).fetchone()[0]
            self.assertNotIn('previous_attempt_readback', json.loads(payload))
        # The old failed receipt is consumed history, not a new failed retry.
        (self.bridge.exchange / 'receipt.json').write_text(json.dumps(receipt))
        self.assertEqual(self.bridge.reconcile()['state'], 'queued')
        self.assertEqual(json.loads((self.bridge.exchange / 'request.json').read_text())['previous_attempt_readback'], failed)

    def test_selects_preserve_source_order_and_operator_request_retry_is_idempotent(self):
        self.initialized()
        ranges = [{'asset_id': 'asset-1', 'start': 4, 'end': 6}, {'asset_id': 'asset-1', 'start': 1, 'end': 3}]
        command = self.bridge.queue_command('selects', ranges, 'Fox selects', 'selection-1')
        self.assertEqual(command['command']['ranges'], ranges)
        self.assertEqual(self.bridge.queue_command('selects', ranges, 'Fox selects', 'selection-1')['operation_id'], command['operation_id'])
        with self.assertRaises(ValueError):
            self.bridge.queue_command('selects', ranges, 'Different title', 'selection-1')
        self.assertEqual(self.bridge.status()['desired_revision'], 2)
        distinct = self.bridge.queue_command('selects', ranges, 'Another intentionally generated sequence', 'selection-2')
        self.assertEqual(distinct['revision'], 3)

    def test_command_validation_rejects_uninitialized_unknown_or_out_of_bounds_inputs(self):
        selected = [{'asset_id': 'asset-1', 'start': 1, 'end': 3}]
        with self.assertRaises(ValueError):
            self.bridge.queue_command('reveal', selected)
        self.initialized()
        for kind, ranges in [('eval', selected), ('reveal', []), ('reveal', selected * 2), ('selects', selected * 201),
                             ('reveal', [{'asset_id': 'foreign', 'start': 1, 'end': 2}]),
                             ('reveal', [{'asset_id': 'asset-1', 'start': 8, 'end': 11}]),
                             ('reveal', [{'asset_id': 'asset-1', 'start': 2, 'end': 2}]),
                             ('reveal', [{'asset_id': 'asset-1', 'start': 1, 'end': 3, 'code': 'arbitrary'}])]:
            with self.assertRaises(ValueError):
                self.bridge.queue_command(kind, ranges)
        self.assertEqual(self.bridge.status()['desired_revision'], 1)

    def test_metadata_changed_after_command_becomes_next_real_snapshot_without_mutating_notes(self):
        self.initialized()
        command = self.bridge.queue_command('selects', [{'asset_id': 'asset-1', 'start': 2, 'end': 4}])
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            annotations = store.annotations('sha')
            store.set_asset_tags('sha', ['New editorial tag'], 1)
        snapshot = self.bridge.queue_snapshot()
        self.assertEqual(snapshot['revision'], 3)
        self.assertNotIn('command', snapshot)
        self.assertEqual(snapshot['assets'][0]['tags'][0]['name'], 'New editorial tag')
        with self.assertRaises(ValueError):
            self.bridge.acknowledge(self.receipt(snapshot))
        self.bridge.acknowledge(self.receipt(command))
        self.bridge.acknowledge(self.receipt(snapshot))
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            self.assertEqual(store.annotations('sha'), annotations)

class CancellationAndAuditTests(unittest.TestCase):
    setUp = BridgeTests.setUp
    tearDown = BridgeTests.tearDown
    write_catalog = BridgeTests.write_catalog
    receipt = BridgeTests.receipt
    initialized = CommandTests.initialized

    def command(self):
        self.initialized()
        return self.bridge.queue_command('selects', [{'asset_id': 'asset-1', 'start': 2, 'end': 4}])

    def test_cancel_retains_partial_output_evidence_and_never_claims_a_save(self):
        command = self.command()
        failed = self.receipt(command, 'conflict', receipt_id='failed-a', readback={'actual': [1], 'expected': [2]})
        self.bridge.acknowledge(failed)
        state = self.bridge.cancel(command['operation_id'], 'Operator retained the partial sequence for review')
        self.assertEqual(state['state'], 'cancelled')
        self.assertEqual(state['saved_revision'], 1)
        self.assertEqual(state['pending'], [])
        self.assertEqual(state['cancel_event']['reason'], 'Operator retained the partial sequence for review')
        self.assertEqual(state['last_receipt']['readback'], failed['readback'])
        self.assertIsNone(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path']))
        self.assertIsNone(json.loads((self.bridge.exchange / 'request.json').read_text()))
        self.assertEqual(self.bridge.cancel(command['operation_id'], 'Repeated request')['cancel_event'], state['cancel_event'])
        with self.assertRaises(ValueError):
            self.bridge.retry(command['operation_id'])
        self.assertEqual((self.project / 'clip.mp4').read_bytes(), b'synthetic fixture media')

    def test_cancel_does_not_block_next_command_and_late_receipt_cannot_regress(self):
        command = self.command()
        next_command = self.bridge.queue_command('reveal', [{'asset_id': 'asset-1', 'start': 1, 'end': 3}])
        self.assertEqual(self.bridge.status()['pending'][0]['operation_kind'], 'command')
        self.bridge.cancel(command['operation_id'], 'Keep old output; make a fresh request')
        self.assertEqual(self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])['operation_id'], next_command['operation_id'])
        late = self.receipt(command, receipt_id='completed-after-cancel')
        self.assertEqual(self.bridge.acknowledge(late)['saved_revision'], 1)
        self.assertEqual(self.bridge.receipt_history(command['operation_id'])[0]['receipt'], late)
        self.bridge.acknowledge(self.receipt(next_command))
        self.assertEqual(self.bridge.status()['saved_revision'], next_command['revision'])
        self.assertEqual(self.bridge.status()['snapshot_summary']['revision'], 1)
        with self.bridge._store() as store:
            self.assertEqual(store.db.execute('SELECT status FROM premiere_bridge_operations WHERE operation_id=?', (command['operation_id'],)).fetchone()[0], 'cancelled')

    def test_cannot_cancel_snapshot_or_saved_or_applied_command(self):
        snapshot = self.initialized()
        with self.assertRaises(ValueError):
            self.bridge.cancel(snapshot['operation_id'], 'No metadata cancellation')
        command = self.bridge.queue_command('reveal', [{'asset_id': 'asset-1', 'start': 1, 'end': 3}])
        self.bridge.acknowledge(self.receipt(command, 'applied'))
        with self.assertRaises(ValueError):
            self.bridge.cancel(command['operation_id'], 'Not allowed after apply')
        self.bridge.acknowledge(self.receipt(command))
        with self.assertRaises(ValueError):
            self.bridge.cancel(command['operation_id'], 'Not allowed after save')

    def test_full_receipt_packets_remain_immutable_after_later_attempts(self):
        command = self.command()
        first = self.receipt(command, 'error', receipt_id='first', readback={'actual': [1], 'expected': [2]})
        self.bridge.acknowledge(first)
        first_archive = self.bridge.receipt_history(command['operation_id'])[0]
        self.bridge.retry(command['operation_id'])
        second = self.receipt(command, 'conflict', receipt_id='second', readback={'conflicts': ['Different preflight result']})
        self.bridge.acknowledge(second)
        history = self.bridge.receipt_history(command['operation_id'])
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0], first_archive)
        self.assertEqual(history[1]['receipt'], second)
        self.bridge.retry(command['operation_id'])
        delivery = self.bridge.next_operation(self.pair['token'], self.pair['native_project_path'])
        self.assertEqual(delivery['previous_attempt_readback'], second['readback'])
        self.assertNotEqual(delivery['previous_attempt_readback'], first['readback'])

    def test_old_hash_only_history_migration_restores_known_packet_without_fabricating_lost_one(self):
        command = self.command()
        first = self.receipt(command, 'error', receipt_id='old-lost', readback={'actual': ['not reconstructable later']})
        self.bridge.acknowledge(first)
        self.bridge.retry(command['operation_id'])
        second = self.receipt(command, 'error', receipt_id='old-current', readback={'actual': ['still known']})
        self.bridge.acknowledge(second)
        with self.bridge._store() as store:
            with store._transaction():
                store.db.execute('ALTER TABLE premiere_bridge_receipts DROP COLUMN receipt')
                store.db.execute("DELETE FROM premiere_bridge_meta WHERE key='receipt_packets_seeded'")
        history = PremiereBridge(self.project).receipt_history(command['operation_id'])
        self.assertFalse(history[0]['available'])
        self.assertIsNone(history[0]['receipt'])
        self.assertTrue(history[1]['available'])
        self.assertEqual(history[1]['receipt'], second)
        self.assertEqual(history[0]['receipt_hash'], __import__('ditnotes.premiere_bridge', fromlist=['digest']).digest(first))

    def test_archive_and_status_rollback_together_if_ack_fails_before_commit(self):
        command = self.command()
        first = self.receipt(command, 'error', receipt_id='rolled-back', readback={'actual': [1]})
        with patch.object(PremiereBridge, '_status', side_effect=OSError('Interrupted before commit')):
            with self.assertRaises(OSError):
                self.bridge.acknowledge(first)
        self.assertEqual(self.bridge.receipt_history(command['operation_id']), [])
        self.assertEqual(self.bridge.status()['pending'][0]['status'], 'queued')

    def test_cancellation_commit_survives_lost_journal_publication(self):
        command = self.command()
        with patch('ditnotes.premiere_bridge.atomic_json', side_effect=OSError('Disk full after commit')):
            with self.assertRaises(OSError):
                self.bridge.cancel(command['operation_id'], 'Keep partial output')
        restarted = PremiereBridge(self.project)
        self.assertEqual(restarted.reconcile()['state'], 'cancelled')
        self.assertIsNone(json.loads((self.bridge.exchange / 'request.json').read_text()))

class ProductionTranscriptBridgeTests(unittest.TestCase):
    setUp = BridgeTests.setUp
    tearDown = BridgeTests.tearDown
    write_catalog = BridgeTests.write_catalog
    receipt = BridgeTests.receipt

    def native_words(self):
        return {'language': 'en-us', 'speakers': [{'id': 'voice', 'name': 'Morgan'}],
                'segments': [{'start': 1, 'duration': 1, 'speaker': 'voice', 'language': 'en-us',
                              'words': [{'start': 1, 'duration': 1, 'text': 'Hello.', 'type': 'word'}]}]}

    def test_projection3_compact_receipt_requires_verified_words_and_source_timing(self):
        self.cat['assets'][0]['transcript_json'] = self.native_words(); self.write_catalog()
        operation = self.bridge.queue_snapshot(); receipt = self.receipt(operation)
        with self.assertRaisesRegex(ValueError, 'transcript readback'):
            self.bridge.acknowledge(receipt)
        asset = receipt['readback']['assets'][0]
        asset.update(transcript_verified=True, transcript_export_hash='a' * 64,
                     transcript_summary={'verified': True, 'word_count': 1, 'first_text': 'Hello.',
                                         'last_text': 'Hello.', 'first_start': 1, 'last_end': 2})
        asset['transcript_summary']['word_count'] = 2
        with self.assertRaisesRegex(ValueError, 'word readback'):
            self.bridge.acknowledge(receipt)
        asset['transcript_summary']['word_count'] = 1
        asset['transcript_summary']['last_end'] = 5
        with self.assertRaisesRegex(ValueError, 'timing readback'):
            self.bridge.acknowledge(receipt)
        self.assertEqual(self.bridge.status()['saved_revision'], 0)
        # Premiere accepts small changes in both word start and duration.
        asset['transcript_summary'].update(first_start=1.03, last_end=2.06,
                                           first_text='Hello. ', last_text='Hello. ')
        self.assertEqual(self.bridge.acknowledge(receipt)['saved_revision'], 1)

    def test_idle_worker_does_not_rebuild_or_rewrite_large_unchanged_word_projection(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        worker = PremiereJournalWorker(self.project); worker.tick()
        request = self.bridge.exchange / 'request.json'; before = request.stat().st_mtime_ns
        with patch.object(worker.bridge, 'queue_snapshot', wraps=worker.bridge.queue_snapshot) as queued:
            worker.tick(); worker.tick()
            self.assertEqual(queued.call_count, 0)
        self.assertEqual(request.stat().st_mtime_ns, before)
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.add_annotation('sha', 'New operator edit')
        worker.tick()
        self.assertEqual(self.bridge.status()['desired_revision'], 2)
        self.assertNotEqual(request.stat().st_mtime_ns, before)

    def test_worker_invalidation_includes_updated_identity_alignment(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        worker = PremiereJournalWorker(self.project); worker.tick()
        with patch.object(worker.bridge, 'queue_snapshot', wraps=worker.bridge.queue_snapshot) as queued:
            (self.notes / 'sha-identity-alignment.json').write_text('{}')
            worker.tick(); self.assertEqual(queued.call_count, 1)
