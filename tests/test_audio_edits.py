"""Operator sync choices on disposable single- and multi-volume shoots."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from ditnotes import audio_edits, library
from ditnotes.audio_timecode import match_audio
from ditnotes.multivolume import MultiVolumeLibrary
from ditnotes.project_store import ProjectStore
from tests import test_multivolume as multi


def inventory(root, files):
    card = root/'20261101'
    card.mkdir()
    measured = {}
    for name, clock in files.items():
        path = card/name
        path.write_bytes(name.encode())
        kind = 'wave' if name.endswith('.wav') else 'ltc'
        measured[path.relative_to(root).as_posix()] = (
            library._stat(path), 12, dict(kind=kind, clock=clock, rate=25))
    library.reconcile(root, input_paths=[card])
    library.publish_durations(root, measured)


class Edits(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.notes = self.root/'_DIT_NOTES'
        inventory(self.root, {'camera.mp4':100, 'TX1.wav':102, 'TX2.wav':300})
        self.server = SimpleNamespace(project=self.root, catalog=SimpleNamespace(read=self.catalog),
                                      metadata=SimpleNamespace(changed=Event(), store=lambda c: ProjectStore(
                                          self.notes/'project.sqlite3',c['project']['id'])))
        self.ids = {a['name']:a['id'] for a in self.catalog()['assets']}

    def catalog(self):
        return json.loads((self.notes/'catalog.json').read_text())

    def links(self):
        return next(a for a in self.catalog()['assets'] if a['kind']=='video').get('synced_audio',[])

    def submit(self, action='link', offset=-3, name='TX1.wav'):
        return audio_edits.edit_audio(self.server,dict(video_id=self.ids['camera.mp4'],
            audio_id=self.ids[name],action=action,offset_seconds=offset))

    def test_manual_offsets_exclusions_and_reset_survive_restart(self):
        self.assertEqual(self.links()[0]['offset_seconds'],2)
        self.submit()
        self.submit('link', 11.9, 'TX2.wav')
        library.reconcile(self.root)
        self.assertEqual([(l['start'],l['end'],l['manual']) for l in self.links()],[(0,9,True),(11.9,12,True)])
        self.submit('unlink')
        library.reconcile(self.root)
        self.assertEqual([l['asset_id'] for l in self.links()],[self.ids['TX2.wav']])
        self.submit('reset')
        self.submit('reset',name='TX2.wav')
        library.reconcile(self.root)
        self.assertEqual(self.links()[0]['offset_seconds'],2)
        self.assertFalse(self.links()[0].get('manual'))
        self.assertEqual(len(self.links()),1)

    def test_invalid_offsets_preserve_saved_link(self):
        self.submit()
        before = (self.notes/'state.json').read_bytes()
        for offset in (-12,12,float('inf'),float('nan'),True,'0',None):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                self.submit(offset=offset)
        self.assertEqual((self.notes/'state.json').read_bytes(),before)

    def test_interruption_before_and_after_state_commit(self):
        self.submit()
        # A simulated power loss bypasses exception handlers. Startup must rebuild the catalog.
        for fn, expected in (('_save',-3),('_catalog',4)):
            with self.subTest(fn=fn):
                with patch.object(audio_edits,fn,side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                    self.submit(offset=4)
                library.reconcile(self.root)
                self.assertEqual(self.links()[0]['offset_seconds'],expected)
                self.assertTrue(self.links()[0]['manual'])

    def test_parallel_writers_do_not_drop_other_microphone(self):
        for n in range(4):
            with ThreadPoolExecutor(max_workers=2) as workers:
                first = workers.submit(self.submit,'link',n,'TX1.wav')
                second = workers.submit(self.submit,'link',-n,'TX2.wav')
                first.result(timeout=12)
                second.result(timeout=12)
            library.reconcile(self.root)
            self.assertEqual({l['asset_id']:l['offset_seconds'] for l in self.links()},
                             {self.ids['TX1.wav']:n, self.ids['TX2.wav']:-n})

    def test_explicit_choice_resolves_clock_conflict_and_survives_midnight(self):
        camera=dict(id='camera',kind='video',duration=10,recording_day='2026-12-31',
                    timecode_audio=dict(kind='ltc',clock=86397,clock_conflict=True))
        mic=dict(id='mic',kind='audio',duration=12,recording_day='2027-01-01',name='TX1.wav',
                 timecode_audio=dict(kind='wave',clock=0))
        match_audio([camera,mic])
        self.assertNotIn('synced_audio',camera)
        camera['audio_overrides']={'mic':-4}
        match_audio([camera,mic])
        self.assertEqual(camera['synced_audio'][0]['end'],8)
        self.assertTrue(camera['synced_audio'][0]['manual'])
        camera['timecode_audio'].pop('clock_conflict')
        camera.pop('audio_overrides')
        match_audio([camera,mic])
        self.assertEqual(camera['synced_audio'][0]['offset_seconds'],3)
        self.assertFalse(camera['synced_audio'][0].get('manual'))

    def test_stale_rescan_cannot_attach_clock_to_replaced_video(self):
        (self.root/'20261101/camera.mp4').write_bytes(b'replacement')
        with patch.object(audio_edits,'probe_evidence') as probe, self.assertRaises(ValueError):
            audio_edits.edit_audio(self.server,dict(video_id=self.ids['camera.mp4'],action='rescan'))
        probe.assert_not_called()

    def test_retired_wave_ids_resolve_on_own_volume_only(self):
        cam = dict(id='old::c',primary_id='old',duration=20,
                   audio_overrides={'annex::retired':2,'retired':None})
        waves = [dict(id=pid+'::mic',original_asset_id='mic',primary_id=pid,
                      retired_ids=['retired'],duration=20,name='TX1.wav') for pid in ('old','annex')]
        match_audio([cam,*waves])
        self.assertEqual([l['asset_id'] for l in cam['synced_audio']],['annex::mic'])
        self.assertTrue(cam['synced_audio'][0]['manual'])

    def test_repeated_matching_with_identical_local_ids(self):
        assets=[]
        for n in range(500):
            pid=f'disk{n}'
            assets.append(dict(id=pid+'::camera', primary_id=pid, kind='video', duration=10,
                               audio_overrides={'mic':-1, f'disk{(n+1)%500}::mic':2}))
            assets.append(dict(id=pid+'::mic',primary_id=pid,original_asset_id='mic',kind='audio',
                               name='TX1.wav',duration=10))
        for _ in range(3):
            match_audio(assets)
            for n, asset in enumerate(assets[::2]):
                self.assertEqual([(l['asset_id'],l['offset_seconds'],l['manual']) for l in asset['synced_audio']],
                                 [(f'disk{n}::mic',-1,True),(f'disk{(n+1)%500}::mic',2,True)])


class MultiVolumeEdits(TestCase):
    setUp = multi.MultiVolumeTests.setUp
    project = multi.MultiVolumeTests.project
    probe = multi.MultiVolumeTests.probe
    server = multi.MultiVolumeTests.server
    request = multi.MultiVolumeTests.request

    def test_cross_volume_save_restart_and_reconnect(self):
        for pid, name in [('old','camera.mp4'),('annex','TX1.wav')]:
            root=self.project(pid)
            # Remove only the inherited synthetic catalog so the fixture has real state.
            import shutil
            shutil.rmtree(root/'_DIT_NOTES')
            inventory(root,{name:100})
        server=self.server()
        def camera(shoot):
            return next(a for a in shoot.catalog()['assets'] if a['name']=='camera.mp4')
        wav=next(a for a in self.library.catalog()['assets'] if a['name']=='TX1.wav')
        body=dict(video_id=camera(self.library)['id'],audio_id=wav['id'],action='link',offset_seconds=3)
        status, result=self.request(server,'POST','/api/synced-audio',body)
        self.assertEqual(status,200,result)
        self.assertEqual(json.loads(result)['synced_audio'][0]['asset_id'],wav['id'])
        self.connected['annex']=False
        restarted=MultiVolumeLibrary(self.shared,probe=self.probe)
        self.addCleanup(restarted.close)
        self.assertEqual(camera(restarted)['synced_audio'][0]['offset_seconds'],3)
        self.connected['annex']=True
        restarted.refresh()
        link=camera(restarted)['synced_audio'][0]
        self.assertEqual((link['asset_id'],link['offset_seconds'],link['manual']),(wav['id'],3,True))
