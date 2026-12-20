"""Camera originals are catalogued once. Companion files are playback-only."""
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
        playlist=osmo._playlist(str(self.clip),9.125)
        self.assertIn(b'#EXTINF:1.125000,\nA%20%231.oSv?osmo=8.ts',playlist)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg needed to exercise both lenses')
    def test_analysis_extracts_both_original_tracks_without_proxy(self):
        from ditnotes.camera_engine import Engine
        from PIL import Image
        self.proxy.unlink()
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=96x96:d=1',
                        '-f','lavfi','-i','color=blue:s=96x96:d=1','-map','0:v','-map','1:v',
                        '-c:v','mpeg4','-f','mp4',str(self.clip)],check=True)
        with Engine(models_root=self.project) as engine:
            frame=engine._frame(self.clip,0,0,320,self.project,0)
        with Image.open(frame['image']) as image:
            self.assertEqual(image.size,(318,212))
            colors=[color for count,color in image.convert('RGB').getcolors(318*212)]
            self.assertTrue(any(r>200 and b<40 for r,g,b in colors))
            self.assertTrue(any(b>200 and r<40 for r,g,b in colors))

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

    def test_proxy_interrupt_symlink_and_restart(self):
        asset=self.prepare_asset()
        path=osmo._proxy_path(self.project,asset)
        stop=threading.Event()
        with patch('ditnotes.osmo._encode',side_effect=InterruptedError),self.assertRaises(InterruptedError):
            osmo.render_proxy(self.project,asset,stop)
        self.assertIsNone(osmo.editing_proxy(self.project,asset))
        self.assertFalse((path.parent/'.rendering.mp4').exists())
        path.symlink_to(self.clip)
        self.assertIsNone(osmo.editing_proxy(self.project,asset))
        path.unlink()
        self.assertIsNone(osmo._proxy_path(self.project,dict(asset,content_id='../invalid')))
        (path.parent/'.rendering.mp4').symlink_to(self.clip)
        def encode(source,output,*args):
            output.write(b'preview')
        with patch('ditnotes.osmo._duration',return_value=10),patch('ditnotes.osmo._encode',side_effect=encode) as render:
            osmo.render_proxy(self.project,asset,stop)
            osmo.render_proxy(self.project,asset,stop)
            self.assertEqual(render.call_count,1)
        self.assertEqual(path.read_bytes(),b'preview')
        self.assertEqual(self.clip.read_bytes(),b'original')
        path.write_bytes(b'x')
        self.assertIsNone(osmo.editing_proxy(self.project,asset))
        path.unlink()
        self.clip.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            osmo.render_proxy(self.project,asset,stop)

    def test_delayed_render_does_not_block_premiere(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker,build_snapshot
        from ditnotes.project_store import ProjectStore
        asset=self.prepare_asset()
        notes=self.project/'_DIT_NOTES'
        with ProjectStore(notes/'project.sqlite3',project_id=self.catalog['project']['id']) as store:
            store.add_annotation(asset['content_id'],'Hut',start=2,end=3)
        worker=PremiereJournalWorker(self.project,lambda:self.catalog)
        self.addCleanup(worker.close)
        worker.bridge.prepare(str(self.project/'Test.prproj'))
        ready=threading.Event()
        def encode(source,output,*args):
            ready.wait(5)
            output.write(b'panorama')
        before=worker._input_signature()
        with patch('ditnotes.osmo._duration',return_value=10),patch('ditnotes.osmo._encode',side_effect=encode):
            worker.tick()
            self.assertTrue(worker.osmo_previews.thread.is_alive())
            request=json.loads((worker.bridge.exchange/'request.json').read_text())
            self.assertEqual([a['name'] for a in request['assets']],['B.MP4'])
            ready.set()
            worker.osmo_previews.thread.join(4)
            self.assertNotEqual(worker._input_signature(),before)
            worker.tick()
            self.assertEqual(request,json.loads((worker.bridge.exchange/'request.json').read_text()))
        with worker.bridge._store() as store:
            assets=build_snapshot(self.project,self.catalog,store)['assets']
        camera=next(a for a in assets if a.get('original_asset_id')==asset['id'])
        self.assertEqual(camera['asset_id'],'osmo_'+asset['content_id'])
        self.assertEqual(camera['path'],str(osmo.editing_proxy(self.project,asset)))
        self.assertEqual(camera['relative_path'],asset['relative_path'])
        self.assertEqual(camera['markers'][0]['comments'],'Hut')

    def test_osmo_only_waits_for_ready_proxy_and_reports_space(self):
        from ditnotes.premiere_bridge import PremiereJournalWorker
        from ditnotes.project_store import ProjectStore
        asset=self.prepare_asset()
        self.catalog['assets']=[asset]
        notes=self.project/'_DIT_NOTES'
        with ProjectStore(notes/'project.sqlite3',project_id=self.catalog['project']['id']):
            pass
        worker=PremiereJournalWorker(self.project,lambda:self.catalog)
        self.addCleanup(worker.close)
        worker.bridge.prepare(str(self.project/'Test.prproj'))
        with patch('ditnotes.osmo.render_proxy',side_effect=osmo.LowSpace()):
            worker.tick()
            worker.osmo_previews.thread.join(2)
            worker.tick()
        self.assertEqual(worker.status()['osmo'],dict(pending=1,failed=1,low_space=True,rendering=False))
        self.assertEqual(worker.bridge.status()['desired_revision'],0)
        self.assertRaisesRegex(ValueError,'Preparing 360',worker.bridge.queue_snapshot)

    @unittest.skipUnless(shutil.which('ffmpeg'),'requires FFmpeg')
    def test_real_stitch(self):
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=96x96:d=1',
                        '-f','lavfi','-i','color=blue:s=96x96:d=1','-map','0:v','-map','1:v',
                        '-c:v','mpeg4','-f','mp4',str(self.clip)],check=True)
        library.reconcile(self.project,input_paths=[self.clip.parent.parent])
        self.catalog = json.loads((self.project/'_DIT_NOTES/catalog.json').read_text())
        asset=self.prepare_asset()
        asset['duration']=1
        osmo.render_proxy(self.project,asset,threading.Event())
        output=osmo.editing_proxy(self.project,asset)
        stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(output)]))['streams'][0]
        self.assertEqual((stream['codec_name'],stream['width'],stream['height']),('h264',1920,960))

    def test_macos_retry_changes_decoder_only(self):
        from unittest.mock import MagicMock
        asset=self.prepare_asset()
        processes=[MagicMock(),MagicMock()]
        for proc,code in zip(processes,[1,0]):
            proc.__enter__.return_value=proc
            proc.wait.return_value=code
        with patch.object(osmo.sys,'platform','darwin'),patch.object(osmo,'_duration',return_value=10), \
                patch.object(subprocess,'Popen',side_effect=processes) as launch:
            osmo.render_proxy(self.project,asset,threading.Event())
        first,second=[c.args[0] for c in launch.call_args_list]
        self.assertIn('-hwaccel',first)
        index=first.index('-hwaccel')
        self.assertEqual(first[index+1],'videotoolbox')
        self.assertEqual(first[:index]+first[index+2:],second)
        self.assertEqual(second[second.index('-c:v')+1],'h264_videotoolbox')
        self.assertEqual(second[second.index('-allow_sw')+1],'1')
        self.assertNotIn('libx264',second)
