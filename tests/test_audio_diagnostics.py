"""Export the evidence behind clock selection without disclosing the shoot."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from ditnotes.diagnostics import Diagnostics, audio_summary, prior_session


def camera(**extra):
    return {'id':'a'*32, 'kind':'video', 'name':'PRIVATE.mov', 'relative_path':'PRIVATE/camera.mov',
            'timecode_audio':dict(kind='ltc', clock=21345.5, day='PRIVATE', rate=24,
                                  embedded=dict(kind='embedded', clock=21350.5, rate=24, path='PRIVATE'),
                                  ltc_windows=3, ltc_agree=2, ltc_observations=[
                                      dict(at=i, clock=21345.5 + delta, channel=0, rate=24, source='PRIVATE')
                                      for i,delta in enumerate([0,3,0])]),
            **extra}


def mic(**extra):
    return {'asset_id':'b'*32, 'channel_label':'PRIVATE.wav', 'match_method':'embedded_recovery',
            'offset_seconds':-12.23, 'clock_offset_seconds':-17.18,
            'alignment':dict(status='offset', method='wide', verified=True, applied=True,
                             matches=3, checks=3, correction_seconds=4.95, envelope_score=.93,
                             points=[dict(raw='PRIVATE')]), **extra}


class AudioDiagnostics(unittest.TestCase):
    def test_report_separates_video_links_from_unverified_candidates_and_reciprocal_wavs(self):
        assets=[camera(audio_match_reason='linked', synced_audio=[mic(),mic()], transcript='PRIVATE'),
                camera(audio_match_reason='possible_match',timecode_audio=dict(kind='embedded'),
                       audio_candidates=[mic(alignment={'status':'inconclusive'})]),
                camera(audio_match_reason='checking_audio',audio_candidates=[mic(alignment=None)]),
                camera(timecode_audio=dict(kind='wave'),kind='audio',audio_match_reason='linked')]
        with TemporaryDirectory() as tmp:
            d=Diagnostics()
            d.response(SimpleNamespace(path='/api/shoot/catalog'),{'assets':assets},200)
            report=d.export(SimpleNamespace(project=Path(tmp), tool_root=Path(tmp), metadata=None,shoot_library=False))['audio']
        self.assertEqual(report['linked_videos'],1)
        self.assertEqual(report['links'],2)
        self.assertEqual(report['video_results'],dict(ltc={'linked':1,'checking_audio':1},embedded={'possible_match':1}))
        self.assertEqual(report['link_methods'],{'embedded_recovery':2})
        self.assertEqual(report['alignment'],{'verified':2})
        self.assertEqual(report['candidate_alignment'],{'inconclusive':1,'unchecked':1})
        row=next(r for r in report['examples'] if r['reason']=='linked' and r['clock']=='ltc')
        self.assertEqual(row['embedded_delta_seconds'],5)
        self.assertEqual(row['ltc_agree'],2)
        self.assertEqual(row['ltc_windows'],3)
        self.assertEqual(row['ltc_spread_seconds'],3)
        self.assertEqual(row['pairs'][0]['method'],'embedded_recovery')
        self.assertEqual(row['pairs'][0]['waveform'],'wide')
        self.assertEqual(row['pairs'][0]['correction_seconds'],4.95)
        self.assertEqual(row['pairs'][0]['envelope_score'],.93)
        self.assertNotIn('PRIVATE',json.dumps(report))
        self.assertNotIn('21345.5',json.dumps(report))

    def test_partial_match_preserves_samples_of_both_groups(self):
        report=audio_summary([camera(synced_audio=[mic()],audio_candidates=[mic(alignment=None)]*10)])
        pairs=report['examples'][0]['pairs']
        self.assertEqual(report['candidate_alignment'],{'unchecked':10})
        self.assertEqual(report['alignment'],{'verified':1})
        self.assertTrue(any(pair['candidate'] for pair in pairs))
        self.assertTrue(any(not pair['candidate'] and pair['applied'] for pair in pairs))

    def test_failed_waveform_check_is_never_reported_as_verification(self):
        rows=[mic(alignment={'status':'offset','verified':False}),mic(manual=True),
              mic(alignment={'status':'drift'}),mic(alignment={'status':'confirmed','verified':True})]
        result=audio_summary([camera(synced_audio=rows)])
        self.assertEqual(result['alignment'],dict(unverified=1,manual=1,drift=1,verified=1))
        self.assertEqual(result['link_methods'],dict(manual=1,embedded_recovery=3))

    def test_sparse_camera_conflicts_and_successes_survive_large_early_cards(self):
        assets=[camera(audio_match_reason='no_overlap',timecode_audio={'kind':'embedded'})]*5000
        assets.extend([camera(audio_match_reason='clock_conflict'),camera(synced_audio=[mic()]*200)])
        result=audio_summary(assets)
        self.assertEqual(result['video_results']['embedded']['no_overlap'],5000)
        self.assertEqual(len(result['examples']),32)
        self.assertEqual(result['omitted'],4970)
        self.assertIn('clock_conflict',{r['reason'] for r in result['examples']})
        row=next(r for r in result['examples'] if r['reason']=='linked')
        self.assertEqual(len(row['pairs']),4)
        self.assertEqual(result['alignment']['verified'],200)

    def test_corrupt_catalog_and_history_do_not_leak_free_text_or_nonfinite_values(self):
        private=mic(match_method='PRIVATE',offset_seconds=float('inf'),
                    alignment=dict(method='PRIVATE',status='PRIVATE',envelope_score=float('nan')))
        report=audio_summary([camera(synced_audio=[private],timecode_audio=dict(
            kind='PRIVATE',clock='PRIVATE',rate=float('nan'),ltc_observations=[None]))])
        self.assertNotIn('PRIVATE',json.dumps(report,allow_nan=False))
        report.update(video_results={'ltc':{'linked':4,'PRIVATE':1},'PRIVATE':{'linked':100}},
                      link_methods={'PRIVATE':1,'ltc':3},alignment={'verified':3,'PRIVATE':1})
        previous=prior_session(dict(premiere={},progress={},audio=report,edits=[],failures=[]))['audio']
        self.assertNotIn('PRIVATE',json.dumps(previous))
        self.assertEqual(previous['video_results'],dict(ltc={'linked':4}))
        self.assertEqual(previous['link_methods'],dict(ltc=3))
        self.assertEqual(previous['alignment'],dict(verified=3))
