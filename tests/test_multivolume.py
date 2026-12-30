"""Local-folder multi-primary cache/reconnect/recovery tests. No disks or model inference."""
import copy
import http.client
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes.multivolume import MultiVolumeLibrary
from ditnotes.catalog_index import build
from ditnotes.server import create_server


class FakeBackend:
    def __init__(self,*args,**kwargs):pass
    def readiness(self):return {'ready':False}
    def close(self):pass


class MultiVolumeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name).resolve()
        self.shared=self.base/'shared';self.shared.mkdir();self.connected={'old':True,'annex':True};self.uuid={'old':'OLD-UUID','annex':'ANNEX-UUID'}
        profiles={}
        for pid in ['old','annex']:
            mount=self.base/pid;project=mount/'Ingests';project.mkdir(parents=True)
            (project/'clip.mp4').write_bytes((pid+' media').encode());notes=project/'_DIT_NOTES';notes.mkdir();(notes/'frame.jpg').write_bytes((pid+' preview').encode())
            asset={'id':'same-asset','content_id':'same-content','name':'clip.mp4','relative_path':'clip.mp4','media_url':'/media/clip.mp4','original_url':'/media/clip.mp4','poster_url':'/notes/frame.jpg','highlights':[{'seconds':0,'note':pid+' image','image_url':'/notes/frame.jpg'}],'transcript':[{'start':0,'end':2,'text':pid+' spoken words'}]}
            documents=[{'id':'same-doc','assetId':'same-asset','contentId':'same-content','title':'clip.mp4','path':'clip.mp4','kind':'speech','text':pid+' spoken words','seconds':0,'embed':True}]
            catalog={'project':{'id':pid+'-project','name':pid},'assets':[asset],'search_projection':{'documents':documents}}
            build(project,catalog,lambda action,values,query:{'vectors':[[.1]*384 for _ in values]}, {'text':'text-v1','clip':'clip-v1','reranker':'rerank-v1'})
            profiles[pid]={'id':pid,'label':'ThunderBlade' if pid=='old' else 'ThunderBlade Annex','volume_uuid':self.uuid[pid],'volume_mount':str(mount),'ingest_folder':'Ingests','project_root':str(project),'backup':{'current_set':'B001','sets':{}}}
        self.registry={'schema':1,'shoot_id':'shoot1','name':'Field shoot','active_primary':'annex','profiles':profiles,'revision':4,'pending_cutover':None,'history':[]}
        (self.shared/'shoot.json').write_text(json.dumps(self.registry))
        self.library=MultiVolumeLibrary(self.shared,probe=self.probe);self.addCleanup(self.library.close)
    def probe(self,path):
        pid=Path(path).name
        if not self.connected[pid]:raise OSError('Disconnected')
        return {'uuid':self.uuid[pid],'mount':str(path),'physical':[pid],'filesystem':'apfs'}
    def project(self,pid):return Path(self.registry['profiles'][pid]['project_root'])
    def request(self,server,method,path,body=None,headers=None):
        connection=http.client.HTTPConnection(*server.server_address,timeout=5)
        headers={**({'Content-Type':'application/json'} if body is not None else {}),**(headers or {})}
        connection.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers)
        response=connection.getresponse();status=response.status;payload=response.read();connection.close();return status,payload
    def server(self,project=None):
        tool=self.base/'tool';tool.mkdir(exist_ok=True)
        with patch('ditnotes.server.SearchBackend',FakeBackend):server=create_server(project or self.project('annex'),0,tool,shoot_library=self.library)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def cleanup():server.shutdown();server.server_close();thread.join(3)
        self.addCleanup(cleanup);return server
    def test_duplicate_diagnostic_checks_only_requested_day_and_drive(self):
        for pid in ('old','annex'):
            day=self.project(pid)/'20261201'
            day.mkdir()
            (day/'camera.LRF').write_bytes(b'preview')
        (self.project('old')/'20261201/second.LRF').write_bytes(b'preview')
        server=self.server()
        def check(pid):
            return self.request(server,'POST',f'/primaries/{pid}/api/diagnostics/duplicates',
                                dict(action='check',folder='20261201'),
                                {'Origin':f'http://127.0.0.1:{server.server_port}'})
        for pid,count in [('old',1),('annex',0)]:
            code,raw=check(pid)
            self.assertEqual(code,200,raw)
            self.assertEqual(json.loads(raw.splitlines()[-1])['result']['exact_copies'],count)
        self.connected['old']=False
        self.assertEqual(check('old')[0],409)

    def test_reconnect_previous_paired_drive_only_for_cleanup(self):
        from ditnotes.multivolume import PremiereCleanup
        from ditnotes.premiere_bridge import PremiereBridge
        import sqlite3
        from contextlib import closing
        project = self.project('old')
        notes = project/'_DIT_NOTES'
        (notes/'current.json').unlink()
        asset = dict(id='first', name='clip.mp4', relative_path='clip.mp4',
                     duration=8, content_id='a'*64, kind='video', retired_ids=['second'])
        (notes/'catalog.json').write_text(json.dumps(dict(project=dict(id='old-project'),assets=[asset])))
        self.library.refresh()
        monitor = PremiereCleanup(self.library, 'annex')
        monitor.tick()
        self.assertFalse(monitor.workers)
        bridge = PremiereBridge(project)
        bridge.prepare(project/'Field.prproj')
        monitor.tick()
        self.assertFalse((bridge.exchange/'request.json').exists())
        with closing(sqlite3.connect(notes/'project.sqlite3')) as db:
            db.execute('CREATE TABLE premiere_redirects(asset TEXT,content TEXT,relative_path TEXT,keeper TEXT)')
            db.execute('INSERT INTO premiere_redirects VALUES(?,?,?,?)',('second', 'a'*64, 'copy.mp4', 'first'))
            db.execute("INSERT INTO premiere_bridge_meta VALUES('redirect_refresh','1')")
            db.commit()
        self.connected['old'] = False
        monitor.tick()
        self.assertFalse((bridge.exchange/'request.json').exists())
        self.connected['old'] = True
        monitor.tick()
        self.assertFalse(self.library.errors)
        op = json.loads((bridge.exchange/'request.json').read_text())['redirect_request']
        self.assertEqual(op['assets'][0]['native_aliases'], [
            dict(asset_id='second',relative_path='copy.mp4',redirect=True)])
        receipt = {k:op[k] for k in ('protocol','project_id','operation_id','desired_hash','native_project_path')}
        receipt.update(status='saved',readback=dict(native_project_guid='old-guid',
            assets=[dict(asset_id='first',path=str(project/'clip.mp4'))]))
        (bridge.exchange/'receipt.json').write_text(json.dumps(receipt))
        PremiereCleanup(self.library, 'annex').tick()
        self.assertFalse(self.library.errors)
        self.assertEqual(bridge.status()['saved_revision'], 1)
        self.assertEqual(self.library.registry()['active_primary'],'annex')

    def test_cross_primary_transcript_search_and_scoped_chat(self):
        from ditnotes.multivolume import _chat_speech
        self.library.refresh()
        camera = copy.deepcopy(self.library._snapshot('old'))
        mic = copy.deepcopy(self.library._snapshot('annex'))
        camera['catalog']['assets'][0].update(duration=10,kind='video',recording_day='2026-12-24',
            timecode_audio=dict(kind='ltc',clock=100))
        mic['catalog']['assets'][0].update(duration=20,kind='audio',recording_day='2026-12-24',
            name='TX1.wav',timecode_audio=dict(kind='wave',clock=103))
        self.connected['annex']=False
        with patch.object(self.library,'_snapshot',side_effect={'old':camera,'annex':mic}.get):
            catalog, vectors = self.library._shoot_pair(with_vectors=True)
            docs = catalog['search_projection']['documents']
            matches = [d for d in docs if d['assetId']=='old::same-asset' and d['text']=='annex spoken words']
            row, = matches
            self.assertEqual(row['seconds'],3)
            self.assertEqual({d['id'] for d in docs}, {v['document_id'] for v in vectors['vectors']})
            scoped = _chat_speech(camera, 'old', catalog, vectors)
            self.assertEqual(scoped['catalog']['assets'][0]['combined_transcript'][1]['start'], 3)
            self.assertEqual({d['assetId'] for d in scoped['catalog']['search_projection']['documents']}, {'same-asset'})
            self.assertIn(row['original_document_id'],{v['document_id'] for v in scoped['vectors']['vectors']})
            self.assertNotIn('combined_transcript', camera['catalog']['assets'][0])
            mic['vectors']['revision']['text']='different'
            incompatible = self.library.vectors()
            self.assertTrue(incompatible['partial'])
            self.assertNotIn(row['id'], {v['document_id'] for v in incompatible['vectors']})

    def test_late_annex_mic_preserves_word_cuts_search_and_offline_playback_rows(self):
        from ditnotes.audio_timecode import match_audio
        from ditnotes.combined_transcript import add_combined_transcripts
        from ditnotes.multivolume import _chat_speech
        from tests.test_premiere_transcript import track

        def asset(name, clock, duration, kind, transcript=()):
            return dict(id=name, content_id=name, name=name, relative_path=name,
                        kind='audio' if kind=='wave' else 'video', duration=duration,
                        recording_day='2026-12-24', timecode_audio=dict(kind=kind,clock=clock),
                        transcript=list(transcript))

        def publish(pid, assets):
            docs = [dict(id=a['id']+'-speech', assetId=a['id'], contentId=a['content_id'],
                         path=a['relative_path'], kind='speech', text=row['text'], embed=True)
                    for a in assets for row in a.get('combined_transcript',a['transcript'])]
            catalog = dict(project=dict(id=pid+'-project'), assets=assets,
                           search_projection=dict(documents=docs))
            build(self.project(pid),catalog,lambda action,values,query:{'vectors':[[.1]*384 for _ in values]},
                  dict(text='text-v1',clip='clip-v1',reranker='rerank-v1'))
            self.library.refresh(pid)

        # One sentence on a rolling TX1 crosses two adjacent camera takes.
        notes = self.project('old')/'_DIT_NOTES'
        result = notes/'.objects/TX1.wav/profile/result.json'
        result.parent.mkdir(parents=True)
        result.write_text(json.dumps({'tracks':[track()]}))
        mic = asset('TX1.wav',100,20,'wave',[dict(start=10,end=12,text='Sea ice, changes.')])
        mic['result_url'] = '/notes/.objects/TX1.wav/profile/result.json'
        cameras = [asset('A.mov',106,5,'ltc'),asset('B.mov',111,5,'ltc')]
        local = [*cameras,mic]
        match_audio(local)
        add_combined_transcripts(local,notes)
        self.assertEqual([a['combined_transcript'][0]['text'] for a in cameras],['Sea ice,','changes.'])
        publish('old',local)
        self.connected['old'] = False
        late = asset('TX2.wav',110.5,3,'wave')
        for speech in ([], [dict(start=.7,end=1.1,text='Overlapping reply.')]):
            late['transcript'] = speech
            publish('annex',[late])
            shoot,vectors = self.library._shoot_pair(with_vectors=True)
            a,b = shoot['assets'][:2]
            self.assertEqual([r['text'] for r in a['combined_transcript']],['Sea ice,'])
            rows = [r for r in b['synced_transcript'] if r['sourceId']=='old::TX1.wav']
            self.assertEqual([r['text'] for r in rows],['changes.'])
            self.assertAlmostEqual(rows[0]['start'],.2)
            self.assertEqual(len(b['combined_transcript']),1+len(speech))
            docs = [d for d in shoot['search_projection']['documents'] if d['assetId']==b['id']]
            self.assertEqual({d['text'] for d in docs},{'changes.',*(r['text'] for r in speech)})
            self.assertTrue({d['id'] for d in docs} <= {v['document_id'] for v in vectors['vectors']})
            old = self.library._snapshot('old')
            scoped = _chat_speech(old,'old',shoot,vectors)
            self.assertEqual(scoped['catalog']['assets'][1]['combined_transcript'],b['combined_transcript'])
            self.assertEqual(len(old['catalog']['assets'][1]['synced_audio']),1)

    def test_premiere_uses_only_linked_external_originals(self):
        from ditnotes.premiere_audio import inventory_provider
        from ditnotes.premiere_bridge import build_snapshot
        from ditnotes.project_store import ProjectStore
        from ditnotes.catalog_index import Snapshots
        for pid,kind,clock in [('old','ltc',100),('annex','wave',101)]:
            notes = self.project(pid)/'_DIT_NOTES'
            (notes/'current.json').unlink()
            name = 'TX02.wav' if pid=='annex' else 'clip.mp4'
            (self.project(pid)/name).write_bytes(b'sample')
            asset = dict(id='source',name=name,relative_path=name,duration=20,
                         content_id='hash-'+pid,recording_day='2026-12-23',
                         kind='audio' if kind=='wave' else 'video',timecode_audio=dict(kind=kind,clock=clock))
            assets = [asset]
            if pid=='annex':
                assets.append(dict(asset,id='unused',relative_path='other.wav',recording_day='2026-12-25'))
            (notes/'catalog.json').write_text(json.dumps(dict(project=dict(id=pid+'-project'),assets=assets)))
        self.library.refresh()
        project = self.project('old')
        catalog = inventory_provider(Snapshots(project).inventory,self.library,'old')
        with ProjectStore(project/'_DIT_NOTES/project.sqlite3','old-project') as store:
            snapshot = build_snapshot(project,catalog(),store)
            self.assertEqual(len(snapshot['assets']),2)
            self.assertEqual(snapshot['synced_takes'][0]['mics'][0]['asset_id'],'annex::source')
            self.assertIn(str(self.project('annex')/'TX02.wav'),[a['path'] for a in snapshot['assets']])
            self.connected['annex']=False
            self.assertNotIn('synced_takes',build_snapshot(project,catalog(),store))
            self.connected['annex']=True
            self.assertEqual(snapshot,build_snapshot(project,catalog(),store))

    def test_cross_audio_background_restart_and_invalidation(self):
        for pid, kind, clock in [('old','embedded',100), ('annex','wave',101)]:
            notes = self.project(pid)/'_DIT_NOTES'
            (notes/'current.json').unlink()
            asset = dict(id='source',name='clip.mp4',relative_path='clip.mp4',duration=20,
                         content_id='hash-'+pid,recording_day='2026-12-23',
                         kind='audio' if kind=='wave' else 'video',timecode_audio=dict(kind=kind,clock=clock),
                         transcript=[dict(start=5,end=7,text=pid+' recorded.')])
            (notes/'catalog.json').write_text(json.dumps(dict(project=dict(id=pid+'-project'),assets=[asset])))
        def camera(library):
            return next(a for a in library.catalog()['assets'] if a['primary_id']=='old')
        started, finish = threading.Event(), threading.Event()
        def compare(*args):
            started.set()
            finish.wait(4)
            return dict(status='offset',correction_seconds=.125,
                        points=[dict(camera_seconds=t,correction_seconds=.125,score=11) for t in (2,9)])
        with patch('ditnotes.audio_alignment.compare_audio',side_effect=compare) as measure:
            self.library.refresh()
            self.assertTrue(started.wait(2))
            before = self.library.catalog()['catalog_revision']
            self.assertNotIn('synced_audio',camera(self.library))
            self.assertEqual(camera(self.library)['audio_candidates'][0]['offset_seconds'],1)
            finish.set()
            self.library._audio_worker.join(5)
            self.assertNotEqual(self.library.catalog()['catalog_revision'],before)
            corrected = camera(self.library)
            self.assertEqual(corrected['synced_audio'][0]['offset_seconds'],1.125)
            self.assertEqual(corrected['combined_transcript'][1]['start'],6.125)
            self.connected['annex']=False
            restarted=MultiVolumeLibrary(self.shared,probe=self.probe);self.addCleanup(restarted.close)
            self.assertEqual(camera(restarted)['synced_audio'],corrected['synced_audio'])
            self.assertEqual(restarted.cross_audio_revision,self.library.cross_audio_revision)
            self.connected['annex']=True
            restarted.refresh()
            restarted._audio_worker.join(5)
            measure.assert_called_once()
            restarted._snapshot('annex')['catalog']['assets'][0]['content_id']='new'
            self.assertNotIn('synced_audio',camera(restarted))
            self.assertEqual(camera(restarted)['audio_candidates'][0]['offset_seconds'],1)
            restarted._snapshot('annex')['catalog']['assets'][0]['content_id']='hash-annex'
            restarted._snapshot('old')['catalog']['assets'][0]['audio_overrides']={'annex::source':2}
            self.assertEqual(camera(restarted)['synced_audio'][0]['offset_seconds'],2)

    def test_osmo_preview_stays_on_selected_primary(self):
        for pid in ['old','annex']:
            project=self.project(pid)
            (project/'hut.OSV').write_bytes(b'raw')
            (project/'hut.LRF').write_bytes(pid.encode())
            notes=project/'_DIT_NOTES'
            (notes/'current.json').unlink()
            asset=dict(id='hut',name='hut.OSV',relative_path='hut.OSV',media_url='/media/hut.OSV',
                       projection='dji-dual-fisheye',kind='video',duration=5,highlights=[],transcript=[])
            (notes/'catalog.json').write_text(json.dumps(dict(project=dict(id=pid+'-project'),assets=[asset])))
        self.library.refresh()
        server=self.server()
        assets=self.library.catalog()['assets']
        self.assertEqual(len(assets),2)
        for a in assets:
            self.assertEqual(a['projection'],'dji-dual-fisheye')
            self.assertEqual(self.request(server,'GET',a['media_url']+'?osmo=proxy'),(200,a['primary_id'].encode()))
        self.connected['old']=False
        self.assertNotEqual(self.request(server,'GET','/primaries/old/media/hut.OSV?osmo=proxy')[0],200)

    def test_browse_shows_tag_changes_before_background_cache_finishes(self):
        server = self.server()
        def browse(etag=''):
            connection = http.client.HTTPConnection(*server.server_address,timeout=5)
            try:
                connection.request('GET','/api/shoot/browse',headers={'If-None-Match':etag})
                response = connection.getresponse()
                self.assertEqual(response.status,200)
                return json.loads(response.read())['by_primary']['annex'], response.getheader('ETag')
            finally:
                connection.close()
        with patch.object(self.library,'schedule_refresh'):
            initial, etag = browse()
            self.assertFalse(initial['tags'])
            status, _ = self.request(server,'POST','/primaries/annex/api/asset-tags',
                dict(base_revision=0,content_id='same-content',tags=['Hut']))
            self.assertEqual(status,200)
            tagged, etag = browse(etag)
            self.assertEqual(tagged['tags'][0]['contents'],['annex::same-content'])
            status, _ = self.request(server,'POST','/primaries/annex/api/tags/manage',
                dict(base_revision=tagged['tag_revision'],action='delete',tag_id=tagged['tags'][0]['id']))
            self.assertEqual(status,200)
            cleaned, _ = browse(etag)
            self.assertEqual(cleaned['tags'],[])
            self.assertGreater(cleaned['tag_revision'],tagged['tag_revision'])
            self.assertFalse(self.library.cached('annex')['browse']['tags'])

    def test_manual_people_are_scoped_live_and_offline_before_reindex(self):
        server = self.server()
        path = '/primaries/old/api/people/'
        with patch.object(self.library, 'schedule_refresh'):
            status, body = self.request(server, 'POST', path+'assign',
                                        dict(content_id='same-content', name='Jo'))
            self.assertEqual(status, 200, body)
            pid = json.loads(body)['person_id']
            person, = self.library.browse()['people']
            self.assertEqual(person['id'], 'old::'+pid)
            self.assertEqual(person['contents'], ['old::same-content'])
            self.assertEqual(person['manual_contents'], person['contents'])
            self.assertFalse(person['visible_contents'] or person['heard_contents'])
            self.assertFalse(self.library.people({'content_id':['annex::same-content']})['people'])
            self.assertEqual(self.library.people({'content_id':['old::same-content']})['people'][0]['id'], person['id'])
            self.library.refresh('old')
            self.connected['old'] = False
            status, body = self.request(server, 'POST', path+'unassign', dict(content_id='same-content', person_id=pid))
            self.assertEqual(status, 409, body)
            local = self.library.cached_api('old', '/api/catalog')
            self.assertTrue(local['readonly'])
            docs = local['search_projection']['documents']
            self.assertEqual([d['personIds'] for d in docs if d['kind']=='person'], [[pid]])
            catalog, vectors = self.library._shoot_pair(with_vectors=True)
            credit, = [d for d in catalog['search_projection']['documents'] if d['kind']=='person']
            self.assertEqual(credit['subjectId'], person['id'])
            self.assertEqual(credit['personIds'], [person['id']])
            self.assertEqual(credit['personNames'], ['Jo'])
            self.assertFalse(credit['available'])
            self.assertEqual(len(vectors['vectors']), 2)
            self.connected['old'] = True
            status, body = self.request(server, 'POST', path+'unassign', dict(content_id='same-content', person_id=pid))
            self.assertEqual(status, 200, body)
            self.assertFalse(self.library.people({'content_id':['old::same-content']})['people'])
            self.library.refresh('old')
            self.assertFalse(any(d['kind']=='person' for d in self.library.catalog()['search_projection']['documents']))

    def test_offline_manual_rename_and_removal_replace_stale_search_rows(self):
        from ditnotes.search_projection import manual_person_document
        from ditnotes.multivolume import _shoot_documents
        asset = dict(id='a', name='clip.mp4')
        person = dict(id='p', name='Jo', notes='Guide', manual_contents=['a'])
        credit = manual_person_document(asset, person, [])
        note = dict(credit, id='a:person-note:p', kind='operator', source='operator_person_note',
                    text='Guide', embed=True)
        catalog = dict(assets=[asset], search_projection=dict(edit_revision=1, documents=[credit,note]))
        cached = dict(catalog=catalog, state=dict(edit_revision=2), people=dict(people=[person]))
        person['name'] = 'Jordan'
        result = list(_shoot_documents(cached))
        self.assertEqual(len(result), 2)
        self.assertTrue(all(d['personNames']==['Jordan'] for d in result))
        self.assertEqual(next(d for d in result if d['kind']=='person')['text'], 'Jordan')
        person['manual_contents'] = []
        self.assertEqual(list(_shoot_documents(cached)), [])

    def test_unpublished_tag_edits_replace_stale_search_labels_without_touching_evidence(self):
        from ditnotes.multivolume import _shoot_documents
        old = dict(contentId='c',assetId='a',tagNames=['Typoo'],tagIds=['id'],personIds=['guide'])
        docs = [dict(old,id='a:file',kind='file',text='clip.mp4'),
                dict(old,id='a:tags',kind='tag',text='Typoo')]
        state = dict(edit_revision=6,asset_tags=[dict(content_id='c',id='id',name='Ice',group_name='Color')])
        cached = dict(state=state,catalog=dict(assets=[dict(id='a',content_id='c',name='clip.mp4')],
                           search_projection=dict(edit_revision=5,documents=docs)))
        result = list(_shoot_documents(cached))
        self.assertEqual(len(result),2)
        self.assertEqual(result[1]['text'],'Color: Ice')
        self.assertEqual(result[1]['personIds'],['guide'])
        self.assertNotIn('Typoo',json.dumps(result))
        state['asset_tags'] = []
        self.assertEqual(list(_shoot_documents(cached)),[dict(docs[0],tagIds=[],tagNames=[])])
        self.assertEqual(docs[1]['text'],'Typoo')

    def test_grouped_tags_across_drives_keep_local_ids_and_latest_offline_edits(self):
        from ditnotes.project_store import ProjectStore
        def store(pid):
            return ProjectStore(self.project(pid)/'_DIT_NOTES/project.sqlite3', pid+'-project')
        ids = {}
        for pid in ('old', 'annex'):
            with store(pid) as s:
                tag = s.set_asset_tags('same-content', ['Ice'], 0)['tags'][0]
                s.manage_tags(dict(action='create_group',name='Location',base_revision=s.tag_revision))
                group = s.tag_groups()[0]['id']
                s.manage_tags(dict(action='move',tag_id=tag['id'],group_id=group,base_revision=s.tag_revision))
                ids[pid] = tag['id'], group
        self.library.refresh()
        combined = self.library.browse()
        self.assertEqual(combined['revision'],self.library.browse()['revision'])
        self.connected['old'] = False
        self.assertNotEqual(combined['revision'],self.library.browse()['revision'])
        self.connected['old'] = True
        self.assertEqual(len(combined['tag_groups']),1)
        self.assertEqual(len(combined['tags']),1)
        self.assertEqual(combined['tags'][0]['group_id'], combined['tag_groups'][0]['id'])
        self.assertEqual(combined['tags'][0]['contents'],['annex::same-content','old::same-content'])
        for pid, (tid, gid) in ids.items():
            local = combined['by_primary'][pid]
            self.assertEqual(local['tag_revision'],2)
            self.assertEqual(local['tag_groups'],[dict(id=gid,name='Location')])
            self.assertEqual(local['tags'][0]['id'],tid)
            self.assertEqual(local['tags'][0]['group_id'],gid)
            self.assertEqual(local['tags'][0]['contents'],[pid+'::same-content'])
        before = self.library.catalog()
        with store('old') as s:
            s.manage_tags(dict(action='rename_group',group_id=ids['old'][1],name='Team',base_revision=s.tag_revision))
        self.library.refresh('old')
        self.assertEqual(len(self.library.browse()['tags']),2)
        self.assertNotEqual(combined['revision'],self.library.browse()['revision'])
        with store('old') as s:
            s.manage_tags(dict(action='rename',tag_id=ids['old'][0],name='Divers',base_revision=s.tag_revision))
        self.library.refresh('old')
        self.connected['old'] = False
        latest = self.library.catalog()
        self.assertNotEqual(before['catalog_revision'],latest['catalog_revision'])
        docs = latest['search_projection']['documents']
        self.assertEqual(sorted(d['text'] for d in docs if d['kind']=='tag'),['Location: Ice','Team: Divers'])
        self.assertTrue(all(d['tagNames']==['Divers'] for d in docs if d['primary_id']=='old'))
        cached = self.library.cached_api('old','/api/asset-tags',dict(content_id=['same-content']))
        self.assertEqual(cached['tag_revision'],4)
        self.assertEqual(cached['tags'],[dict(id=ids['old'][0],name='Divers',group_name='Team',group_id=ids['old'][1])])
        self.assertTrue(cached['readonly'])
        self.connected['old'] = True
        with store('old') as s:
            s.manage_tags(dict(action='delete',tag_id=ids['old'][0],base_revision=s.tag_revision))
        self.library.refresh('old')
        self.connected['old'] = False
        self.assertEqual(self.library.browse()['by_primary']['old']['tags'],[])
        self.assertEqual(len(self.library.browse()['tag_groups']),2)
        docs = self.library.catalog()['search_projection']['documents']
        self.assertEqual([d['text'] for d in docs if d['kind']=='tag'],['Location: Ice'])
        self.assertFalse(any(d['tagNames'] for d in docs if d['primary_id']=='old'))
        self.assertEqual(len(self.library.vectors()['vectors']),2)

    def test_metadata_snapshot_preserves_tags_people_and_original_database(self):
        from ditnotes.project_store import ProjectStore
        import sqlite3
        guard=patch('ditnotes.sqlite_safety.require_safe_sqlite');guard.start();self.addCleanup(guard.stop)
        db=self.project('old')/'_DIT_NOTES/project.sqlite3'
        with ProjectStore(db,'old-project') as store:
            store.set_asset_tags('same-content',['Life on station'],0)
            store.add_annotation('same-content','Operator note')
            face=store.assign_face('same-content',0,None,'fixture',.4,bbox=[.1,.1,.4,.4],crop_ref='/notes/frame.jpg')['face_id']
            store.name_face(face,'Operator label')
        with sqlite3.connect(db) as connection:before=connection.execute('SELECT operation,payload FROM audit ORDER BY rowid').fetchall()
        self.library.refresh('old');self.connected['old']=False
        state=self.library.cached_api('old','/api/metadata')
        self.assertEqual(state['annotations'][0]['text'],'Operator note')
        self.assertEqual(state['asset_tags'][0]['name'],'Life on station')
        people=self.library.people()['people'];self.assertEqual(people[0]['name'],'Operator label')
        self.assertTrue(people[0]['id'].startswith('old::'));self.assertEqual(people[0]['appearances'][0]['content_id'],'old::same-content')
        self.assertEqual(people[0]['face_samples'][0]['crop_ref'],'/primaries/old/notes/frame.jpg')
        offline=self.library.cached_api('old','/api/people/review',{'content_id':['same-content']})
        self.assertTrue(offline['summary'])
        self.assertEqual(offline['people'][0]['id'], people[0]['original_person_id'])
        self.assertEqual(self.library.cached_api('old','/api/people/review',{'content_id':['other']})['people'],[])
        self.assertTrue(self.library.people({'summary':['1']})['summary'])
        self.assertEqual(self.library.people({'person_id':[people[0]['id']]})['people'],people)
        self.assertEqual(self.library.people({'person_id':['other::'+people[0]['original_person_id']]})['people'],[])
        self.assertEqual(self.library.people({'content_id':['old::same-content']})['people'],people)
        self.assertEqual(self.library.people({'content_id':['same-content']})['people'],[])
        with sqlite3.connect(db) as connection:self.assertEqual(connection.execute('SELECT operation,payload FROM audit ORDER BY rowid').fetchall(),before)
    def test_cached_preview_and_source_notes_symlinks_fail_closed(self):
        self.library.refresh('old')
        notes=self.project('old')/'_DIT_NOTES';notes.rename(self.project('old')/'saved-notes');notes.symlink_to(self.project('old')/'saved-notes',target_is_directory=True)
        self.assertFalse(self.library.available('old'));self.library.refresh('old')
        self.assertEqual(self.library.cached('old')['catalog']['assets'][0]['name'],'clip.mp4')
    def test_offline_transition_changes_catalog_revision_but_keeps_vector_ids(self):
        self.library.refresh();before=self.library.catalog()['catalog_revision'];ids={r['document_id'] for r in self.library.vectors()['vectors']}
        self.connected['old']=False
        self.assertNotEqual(self.library.catalog()['catalog_revision'],before)
        self.assertEqual({r['document_id'] for r in self.library.vectors()['vectors']},ids)
    def test_legacy_raw_catalogue_retains_transcript_search_documents(self):
        import shutil
        notes=self.project('old')/'_DIT_NOTES';raw=json.loads((notes/'.catalogs'/json.loads((notes/'current.json').read_text())['catalog_revision']/'catalog.json').read_text());raw.pop('search_projection')
        (notes/'current.json').unlink();shutil.rmtree(notes/'.catalogs');(notes/'catalog.json').write_text(json.dumps(raw))
        self.library.refresh('old');docs=self.library.catalog()['search_projection']['documents']
        self.assertTrue(any(row['text']=='old spoken words' and row['kind']=='speech' for row in docs))
    def test_duplicate_content_on_two_primaries_has_distinct_assets_docs_and_vectors(self):
        self.library.refresh();catalog=self.library.catalog();vectors=self.library.vectors()
        self.assertEqual({a['id'] for a in catalog['assets']},{'old::same-asset','annex::same-asset'})
        self.assertEqual({a['content_id'] for a in catalog['assets']},{'old::same-content','annex::same-content'})
        self.assertEqual({d['id'] for d in catalog['search_projection']['documents']},{'old::same-doc','annex::same-doc'})
        self.assertEqual({v['document_id'] for v in vectors['vectors']},{'old::same-doc','annex::same-doc'})
        self.assertEqual(vectors['catalog_revision'],catalog['catalog_revision'])
        self.assertEqual({a['original_relative_path'] for a in catalog['assets']},{'clip.mp4'})
    def test_offline_old_volume_remains_searchable_with_cached_preview(self):
        self.library.refresh();self.connected['old']=False;self.library.refresh()
        old=next(a for a in self.library.catalog()['assets'] if a['primary_id']=='old')
        self.assertFalse(old['available']);self.assertEqual(old['transcript'][0]['text'],'old spoken words')
        image=self.library.resolve_image(old['poster_url']);self.assertEqual(image.read_bytes(),b'old preview')
        root=self.library.cached('old')['root'];self.assertFalse(list(root.rglob('*.mp4')));self.assertFalse(list(root.rglob('*.sqlite3')))
    def test_same_name_wrong_uuid_never_exposes_live_media_or_writes(self):
        server=self.server();self.uuid['old']='WRONG-UUID'
        code,_=self.request(server,'GET','/primaries/old/media/clip.mp4');self.assertNotEqual(code,200)
        code,payload=self.request(server,'POST','/primaries/old/api/annotation',{'content_id':'same-content','text':'must not save'})
        self.assertEqual(code,409);self.assertFalse((self.project('old')/'_DIT_NOTES/project.sqlite3').exists())
        code,body=self.request(server,'GET','/api/shoot/catalog');self.assertEqual(code,200);self.assertEqual(len(json.loads(body)['assets']),2)
    def test_root_background_workers_refuse_a_replaced_primary(self):
        server=self.server()
        self.assertIs(server.metadata,self.library.contexts['annex'].metadata)
        self.uuid['annex']='REPLACEMENT'
        with self.assertRaises(OSError):server.metadata.store()
        with self.assertRaises(OSError):server.premiere_worker.tick()
    def test_reconnect_old_does_not_change_ingest_or_backup_ownership(self):
        before=(self.shared/'shoot.json').read_bytes();self.library.refresh();self.connected['old']=False;self.library.refresh();self.connected['old']=True;self.library.refresh()
        self.assertEqual(self.library.status()['active_primary'],'annex');self.assertEqual((self.shared/'shoot.json').read_bytes(),before)
    def test_source_publish_during_capture_is_not_marked_fully_current(self):
        changed=[]
        def update(phase):
            if phase=='database_copied' and not changed:
                changed.append(True)
                from ditnotes.catalog_index import Snapshots
                catalog=Snapshots(self.project('old')).read();catalog['assets'][0]['name']='new publication.mp4'
                build(self.project('old'),catalog,lambda action,values,query:{'vectors':[[.1]*384 for _ in values]},{'text':'text-v1','clip':'clip-v1','reranker':'rerank-v1'})
        self.library.checkpoint=update;self.library.refresh('old')
        first=self.library.cached('old')
        self.assertEqual(first['catalog']['assets'][0]['name'],'clip.mp4')
        self.assertEqual(first['catalog']['catalog_revision'],first['vectors']['catalog_revision'])
        self.library.checkpoint=lambda phase:None;self.library.refresh('old')
        self.assertEqual(self.library.cached('old')['catalog']['assets'][0]['name'],'new publication.mp4')
    def test_hung_cache_generation_does_not_block_playback_or_clip_notes(self):
        server = self.server()
        entered, resume = threading.Event(), threading.Event()
        def hang(phase):
            if phase == 'database_copied':
                entered.set()
                resume.wait(10)
        self.library.checkpoint = hang
        # The revision now survives restarts. Trigger an actual publication.
        (self.project('old')/'_DIT_NOTES/current.json').touch()
        self.library.last_refresh.clear()
        self.library.schedule_refresh()
        try:
            self.assertTrue(entered.wait(3))
            for route in ['/api/shoot/catalog', '/primaries/annex/media/clip.mp4',
                          '/primaries/annex/api/annotations-state?content_id=same-content']:
                self.assertEqual(self.request(server,'GET',route)[0], 200, route)
            self.assertTrue(self.library.refresh_worker.is_alive())
        finally:
            resume.set()
            self.library.refresh_worker.join(5)

    @patch('ditnotes.sqlite_safety.require_safe_sqlite')
    def test_people_edit_reuses_catalog_until_new_ai_publication(self, _guard):
        from ditnotes.project_store import ProjectStore
        root = self.project('old')
        with ProjectStore(root/'_DIT_NOTES/project.sqlite3', 'old-project') as store:
            face = store.assign_face('same-content', 0, None, 'fixture', .4,
                bbox=[.1,.1,.4,.4], crop_ref='/notes/frame.jpg')['face_id']
            self.library.refresh('old')
            before = self.library.cached('old')
            with patch('ditnotes.multivolume.Snapshots.publication', side_effect=AssertionError):
                store.name_face(face, 'Scientist')
                self.library.refresh('old')
                self.assertEqual(self.library.people()['people'][0]['name'], 'Scientist')
                store.mark_indexed(store.edit_revision)
                self.library.refresh('old')
                after = self.library.cached('old')
                self.assertEqual(after['state']['indexed_edit_revision'], store.edit_revision)
                for name in ('catalog.json', 'vectors.json'):
                    self.assertTrue((before['root']/name).samefile(after['root']/name))
        restarted = MultiVolumeLibrary(self.shared, probe=self.probe)
        self.addCleanup(restarted.close)
        with patch.object(restarted, '_capture', side_effect=AssertionError):
            restarted.refresh('old')
        catalog = copy.deepcopy(after['catalog'])
        catalog['assets'][0]['name'] = 'updated.mp4'
        build(root, catalog, lambda action,values,query: {'vectors':[[.2]*384 for _ in values]},
              {'text':'text-v1','clip':'clip-v1','reranker':'rerank-v1'})
        restarted.refresh('old')
        updated = restarted.cached('old')
        self.assertEqual(updated['catalog']['assets'][0]['name'], 'updated.mp4')
        for name in ('catalog.json', 'vectors.json'):
            self.assertFalse((after['root']/name).samefile(updated['root']/name))

    def test_cache_crash_before_publish_retains_old_complete_generation(self):
        self.library.refresh();old=self.library.cached('old')['catalog'];pointer=(self.library._root('old')/'current.json').read_bytes()
        # Changed ordinary fallback does not supersede a valid sealed publication; edit the source seal via build.
        catalog=copy.deepcopy(old);catalog['assets'][0]['name']='updated.mp4';build(self.project('old'),catalog,lambda action,values,query:{'vectors':[[.1]*384 for _ in values]},{'text':'text-v1','clip':'clip-v1','reranker':'rerank-v1'})
        def fail(phase):
            if phase=='before_cache_publish':raise OSError('Power interrupted')
        self.library.checkpoint=fail
        with self.assertRaises(OSError):self.library.refresh('old')
        self.assertEqual((self.library._root('old')/'current.json').read_bytes(),pointer)
        self.assertEqual(self.library.cached('old')['catalog'],old)
        self.library.checkpoint=lambda phase:None;self.library.refresh('old')
        self.assertEqual(self.library.cached('old')['catalog']['assets'][0]['name'],'updated.mp4')
    def test_cached_and_live_route_traversal_refused(self):
        server=self.server()
        for path in ['/primaries/old/notes/../shoot.json','/primaries/old/media/../shoot.json','/primaries/old/notes/%2e%2e/shoot.json','/primaries/not-known/media/clip.mp4']:
            with self.subTest(path=path):self.assertNotEqual(self.request(server,'GET',path)[0],200)
    def test_bootstrap_library_starts_when_all_volumes_offline(self):
        self.library.refresh();self.connected={'old':False,'annex':False}
        # Missing actual roots do not get recreated under a missing mount.
        shutil.rmtree(self.project('annex'))
        server=self.server(project=self.project('annex'))
        self.assertFalse(self.project('annex').exists());self.assertFalse(hasattr(server,'premiere_worker'))
        code,body=self.request(server,'GET','/api/shoot/catalog');self.assertEqual(code,200);self.assertEqual(len(json.loads(body)['assets']),2)
        code,body=self.request(server,'GET','/primaries/old/api/metadata');self.assertEqual(code,200);self.assertTrue(json.loads(body)['readonly'])
        code,body=self.request(server,'GET','/api/catalog');self.assertEqual(code,200);self.assertFalse(json.loads(body)['available'])
    def test_backup_action_requires_origin_token_and_explicit_old_pair(self):
        self.registry['profiles']['old']['backup']['sets']['B001']={'task_uuid':'11111111-1111-4111-8111-111111111111'}
        (self.shared/'shoot.json').write_text(json.dumps(self.registry));server=self.server()
        code,data=self.request(server,'GET','/api/shoot');shoot=json.loads(data);self.assertEqual(code,200)
        headers={'Origin':'http://127.0.0.1:'+str(server.server_port),'X-Field-Lab-CSRF':shoot['csrf_token']}
        body={'primary_id':'old','set_label':'B001'}
        with patch('deploy.backup_shortcut.run_primary_task',return_value={'requested':True,'verification_certified':False}) as run:
            self.assertEqual(self.request(server,'POST','/api/shoot/backup',body)[0],403)
            wrong={**headers,'Origin':'https://unrelated.example'}
            self.assertEqual(self.request(server,'POST','/api/shoot/backup',body,wrong)[0],403)
            self.assertEqual(self.request(server,'POST','/api/shoot/backup',body,headers)[0],202)
            import time
            for _ in range(100):
                if not server.backup_status['running']:break
                time.sleep(.01)
            run.assert_called_once_with(self.shared.parent,'old','B001')
            self.assertEqual(json.loads((self.shared/'shoot.json').read_text())['active_primary'],'annex')
            self.assertFalse(server.backup_status['result']['verification_certified'])
    def test_backup_attempt_survives_restart_and_is_scoped_to_registered_pair(self):
        self.registry['profiles']['old']['backup']['sets']['B001']={'task_uuid':'old-task'}
        (self.shared/'shoot.json').write_text(json.dumps(self.registry))
        folder=self.shared/'runtime/backup-shortcut/attempts';folder.mkdir(parents=True)
        path=folder/'old-B001.json'
        receipt={'primary_id':'old','set_label':'B001','task_uuid':'old-task','state':'launching','attempt_id':'attempt1','created_at':123,'backup_verified':True}
        path.write_text(json.dumps(receipt));(folder/'unregistered.json').write_text('secret')
        server=self.server()
        code,body=self.request(server,'GET','/api/shoot/backup');state=json.loads(body)
        self.assertEqual(code,200);self.assertEqual(state['status'],'needs_history_review');self.assertFalse(state['running'])
        self.assertEqual(len(state['attempts']),1);self.assertTrue(state['attempts'][0]['needs_history_review']);self.assertFalse(state['attempts'][0]['backup_verified'])
        receipt['state']='ccc_finished';path.write_text(json.dumps(receipt))
        state=json.loads(self.request(server,'GET','/api/shoot/backup')[1]);self.assertFalse(state['attempts'][0]['needs_history_review']);self.assertEqual(state['attempts'][0]['state'],'ccc_finished')
        receipt.update(state='reconciled');path.write_text(json.dumps(receipt))
        self.assertEqual(json.loads(self.request(server,'GET','/api/shoot/backup')[1])['attempts'][0]['state'],'reconciled')
    def test_backup_attempt_symlink_or_mismatched_receipt_needs_review(self):
        self.registry['profiles']['old']['backup']['sets']['B001']={'task_uuid':'old-task'}
        (self.shared/'shoot.json').write_text(json.dumps(self.registry))
        folder=self.shared/'runtime/backup-shortcut/attempts';folder.mkdir(parents=True)
        path=folder/'old-B001.json';outside=self.base/'outside.json';outside.write_text('{"private":"not returned"}');path.symlink_to(outside)
        server=self.server();state=json.loads(self.request(server,'GET','/api/shoot/backup')[1]);self.assertEqual(state['attempts'][0]['state'],'unreadable');self.assertNotIn('private',json.dumps(state))
        path.unlink();path.write_text(json.dumps({'primary_id':'annex','set_label':'B001','task_uuid':'old-task','state':'ccc_finished'}))
        self.assertTrue(json.loads(self.request(server,'GET','/api/shoot/backup')[1])['attempts'][0]['needs_history_review'])
    def test_pending_cutover_blocks_backup_action(self):
        self.registry['pending_cutover']={'target':'old'};(self.shared/'shoot.json').write_text(json.dumps(self.registry));server=self.server()
        code,data=self.request(server,'GET','/api/shoot');shoot=json.loads(data)
        headers={'Origin':'http://127.0.0.1:'+str(server.server_port),'X-Field-Lab-CSRF':shoot['csrf_token']}
        with patch('deploy.backup_shortcut.run_primary_task') as run:
            code,body=self.request(server,'POST','/api/shoot/backup',{'primary_id':'old','set_label':'B001'},headers)
            self.assertEqual(code,409);run.assert_not_called()
    def test_original_file_link_cannot_fall_through_to_active_primary(self):
        server=self.server();catalog=self.library.catalog();asset=next(a for a in catalog['assets'] if a['primary_id']=='old')
        self.assertEqual(asset['original_url'],'/primaries/old/media/clip.mp4')
        code,body=self.request(server,'GET',asset['original_url']);self.assertEqual(code,200);self.assertEqual(body,b'old media')
    def test_missing_new_preview_keeps_last_cache_and_other_volume_usable(self):
        self.library.refresh();old=self.library.cached('old')['catalog'];catalog=copy.deepcopy(old)
        catalog['assets'][0]['poster_url']='/notes/missing.jpg'
        build(self.project('old'),catalog,lambda action,values,query:{'vectors':[[.1]*384 for _ in values]},{'text':'text-v1','clip':'clip-v1','reranker':'rerank-v1'})
        self.library.last_refresh.clear();self.library.refresh()
        self.assertEqual(self.library.cached('old')['catalog'],old)
        self.assertEqual(len(self.library.catalog()['assets']),2)
        self.assertTrue(next(p for p in self.library.status()['profiles'] if p['id']=='old')['metadata_error'])
    def test_cached_image_modified_on_laptop_is_not_served(self):
        self.library.refresh();path=self.library.resolve_image('/primaries/old/notes/frame.jpg');path.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError,'checksum'):self.library.resolve_image('/primaries/old/notes/frame.jpg')
    def test_valid_volume_media_range_uses_original_project_only(self):
        server=self.server();code,body=self.request(server,'GET','/primaries/old/media/clip.mp4')
        self.assertEqual(code,200);self.assertEqual(body,b'old media')
        code,body=self.request(server,'GET','/primaries/annex/notes/frame.jpg');self.assertEqual(code,200);self.assertEqual(body,b'annex preview')

if __name__=='__main__':unittest.main()
