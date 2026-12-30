"""Upgrade existing camera clocks through the ordinary background preview worker."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import call, patch

import ingest_service
from ditnotes import audio_timecode as tc, library


class AudioRepair(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root/'media'
        self.notes = self.project/'_DIT_NOTES'
        self.notes.mkdir(parents=True)
        self.identity = dict(id='project', name='Test')
        library._save(self.notes/'project.json', self.identity)
        self.paths = {}
        self.old = dict(kind='ltc', stream=1, clock=100, rate=25, ltc_channels=[0], listen_channels=[1])
        self.new = dict(self.old, clock=110, ltc_observations=[dict(clock=110, rate=25, at=1, channel=0, stream=1)])
        self.cam = self.add('ninja.MOV', dict(self.old, clock_conflict=True))
        for i in range(4):
            self.add(f'TX{i}.wav', dict(kind='wave', clock=110, rate=25))

    def add(self, name, routing, **extras):
        rel = '20261201/' + name
        file = self.project/rel
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(name.encode())
        row = dict(asset_id=name, stat=library._stat(file), duration=40, status='pending', **extras)
        tc.set_clock(row, routing)
        self.paths[rel] = row
        return rel

    def save(self):
        library._save(self.notes/'state.json', dict(paths=self.paths))
        library._catalog(self.notes, self.identity, self.paths)

    def asset(self):
        catalog = library._read(self.notes/'catalog.json', {})
        return next(a for a in catalog['assets'] if a['relative_path'] == self.cam)

    def worker(self, result, ticks=5):
        stop = threading.Event()
        config = dict(ingest_root=str(self.project), queue_db=str(self.root/'queue.sqlite3'))
        controller = ingest_service.Controller(config, None, stop)
        controller.inventory_ready.set()

        def tick(delay):
            nonlocal ticks
            ticks -= 1
            if ticks <= 0:
                stop.set()

        with patch.object(ingest_service, 'ROOT', self.root), patch.object(ingest_service, 'verify_volume'), \
                patch('ditnotes.sqlite_safety.require_safe_sqlite'), patch.object(stop, 'wait', side_effect=tick), \
                patch('ditnotes.audio_alignment.AlignmentPass.step'), patch.object(tc, 'probe_evidence', return_value=result) as probe:
            controller.preview_loop(config)
        self.assertFalse(controller.audio_recheck.is_set())
        return probe.call_args_list

    def test_targeted_repair_and_idle_restart(self):
        self.add('embedded.mp4', dict(kind='embedded', clock=111, rate=25))
        self.add('silent.mp4', {})
        self.add('recent.mov', self.new)
        self.add('old.mov', self.old)
        self.add('manual.mov', self.old, audio_overrides={'TX0.wav': 1, 'TX1.wav': None,
                                                         'TX2.wav': None, 'TX3.wav': None})
        self.save()
        self.assertEqual(self.worker(self.new), [call(self.project/self.cam, deep=True), call(self.project/'20261201/old.mov')])
        self.assertEqual({link['asset_id'] for link in self.asset()['synced_audio']}, {f'TX{i}.wav' for i in range(4)})
        self.assertEqual(self.worker(self.new), [])

    def test_interrupted_catalog_restores_without_second_decode(self):
        self.save()
        stat = self.paths[self.cam]['stat']
        with patch.object(library, '_catalog', side_effect=OSError), self.assertRaises(OSError):
            library.publish_durations(self.project, {self.cam: (stat, None, self.new)})
        self.assertNotIn('ltc_observations', self.asset()['timecode_audio'])
        self.assertEqual(self.worker(None), [])
        self.assertEqual(self.asset()['timecode_audio'], self.new)

    def test_retry_then_preserve_manual_link_exclusion_and_analysis(self):
        row = self.paths[self.cam]
        row.update(audio_overrides={'TX0.wav': .4, 'TX1.wav': None}, status='ready', sha256='prior', profile_id='recipe')
        sealed = self.notes/'.objects/prior/recipe/result.json'
        sealed.parent.mkdir(parents=True)
        sealed.write_text('{"duration":40,"probe":{"streams":[{"codec_type":"video"}]}}')
        original_stat = library._stat(sealed)
        self.save()
        self.assertEqual(len(self.worker(None)), 1)
        self.assertTrue(self.asset()['timecode_audio']['clock_conflict'])
        self.assertEqual(len(self.worker(self.new)), 1)
        links = {link['asset_id']: link for link in self.asset()['synced_audio']}
        self.assertTrue(links['TX0.wav']['manual'])
        self.assertEqual(links['TX0.wav']['offset_seconds'], .4)
        self.assertNotIn('TX1.wav', links)
        self.assertEqual(self.asset()['status'], 'ready')
        self.assertEqual(library._stat(sealed), original_stat)

    def test_inconclusive_upgrade_preserves_tone_routing(self):
        self.save()
        self.assertEqual(len(self.worker({})), 1)
        self.assertEqual(self.asset()['timecode_audio']['listen_channels'], [1])
        self.assertEqual(self.worker({}), [])

    def test_verified_links_skip_and_new_arrivals_first(self):
        good = self.add('good.mov', self.old)
        pending = self.add('new.mp4', {})
        self.paths[pending].pop('clock_version')
        self.save()
        inventory = library._read(self.notes/'catalog.json', {})
        asset = next(a for a in inventory['assets'] if a['relative_path'] == good)
        for link in asset['synced_audio']:
            link['alignment'] = {'verified': True}
        library._save(self.notes/'catalog.json', inventory)
        self.assertEqual([req[0] for req in library.preview_requests(self.project)], [pending, self.cam])

    def test_restart_after_partial_batch(self):
        for i in range(40):
            self.add(f'old{i}.MOV', self.old)
        self.save()
        calls = self.worker(self.new, ticks=1)
        self.assertTrue(0 < len(calls) <= 32)
        calls.extend(self.worker(self.new))
        self.assertEqual(len(calls), 41)
        self.assertEqual(len({c.args[0] for c in calls}), 41)
        self.assertEqual(self.worker(self.new), [])

    def test_old_camera_counter_and_mismatched_rates_republish_without_media_scan(self):
        tc.set_clock(self.paths[self.cam], dict(kind='embedded', clock=110, rate=24))
        self.save()
        catalog = self.notes/'catalog.json'
        old = library._read(catalog, {})
        camera = next(a for a in old['assets'] if a['relative_path'] == self.cam)
        camera.pop('audio_match_version', None)
        camera.pop('audio_candidates', None)
        camera['audio_match_reason'] = 'rate_mismatch'
        library._save(catalog, old)
        self.assertEqual(self.worker(None), [])
        self.assertEqual({l['asset_id'] for l in self.asset()['audio_candidates']}, {f'TX{i}.wav' for i in range(4)})
        self.assertNotIn('synced_audio', self.asset())
        published = library._stat(catalog)
        self.assertEqual(self.worker(None), [])
        self.assertEqual(library._stat(catalog), published)
