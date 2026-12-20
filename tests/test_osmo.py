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
            self.assertEqual(image.size,(320,160))
            colors=[color for count,color in image.convert('RGB').getcolors(320*160)]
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
