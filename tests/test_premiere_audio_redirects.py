"""A deleted WAV can belong to a Premiere project on another drive."""
from pathlib import Path
import tempfile
import unittest

from ditnotes import duplicates
from ditnotes.atomic import atomic_json
from ditnotes.catalog_index import Snapshots
from ditnotes.library import _catalog, _sha, _stat
from ditnotes.multivolume import MultiVolumeLibrary
from ditnotes.premiere_audio import inventory_provider
from ditnotes.premiere_bridge import PremiereJournalWorker
from ditnotes.project_store import ProjectStore


class RemoteMicCleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.connected = {'camera', 'recorder'}
        profiles = {}
        for pid in sorted(self.connected):
            mount = root / pid
            project = mount / 'Ingests'
            notes = project / '_DIT_NOTES'
            notes.mkdir(parents=True)
            profiles[pid] = dict(id=pid, volume_mount=str(mount), volume_uuid=pid,
                                 project_root=str(project), ingest_folder='Ingests')
            identity = dict(id=pid+'-project', ingest_paths=['20260101'])
            atomic_json(notes / 'project.json', identity)
            with ProjectStore(notes/'project.sqlite3', identity['id']):
                pass
            if pid == 'camera':
                self.camera = project
                # Deliberately collide with the removed WAV's local ID.
                self.publish(project, identity, [('later', 'camera.mp4')], 'embedded', verified=True)
            else:
                self.recorder, self.identity = project, identity
                self.mics = [('first','A/take.wav'), ('later','B/take.wav')]
                self.publish(project, identity, self.mics, 'wave', verified=False)

        def probe(path):
            pid = Path(path).name
            if pid not in self.connected:
                raise OSError('disconnected')
            return dict(uuid=pid, mount=str(path), physical=[pid], filesystem='apfs')

        self.registry = dict(schema=1, shoot_id='shoot', active_primary='recorder', profiles=profiles,
                             revision=1, pending_cutover=None)
        self.config = root/'shoot.json'
        atomic_json(self.config, self.registry)
        self.library = MultiVolumeLibrary(root, probe=probe)
        self.addCleanup(self.library.close)
        self.library.refresh()
        self.catalog = inventory_provider(Snapshots(self.camera).inventory,self.library,'camera')

    @staticmethod
    def publish(project, identity, files, kind, verified):
        records = {}
        for key, name in files:
            path = project/'20260101'/name
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                path.write_bytes(kind.encode())
            records[str(path.relative_to(project))] = dict(
                asset_id=key, stat=_stat(path), sha256=_sha(path) if verified else None,
                status='pending', profile_id='test', duration=2,
                timecode_audio=dict(kind=kind,clock=100))
        atomic_json(project/'_DIT_NOTES/state.json',dict(paths=records))
        _catalog(project/'_DIT_NOTES',identity,records)

    def remove(self):
        self.publish(self.recorder,self.identity,self.mics,'wave',verified=True)
        plan = duplicates.review(self.recorder)
        duplicates.change(self.recorder,dict(action='delete_selected',selected=['later'],
                                              plan=plan['plan'], project=plan['project']))
        self.library.refresh('recorder')

    def test_disconnect_switch_primary_and_reconnect(self):
        initial = self.catalog()
        self.assertIn('recorder::later', initial.microphones)
        self.remove()
        updated = self.catalog()
        self.assertNotEqual(updated['catalog_revision'], initial['catalog_revision'])
        digest = _sha(self.recorder/'20260101/A/take.wav')
        self.assertEqual(updated.premiere_redirects,[
            ('recorder::later',digest,'20260101/B/take.wav','recorder::first')])
        self.assertEqual(updated.microphones['recorder::first'][1]['retired_ids'], ['recorder::later'])
        self.assertEqual(self.library._snapshot('recorder')['catalog']['assets'][0]['retired_ids'],['later'])
        self.registry.update(active_primary='camera', revision=2)
        atomic_json(self.config,self.registry)
        self.connected.remove('recorder')
        self.assertFalse(getattr(self.catalog(),'microphones',{}))
        self.connected.add('recorder')
        self.assertEqual(self.catalog().premiere_redirects,updated.premiere_redirects)

    def test_active_camera_worker_replaces_pending_snapshot_after_remote_cleanup(self):
        worker = PremiereJournalWorker(self.camera, self.catalog)
        bridge = worker.bridge
        pair = bridge.prepare(str(self.camera / 'Camera.prproj'))
        def next_snapshot():
            return bridge.next_operation(pair['token'],pair['native_project_path'])
        worker.tick()
        before = next_snapshot()
        self.assertIn('recorder::later', [a['asset_id'] for a in before['assets']])
        self.remove()
        worker.tick()
        packet = next_snapshot()
        after = packet.get('redirect_request',packet)
        self.assertNotEqual(after['operation_id'],before['operation_id'])
        sources = {a['asset_id']:a for a in after['assets']}
        self.assertEqual(set(sources),{'later','recorder::first'})
        self.assertNotIn('native_aliases',sources['later'])
        mic = sources['recorder::first']
        self.assertEqual(mic['microphone_root'],str(self.recorder))
        self.assertEqual(mic['native_aliases'],[dict(asset_id='recorder::later',
            relative_path='20260101/B/take.wav',redirect=True)])
        take, = after['synced_takes']
        self.assertEqual(take['camera_id'],'later')
        self.assertEqual([m['asset_id'] for m in take['mics']], ['recorder::first'])

    def test_new_generation_ignores_mismatched_digest_and_non_retired_asset(self):
        self.remove()
        self.assertEqual(len(self.catalog().premiere_redirects),1)
        with ProjectStore(self.recorder/'_DIT_NOTES/project.sqlite3',self.identity['id']) as store:
            with store._transaction():
                store.db.execute("""INSERT INTO premiere_redirects(asset,content,relative_path,keeper)
                    SELECT 'other',content,'unknown.wav',keeper FROM premiere_redirects""")
                store.db.execute("UPDATE premiere_redirects SET content=? WHERE asset='later'", ('0'*64,))
                store.db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='edit_revision'")
        self.library.refresh('recorder')
        self.assertEqual(self.catalog().premiere_redirects,[])
