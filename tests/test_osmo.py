"""Camera originals are catalogued once. Only camera companions supply decoded media."""
import http.client
import json
import shutil
import subprocess
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ditnotes import library, osmo
from ditnotes.server import create_server
from tests.test_metadata_api import Backend


class OsmoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        card = self.project / '20261219/Osmo360II-A-132/DCIM'
        card.mkdir(parents=True)
        self.clip = card / 'A #1.oSv'
        self.clip.write_bytes(b'original')
        self.proxy = self.clip.with_suffix('.LRF')
        self.proxy.write_bytes(b'proxy')
        (card/'orphan.LRF').write_bytes(b'ignore')
        (card/'B.MP4').write_bytes(b'flat')
        library.reconcile(self.project,input_paths=[card.parent])
        self.catalog = json.loads((self.project/'_DIT_NOTES/catalog.json').read_text())
        self.url = self.catalog['assets'][0]['media_url']

    def test_recipe_only_updates_osmo(self):
        self.assertNotEqual(osmo.source_profile('base',None,self.clip),'base')
        self.assertEqual(osmo.source_profile('base',None,'ordinary.MOV'),'base')

    def test_mixed_camera_files(self):
        a,b = self.catalog['assets']
        self.assertEqual((a['projection'], a['kind']), ('dji-dual-fisheye','video'))
        self.assertEqual(a['original_url'], self.url)
        self.assertNotIn('projection', b)
        self.assertEqual(b['name'],'B.MP4')
        self.assertIn('A%20%231.oSv',self.url)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg needed to exercise both lenses')
    def test_analysis_extracts_both_lenses_and_audio_from_lrf_only(self):
        from ditnotes.camera_engine import Engine
        from PIL import Image
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=96x96:d=1',
                        '-f','lavfi','-i','color=blue:s=96x96:d=1','-f','lavfi','-i','sine=d=1',
                        '-filter_complex','[0:v][1:v]hstack[v]','-map','[v]','-map','2:a',
                        '-c:v','mpeg4','-c:a','aac','-f','mp4',str(self.proxy)],check=True)
        import wave
        with Engine(models_root=self.project) as engine, patch('subprocess.run', wraps=subprocess.run) as tools:
            self.assertAlmostEqual(library.probe_duration(self.clip),1,delta=.1)
            frame=engine._frame(self.proxy,0,0,320,self.project,0)
            tracks=engine._audio(self.proxy,{'format':{},'streams':[{'index':1,'codec_type':'audio'}]},self.project)
            with wave.open(tracks[0]['wav']) as speech:
                self.assertEqual(speech.getframerate(),16000)
                self.assertGreater(speech.getnframes(),15000)
            for call in tools.call_args_list:
                self.assertIn(str(self.proxy),call.args[0])
                self.assertNotIn(str(self.clip),call.args[0])
        with Image.open(frame['image']) as image:
            self.assertEqual(image.size,(318,212))
            colors=[color for count,color in image.convert('RGB').getcolors(318*212)]
            self.assertTrue(any(r>200 and b<40 for r,g,b in colors))
            self.assertTrue(any(b>200 and r<40 for r,g,b in colors))

    def test_missing_then_restored_lrf_and_cached_results(self):
        self.proxy.unlink()
        engine=unittest.mock.Mock(spec=['analyze'])
        with patch('subprocess.run', side_effect=AssertionError('No original decoding')):
            self.assertIsNone(library.probe_duration(self.clip))
            result=library.process(self.clip,self.project,engine=engine)
            self.assertEqual(result['counts']['failed'],0)
            engine.analyze.assert_not_called()
            self.assertNotIn('A #1.oSv', [Path(r).name for r in library.reconcile(self.project)['pending']])
            self.proxy.symlink_to(self.clip)
            self.assertIsNone(osmo.analysis_source(self.clip))
            self.proxy.unlink()
        lrf=self.clip.with_suffix('.lrf')
        lrf.write_bytes(b'camera companion')
        self.assertIn(self.clip.relative_to(self.project).as_posix(),library.reconcile(self.project)['pending'])
        def analyze(media,folder):
            self.assertTrue(media.samefile(lrf))
            for name in ('voice.json','voice.srt','voice.txt'):
                (folder/name).write_text('[]')
            (folder/'result.json').write_text(json.dumps(dict(
                status='complete',duration=7,probe=dict(streams=[dict(codec_type='video'),dict(codec_type='audio',index=1)]),
                tracks=[dict(stream_index=1,json='voice.json',srt='voice.srt',text_file='voice.txt',
                             sentences=[dict(start=1,end=2,text='Hello')])])))
        engine.analyze.side_effect=analyze
        result=library.process(self.clip,self.project,engine=engine)
        self.assertFalse(result['failures'])
        asset=json.loads(Path(result['catalog']).read_text())['assets'][0]
        self.assertEqual(asset['content_id'],library._sha(self.clip))
        self.assertEqual(asset['name'],self.clip.name)
        self.assertEqual(asset['transcript'][0]['text'],'Hello')
        lrf.unlink()
        result=library.process(self.clip,self.project,engine=engine)
        self.assertEqual(result['counts']['reused'],1)
        engine.analyze.assert_called_once()

    def test_original_and_proxy_routes(self):
        with patch('ditnotes.server.SearchBackend',Backend),patch('ditnotes.metadata_api.MetadataAPI._loop',return_value=None):
            server=create_server(self.project,0,Path.cwd())
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def get(url):
            c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            try:
                c.request('GET',url,headers={'Range':'bytes=0-3'})
                r=c.getresponse()
                return r.status,r.read(),r.getheader('Content-Type')
            finally:
                c.close()
        self.assertEqual(get(self.url)[:2],(206,b'orig'))
        self.assertEqual(get(self.url+'?osmo=proxy'),(206,b'prox','video/mp4'))
        self.assertEqual(get(self.url.replace('.oSv','.LRF'))[0],404)
        for route in ('playlist', '0.ts'):
            self.assertEqual(get(self.url+'?osmo='+route)[0],404)
        self.assertEqual(get(self.url+'?osmo=../bad')[0],404)
        self.proxy.unlink()
        self.assertEqual(get(self.url+'?osmo=proxy')[0],404)
        self.proxy.symlink_to(self.clip)
        self.assertIn(get(self.url+'?osmo=proxy')[0],(403,404))

    def prepare_asset(self):
        asset,normal = self.catalog['assets']
        asset.update(content_id=library._sha(self.clip),provisional=False,duration=10)
        normal.update(duration=10)
        state_path=self.project/'_DIT_NOTES/state.json'
        state=json.loads(state_path.read_text())
        state['paths'][asset['relative_path']].update(sha256=asset['content_id'])
        state_path.write_text(json.dumps(state))
        return asset

    def test_library_only_then_mixed_with_existing_editing_copy(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        from ditnotes.project_store import ProjectStore
        asset = self.prepare_asset()
        normal = self.catalog['assets'].pop()
        notes = self.project / '_DIT_NOTES'
        with ProjectStore(notes/'project.sqlite3', project_id=self.catalog['project']['id']):
            pass
        worker = PremiereJournalWorker(self.project, lambda: self.catalog)
        self.addCleanup(worker.close)
        worker.bridge.prepare(str(self.project/'Test.prproj'))
        folder = notes/'osmo-proxies'
        with patch('subprocess.Popen', side_effect=AssertionError('Unexpected renderer')):
            worker.tick()
            self.assertFalse(folder.exists())
            self.assertIsNone(json.loads((worker.bridge.exchange/'request.json').read_text()))
            self.assertEqual(worker.bridge.status()['desired_revision'], 0)
            folder.mkdir()
            old = folder/('Osmo 360 - '+asset['content_id']+'.mp4')
            old.write_bytes(b'legacy')
            self.catalog['assets'].append(normal)
            worker.tick()
            request = json.loads((worker.bridge.exchange/'request.json').read_text())
            self.assertEqual([a['name'] for a in request['assets']], ['B.MP4'])
            self.assertEqual(old.read_bytes(), b'legacy')
