"""Only temporary media; tests include real kernel moves and SQLite journals."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ditnotes import duplicates as dup
from ditnotes.atomic import atomic_json
from ditnotes.library import _analysis_lock, _catalog, _lock, _sha, _stat, reconcile
from ditnotes.project_store import ProjectStore


class DuplicateSafety(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.project = Path(fixture.name).resolve()
        self.notes = self.project / '_DIT_NOTES'
        self.folder = self.notes / '.quarantine'
        self.db = self.notes / 'project.sqlite3'
        self.src = self.project / '20261213/Card 2/DCIM/å 01.MP4'
        self.keep = self.project / '20261212/Card 1/DCIM/å 01.MP4'
        self.paths = {}
        for path, key in ((self.src,'copy'), (self.keep,'keeper')):
            path.parent.mkdir(parents=True)
            path.write_bytes(b'original media')
            self.digest = _sha(path)
            self.paths[str(path.relative_to(self.project))] = dict(asset_id=key, status='pending',
                sha256=self.digest, stat=_stat(path), profile_id='alpha', aliases=[])
        self.identity = {'id':'project','ingest_paths':['20261212', '20261213']}
        atomic_json(self.notes/'project.json',self.identity)
        atomic_json(self.notes/'state.json',dict(paths=self.paths, legacy_data='preserve'))
        _catalog(self.notes,self.identity,self.paths)
        with ProjectStore(self.db, 'project') as store:
            store.add_annotation(self.digest, 'Editor note')
            store.set_asset_tags(self.digest, ['Original'], 0)
        self.move = dict(project='project',action='quarantine',confirmed=True,asset='copy',
                         keep='keeper',digest=self.digest)

    def restore(self):
        entry = dup.review(self.project)['history'][0]
        dup.change(self.project,dict(project='project',action='restore',id=entry['id']))

    def verify(self):
        with ProjectStore(self.db, 'project') as store:
            self.assertEqual(store.annotations(self.digest)[0]['text'],'Editor note')
            self.assertEqual(store.asset_tags(self.digest)['tags'][0]['name'],'Original')
        state = json.loads((self.notes/'state.json').read_text())
        self.assertEqual(state['legacy_data'],'preserve')
        for path, rec in self.paths.items():
            self.assertEqual(state['paths'][path]['asset_id'],rec['asset_id'])
            self.assertEqual(_sha(self.project/path),self.digest)
        self.assertEqual(dup.review(self.project)['history'],[])

    def test_quarantine_and_restore_even_if_keeper_later_goes_missing(self):
        group = dup.review(self.project)['groups'][0]
        self.assertEqual((group['keep'],group['notes']), ('keeper',1))
        dup.change(self.project,self.move)
        self.assertFalse(self.src.exists())
        with self.assertRaises(KeyError):
            dup.change(self.project,self.move)
        saved = self.keep.rename(self.keep.with_suffix('.saved'))
        reconcile(self.project)
        self.assertEqual(json.loads((self.notes/'catalog.json').read_text())['assets'],[])
        self.restore()
        saved.rename(self.keep)
        self.assertEqual(_sha(self.src),self.digest)
        self.assertEqual(dup.review(self.project)['history'],[])

    def test_recovery_both_directions_after_rename_before_catalog(self):
        for action in (lambda:dup.change(self.project,self.move),self.restore):
            with patch.object(dup, '_catalog', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    action()
            with _lock(self.notes):
                dup.recover_locked(self.project)
                dup.recover_locked(self.project)
        self.verify()

    def test_crash_before_rename_does_not_move_on_recovery(self):
        with patch.object(dup, '_move', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                dup.change(self.project,self.move)
        with _lock(self.notes):
            dup.recover_locked(self.project)
        self.verify()

    def test_existing_restore_target_never_replaced(self):
        dup.change(self.project,self.move)
        self.src.write_bytes(b'new media')
        with self.assertRaises(ValueError):
            self.restore()
        self.assertEqual(self.src.read_bytes(), b'new media')
        self.assertEqual(_sha(next(self.folder.glob('*.bin'))),self.digest)

    def test_unpaired_premiere_reference_allows_deletion_but_not_legacy_quarantine(self):
        with self.assertRaises(ValueError):
            dup.change(self.project,{**self.move,'confirmed':False})
        with ProjectStore(self.db,'project') as store:
            store.db.execute('CREATE TABLE premiere_bridge_operations(payload TEXT)')
            store.db.execute('INSERT INTO premiere_bridge_operations VALUES (?)',
                (json.dumps({'assets':[{'asset_id':'another-id','path':str(self.src)}]}),))
            store.db.commit()
        self.assertEqual(dup.review(self.project)['groups'][0]['keep'],'keeper')
        with self.assertRaisesRegex(ValueError, 'Premiere'):
            dup.change(self.project,self.move)
        self.verify()
        self.assertEqual(dup.change(self.project,self.deletion(['copy'])),1)
        self.assert_removed_only({'copy'})
        self.assertEqual(self.redirects(),{'copy':'keeper'})

    def test_changed_keeper_bad_digest_and_lock(self):
        with _analysis_lock(self.notes):
            with self.assertRaises(RuntimeError):
                dup.change(self.project,self.move)
        self.keep.write_bytes(b'changed media!')
        with self.assertRaises(ValueError):
            dup.change(self.project,self.move)
        self.assertEqual(_sha(self.src),self.digest)

    def test_quarantine_symlink_refused(self):
        self.folder.symlink_to(self.project, target_is_directory=True)
        with self.assertRaises(ValueError):
            dup.change(self.project,self.move)
        self.assertEqual(_sha(self.src),self.digest)

    def test_source_symlink_refused(self):
        self.src.rename(self.src.with_suffix('.saved'))
        self.src.symlink_to(self.keep)
        with self.assertRaises(ValueError):
            dup.change(self.project,self.move)
        self.assertTrue(self.src.is_symlink())

    def http_client(self):
        import http.client
        import threading
        from ditnotes.server import create_server
        from tests.test_metadata_api import Backend

        with patch('ditnotes.server.SearchBackend',Backend), patch('ditnotes.metadata_api.MetadataAPI._loop',return_value=None):
            server = create_server(self.project,0,Path(__file__).resolve().parents[1])
        worker = threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def call(path='/api/duplicates', request=None, token=''):
            client = http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=30)
            try:
                headers = {'Origin':f'http://127.0.0.1:{server.server_port}',
                           'Content-Type':'application/json','X-Field-Lab-CSRF':token}
                client.request('POST' if request else 'GET',path,json.dumps(request) if request else None,headers)
                response = client.getresponse()
                return response.status,response.read()
            finally:
                client.close()
        return call

    def test_browser_large_noncontiguous_selection(self):
        keys = [f'{i:032x}' for i in range(150)]
        self.add_recopies(keys)
        call = self.http_client()
        code, body = call()
        self.assertEqual(code, 200)
        view = json.loads(body)
        selected = [key for i, key in enumerate(keys) if i % 5]
        request = dict(action='delete_selected', selected=selected, plan=view['plan'], project='project')
        self.assertGreater(len(json.dumps(request)), 4096)
        code, reply = call(request=request, token=view['token'])
        self.assertEqual(code, 200, reply[:250])
        self.assertEqual(json.loads(reply)['removed'], len(selected))
        self.assert_removed_only(set(selected))
        self.assertEqual(self.redirects(),dict.fromkeys(selected,'keeper'))
        self.assertEqual(call(request=request, token=view['token'])[0], 409)
        self.assert_removed_only(set(selected))

    def test_browser_origin_token_quarantine_and_restore(self):
        call = self.http_client()
        code, body = call()
        self.assertEqual(code,200)
        token = json.loads(body)['token']
        self.assertEqual(call(request=self.move)[0],403)
        code, body = call(request=self.move, token=token)
        self.assertEqual(code,200,body)
        key = json.loads(body)['history'][0]['id']
        self.assertNotEqual(call('/notes/.quarantine/'+key+'.bin')[0],200)
        code,body = call(request=dict(project='project',action='restore',id=key),token=token)
        self.assertEqual(code,200,body)
        self.verify()

    def test_ambiguous_replay_preserves_both_and_reports_review(self):
        with patch.object(dup, '_finish', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                dup.change(self.project,self.move)
        self.src.write_bytes(b'new card')
        self.assertEqual(dup.review(self.project)['unresolved'],1)
        with self.assertRaisesRegex(ValueError,'needs review'):
            dup.change(self.project,dict(project='project',action='recover'))
        self.assertEqual(self.src.read_bytes(),b'new card')
        held = next(self.folder.glob('*.bin'))
        self.assertEqual(_sha(held),self.digest)
        held.rename(held.with_suffix('.saved'))
        self.src.rename(self.src.with_suffix('.saved'))
        with self.assertRaisesRegex(ValueError,'needs review'):
            dup.change(self.project,dict(project='project',action='recover'))

    def test_legacy_nonjournal_quarantine_ignored(self):
        self.folder.mkdir()
        path = self.folder/'recovered-old-state.json'
        path.write_text('unreadable')
        with _lock(self.notes):
            self.assertEqual(dup.recover_locked(self.project),0)
        self.assertEqual(path.read_text(),'unreadable')
        self.verify()

    def test_premiere_queue_after_quarantine_preserves_early_annotations(self):
        from ditnotes.premiere_bridge import PremiereBridge
        with ProjectStore(self.db,'project') as store:
            store.add_annotation('copy','Early note from second card')
            store.set_asset_tags('copy',['Fish'],0)
            store.bind_content('copy',self.digest)
            store.bind_content('keeper',self.digest)
        for record in self.paths.values():
            record.update(duration=12)
        atomic_json(self.notes/'state.json', dict(paths=self.paths))
        _catalog(self.notes,self.identity,self.paths)
        dup.change(self.project,self.move)
        bridge = PremiereBridge(self.project)
        bridge.prepare(self.project/'fixture.prproj')
        op = bridge.queue_snapshot()
        self.assertEqual([a['asset_id'] for a in op['assets']], ['keeper'])
        self.assertEqual([n['text'] for n in op['assets'][0]['notes']],['Editor note','Early note from second card'])
        self.assertEqual([t['name'] for t in op['assets'][0]['tags']],['Original','Fish'])
        self.restore()
        bridge.queue_snapshot()
        with patch.object(dup, '_references', side_effect=AssertionError('Unexpected Premiere history scan')):
            group = dup.review(self.project)['groups'][0]
            self.assertEqual([copy['delete'] for copy in group['copies']], [False, True])
        with self.assertRaisesRegex(ValueError,'Premiere'):
            dup.change(self.project,self.move)
        self.assertEqual(_sha(self.src),self.digest)

    def deletion(self, selected=None):
        view = dup.review(self.project)
        if selected is None:
            selected = [c['asset'] for g in view['groups'] for c in g['copies'] if c['delete']]
        return dict(action='delete_selected', selected=selected, project='project', plan=view['plan'])

    def add_recopies(self, keys):
        for i, key in enumerate(keys, 1):
            path = self.src.parents[2] / f'Card {i+2:04d}' / 'DCIM' / self.src.name
            path.parent.mkdir(parents=True)
            path.write_bytes(self.src.read_bytes())
            self.paths[str(path.relative_to(self.project))] = dict(
                next(iter(self.paths.values())), asset_id=key, stat=_stat(path))
        atomic_json(self.notes/'state.json', dict(paths=self.paths, legacy_data='preserve'))
        _catalog(self.notes, self.identity, self.paths)

    def redirects(self):
        with ProjectStore(self.db,'project') as store:
            return dict(store.db.execute('SELECT asset,keeper FROM premiere_redirects'))

    def test_paired_paused_delete_wakes_journal_and_lists_only_available_survivors(self):
        from ditnotes.premiere_bridge import PremiereBridge
        for record in self.paths.values():
            record['duration'] = 12
        self.add_recopies(['third'])
        bridge = PremiereBridge(self.project)
        bridge.prepare(self.project/'fixture.prproj')
        op = bridge.queue_snapshot()
        receipt = {key:op[key] for key in ('protocol','project_id','operation_id','desired_hash','native_project_path')}
        bridge.acknowledge(dict(receipt,status='error',message='Premiere is offline'))
        self.assertEqual(bridge.status()['state'],'error')
        self.assertEqual(dup.change(self.project,self.deletion(['copy'])),1)
        self.assert_removed_only({'copy'})
        with ProjectStore(self.db,'project') as store:
            self.assertEqual(store.db.execute("SELECT value FROM premiere_bridge_meta WHERE key='redirect_refresh'").fetchone()[0],'1')
        view=dup.review(self.project)
        self.assertTrue(view['paired'])
        self.assertIsNone(view['waiting_for_sync'])
        self.assertEqual(view['redirects'],[dict(path=str(self.src.relative_to(self.project)),
                                                keep=str(self.keep.relative_to(self.project)))])
        self.keep.write_bytes(b'unrelated')
        self.assertEqual(dup.review(self.project)['redirects'],[])

    def test_new_earlier_ingest_redirects_chains_directly(self):
        self.assertEqual(dup.change(self.project,self.deletion()),1)
        earlier=self.project/'20261211/Card 0/DCIM/old.mp4'
        earlier.parent.mkdir(parents=True)
        earlier.write_bytes(self.keep.read_bytes())
        state=json.loads((self.notes/'state.json').read_text())
        state['paths'][str(earlier.relative_to(self.project))]=dict(
            self.paths[str(self.keep.relative_to(self.project))], asset_id='earliest',stat=_stat(earlier))
        atomic_json(self.notes/'state.json',state)
        _catalog(self.notes,self.identity,state['paths'])
        self.assertEqual(dup.change(self.project,self.deletion(['keeper'])),1)
        self.assertEqual(self.redirects(),{'copy':'earliest','keeper':'earliest'})
        self.assertEqual([row['keep'] for row in dup.review(self.project)['redirects']],
                         [str(earlier.relative_to(self.project))]*2)

    def assert_removed_only(self, removed, restored=()):
        remaining = json.loads((self.notes/'state.json').read_text())['paths']
        self.assertEqual(set(remaining), {path for path, record in self.paths.items()
                                        if record['asset_id'] not in removed})
        for path, record in self.paths.items():
            file = self.project/path
            if record['asset_id'] in removed:
                self.assertFalse(file.exists())
            else:
                actual = _stat(file)
                expected = record['stat'].copy()
                if record['asset_id'] in restored:
                    # Restoring the same inode by rename advances ctime.
                    expected['ctime_ns'] = actual['ctime_ns']
                self.assertEqual(actual, expected)
                self.assertEqual(_sha(file), record['sha256'])
                self.assertEqual(remaining[path]['asset_id'], record['asset_id'])

    def test_delete_subset_across_groups_and_keep_unchecked_identical_siblings(self):
        self.audio_fixture({}, {})
        self.add_recopies(['third', 'fourth'])
        request = self.deletion(['mic-copy', 'third'])
        with patch.object(dup, '_identical', wraps=dup._identical) as compare:
            self.assertEqual(dup.change(self.project, request), 2)
        self.assertEqual(compare.call_count, 2)
        self.assert_removed_only({'third','mic-copy'})
        self.assertEqual(set(self.deletion()['selected']), {'copy','fourth'})
        with self.assertRaises(ValueError):
            dup.change(self.project, request)
        self.assert_removed_only({'third','mic-copy'})

    def test_legacy_delete_and_malformed_selections_never_delete_anything(self):
        valid = self.deletion()
        base = {k:v for k,v in valid.items() if k != 'selected'}
        cases = [base, dict(base, action='delete'), dict(valid, action='delete')]
        cases += [dict(base, selected=bad) for bad in
                  (None, [], 'copy', True, {'copy':True}, ['copy', 1], ['copy', []],
                   ['keeper'], ['copy', 'keeper'], ['copy','unknown'], ['copy','copy'])]
        for request in cases:
            with self.subTest(request=request), self.assertRaises(ValueError):
                dup.change(self.project, request)
            self.assert_removed_only(set())

    def test_duplicate_asset_id_never_expands_selection(self):
        self.add_recopies(['copy'])
        with self.assertRaises(ValueError):
            dup.change(self.project, self.deletion(['copy']))
        self.assert_removed_only(set())

    def test_newly_discovered_copy_requires_fresh_plan(self):
        request = self.deletion()
        self.add_recopies(['third'])
        with self.assertRaises(ValueError):
            dup.change(self.project, request)
        self.assert_removed_only(set())

    def test_interruption_recovers_only_the_selected_paths(self):
        self.add_recopies(['third','fourth','fifth'])
        request = self.deletion(['third','fifth'])
        real = Path.unlink
        deleted = []
        def interrupt(path, *args, **kwargs):
            if path.suffix == '.bin':
                journal = json.loads((self.folder/'cleanup.json').read_text())
                self.assertEqual({item['asset'] for item in journal['items']}, {'third','fifth'})
                if deleted:
                    raise KeyboardInterrupt
                deleted.append(next(item['asset'] for item in journal['items'] if item['id']==path.stem))
            return real(path, *args, **kwargs)
        with patch.object(Path, 'unlink', interrupt), self.assertRaises(KeyboardInterrupt):
            dup.change(self.project, request)
        with _lock(self.notes):
            dup.recover_locked(self.project)
            dup.recover_locked(self.project)
        self.assertEqual(len(deleted), 1)
        self.assertEqual(self.redirects(), {deleted[0]:'keeper'})
        self.assertFalse(list(self.folder.glob('*.bin')))
        with self.assertRaises(ValueError):
            dup.change(self.project, request)
        restored = {'third','fifth'} - set(deleted)
        self.assert_removed_only(set(deleted), restored=restored)
        self.assertEqual(set(self.deletion()['selected']), {'copy','fourth'} | restored)
        self.assertEqual(dup.change(self.project, self.deletion(list(restored))), 1)
        self.assert_removed_only({'third','fifth'})
        self.assertEqual(self.redirects(),{'third':'keeper','fifth':'keeper'})

    def audio_fixture(self, original, copied):
        for video,key,choices in ((self.src,'mic-copy',copied),(self.keep,'mic',original)):
            camera=self.paths[str(video.relative_to(self.project))]
            camera.update(duration=30,timecode_audio=dict(kind='ltc',clock=10,rate=25),audio_overrides=choices)
            path=video.with_name('TX1.wav')
            path.write_bytes(b'WAV payload')
            self.paths[str(path.relative_to(self.project))]=dict(asset_id=key,aliases=[],status='pending',
                sha256=_sha(path),stat=_stat(path),duration=30,profile_id='test',
                timecode_audio=dict(kind='wave',clock=12,rate=25),
                retired_ids=['older-mic'] if key=='mic-copy' else [])
        atomic_json(self.notes/'state.json',dict(paths=self.paths))
        _catalog(self.notes,self.identity,self.paths)

    def audio_links(self):
        assets=json.loads((self.notes/'catalog.json').read_text())['assets']
        return [(a['id'],link['asset_id'],link['offset_seconds'],link.get('manual',False))
                for a in assets for link in a.get('synced_audio',[])]

    def test_copy_unlink_wins_and_reset_clears_all_aliases(self):
        from types import SimpleNamespace
        from threading import Event
        from ditnotes.audio_edits import edit_audio
        self.audio_fixture({'older-mic':None},{'mic':4})
        self.assertEqual(self.audio_links(),[])
        server=SimpleNamespace(project=self.project,
            catalog=SimpleNamespace(read=lambda:json.loads((self.notes/'catalog.json').read_text())),
            metadata=SimpleNamespace(changed=Event(),store=lambda c:ProjectStore(self.db,'project')))
        edit_audio(server,dict(action='reset',video_id='copy',audio_id='mic-copy'))
        self.assertEqual(self.audio_links(),[('keeper','mic',2,False)])
        self.assertEqual(dup.change(self.project,self.deletion()),2)
        self.assertEqual(self.audio_links(),[('keeper','mic',2,False)])

    def test_copy_decisions_and_conflict_history_survive_catalog_interruption(self):
        self.audio_fixture({'mic-copy':-3},{'mic':None,'annex::other':5})
        self.assertEqual(self.audio_links(),[('keeper','mic',-3,True)])
        with patch.object(dup,'_catalog',side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            dup.change(self.project,self.deletion())
        with _lock(self.notes):
            dup.recover_locked(self.project)
            dup.recover_locked(self.project)
        self.assertEqual(self.audio_links(),[('keeper','mic',-3,True)])
        state=json.loads((self.notes/'state.json').read_text())['paths']
        self.assertEqual(state[str(self.keep.relative_to(self.project))]['audio_overrides'],{'mic':-3,'annex::other':5})
        self.assertEqual(state[str(self.keep.with_name('TX1.wav').relative_to(self.project))]['retired_ids'],
                         ['mic-copy','older-mic'])
        with ProjectStore(self.db,'project') as store:
            history=store.db.execute("SELECT payload FROM audit WHERE operation='audio_sync_cleanup'").fetchall()
            self.assertEqual(len(history),1)
            self.assertEqual(json.loads(history[0][0])['choices']['copy'],{'mic':None,'annex::other':5})

    def test_saved_cleanup_audit_is_idempotent_after_interruption(self):
        self.audio_fixture({'mic':None},{'mic':3.25})
        journal=self.folder/'cleanup.json'
        real_unlink=Path.unlink
        def interrupted(path, *args, **kwargs):
            if path==journal:
                raise KeyboardInterrupt
            return real_unlink(path,*args,**kwargs)
        with patch.object(Path,'unlink',interrupted), self.assertRaises(KeyboardInterrupt):
            dup.change(self.project,self.deletion())
        self.assertTrue(journal.exists())
        with _lock(self.notes):
            dup.recover_locked(self.project)
        self.assertEqual(self.audio_links(),[])
        with ProjectStore(self.db,'project') as store:
            rows=store.db.execute("SELECT count(*) FROM audit WHERE operation='audio_sync_cleanup'")
            self.assertEqual(rows.fetchone()[0],1)

    def test_only_camera_copy_has_offset(self):
        self.audio_fixture({},{'older-mic':3.25})
        self.assertEqual(self.audio_links(),[('keeper','mic',3.25,True)])
        self.assertEqual(dup.change(self.project,self.deletion()),2)
        self.assertEqual(self.audio_links(),[('keeper','mic',3.25,True)])

    def test_delete_only_recopy_and_preserve_metadata(self):
        request = self.deletion()
        self.assertEqual(dup.change(self.project, request), 1)
        self.assertFalse(self.src.exists())
        self.assertFalse(list(self.folder.glob('*.bin')))
        self.paths.pop(str(self.src.relative_to(self.project)))
        self.verify()
        with self.assertRaises(ValueError):
            dup.change(self.project, request)

    def test_order_by_verified_transfer(self):
        self.identity['transfer_times'] = {'20261212':'20261213020000', '20261213':'20261213010000'}
        atomic_json(self.notes/'project.json',self.identity)
        self.assertEqual(dup.change(self.project,self.deletion()),1)
        self.assertFalse(self.keep.exists())
        self.assertEqual(_sha(self.src), self.digest)

    def test_review_reports_each_size_and_rejects_mismatched_sizes(self):
        group, = dup.review(self.project)['groups']
        self.assertEqual([row['size'] for row in group['copies']],
                         [self.keep.stat().st_size, self.src.stat().st_size])
        # Same filename and stale matching fingerprints, but different sizes.
        request = self.deletion()
        self.src.write_bytes(b'original media plus one')
        self.paths[str(self.src.relative_to(self.project))]['stat'] = _stat(self.src)
        atomic_json(self.notes/'state.json',dict(paths=self.paths))
        self.assertEqual(dup.review(self.project)['groups'], [])
        with self.assertRaisesRegex(ValueError, 'file list changed'):
            dup.change(self.project, request)
        self.assertEqual(self.src.read_bytes(), b'original media plus one')

    def test_forged_digest_cannot_delete_different_content(self):
        self.src.write_bytes(b'different data')
        self.paths[str(self.src.relative_to(self.project))]['stat'] = _stat(self.src)
        atomic_json(self.notes/'state.json',dict(paths=self.paths))
        with self.assertRaisesRegex(ValueError,'no longer match'):
            dup.change(self.project, self.deletion())
        self.assertEqual(self.src.read_bytes(), b'different data')

    def test_original_disappears_during_last_check(self):
        def disconnect():
            if list(self.folder.glob('*.bin')):
                self.keep.rename(self.keep.with_suffix('.offline'))
        with self.assertRaises(OSError):
            dup.change(self.project,self.deletion(),disconnect)
        self.assertEqual(_sha(self.src), self.digest)

    def test_original_replaced_after_comparison(self):
        def replace():
            if list(self.folder.glob('*.bin')):
                self.keep.write_bytes(b'changed media!')
        with self.assertRaises(ValueError):
            dup.change(self.project,self.deletion(),replace)
        self.assertEqual(_sha(self.src),self.digest)

    def test_crash_just_before_unlink_restores_duplicate(self):
        unlink = Path.unlink
        def interrupt(path, *args, **kwargs):
            if path.suffix == '.bin':
                raise failure
            return unlink(path,*args,**kwargs)
        for failure in (KeyboardInterrupt, OSError):
            with self.subTest(failure=failure):
                with patch.object(Path,'unlink',interrupt), self.assertRaises(failure):
                    dup.change(self.project, self.deletion())
                with _lock(self.notes):
                    dup.recover_locked(self.project)
                self.verify()
                self.assertEqual(self.deletion()['selected'], ['copy'])

    def test_ordinary_exception_on_second_unlink_settles_first_copy_only(self):
        self.add_recopies(['third','fourth'])
        request = self.deletion(['copy','third'])
        unlink = Path.unlink
        def interrupt(path,*args,**kwargs):
            if path.suffix=='.bin':
                journal=json.loads((self.folder/'cleanup.json').read_text())
                if path.stem == journal['items'][1]['id']:
                    raise OSError('Interrupted')
            return unlink(path,*args,**kwargs)
        with patch.object(Path,'unlink',interrupt), self.assertRaises(OSError):
            dup.change(self.project,request)
        self.assertFalse((self.folder/'cleanup.json').exists())
        self.assertEqual(self.redirects(),{'copy':'keeper'})
        self.assert_removed_only({'copy'},restored={'third'})

    def test_reoccupied_path_after_state_write_preserves_new_media_and_old_id(self):
        with patch.object(dup, '_catalog', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            dup.change(self.project, self.deletion())
        self.src.write_bytes(b'new recording')
        # Preserve the retired asset ID. A same-name file makes a manual path hint ambiguous.
        self.assertEqual(dup.review(self.project)['redirects'], [])
        self.assertEqual(self.redirects(), {'copy':'keeper'})
        self.assertEqual(self.src.read_bytes(), b'new recording')
        self.assertEqual(_sha(self.keep), self.digest)

    def test_crash_after_unlink_republishes_catalog(self):
        with patch.object(dup,'_catalog',side_effect=OSError), self.assertRaises(OSError):
            dup.change(self.project,self.deletion())
        # The state file was already published before SQL rolled back.
        self.assertNotIn(str(self.src.relative_to(self.project)),json.loads((self.notes/'state.json').read_text())['paths'])
        self.assertEqual(len(dup.review(self.project)['redirects']),1)
        self.assertEqual(self.redirects(),{'copy':'keeper'})
        with _lock(self.notes):
            dup.recover_locked(self.project)
            dup.recover_locked(self.project)
        self.assertFalse(self.src.exists())
        self.paths.pop(str(self.src.relative_to(self.project)))
        self.verify()
        self.assertEqual(len(json.loads((self.notes/'catalog.json').read_text())['assets']),1)

    def test_multiple_recopies_and_missing_earliest(self):
        extra = self.project/'20261214/Card 3/media.MP4'
        extra.parent.mkdir(parents=True)
        extra.write_bytes(self.src.read_bytes())
        self.paths[str(extra.relative_to(self.project))] = dict(next(iter(self.paths.values())),
                                                               asset_id='third',stat=_stat(extra))
        atomic_json(self.notes/'state.json',dict(paths=self.paths))
        request = self.deletion()
        saved = self.keep.rename(self.keep.with_suffix('.offline'))
        with self.assertRaises(ValueError):
            dup.change(self.project,request)
        self.assertTrue(extra.exists() and self.src.exists())
        saved.rename(self.keep)
        self.paths[str(self.keep.relative_to(self.project))]['stat'] = _stat(self.keep)
        atomic_json(self.notes/'state.json',dict(paths=self.paths))
        self.assertEqual(dup.change(self.project,self.deletion()),2)
        self.assertFalse(extra.exists() or self.src.exists())
        self.assertEqual(_sha(self.keep),self.digest)
