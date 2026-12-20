import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ditnotes import library
from ditnotes.enrichment import register_voices
from ditnotes.models import MODELS
from ditnotes.people_api import review_people
from ditnotes.premiere_transcript import _local_people
from ditnotes.project_store import ProjectStore
from ditnotes.transcript_health import current_voices, routing_key


class Health(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.project = Path(work.name)

    def test_only_missing_or_failed_audio_loses_seal_validity(self):
        for state, valid in [('missing',False),('failed',False),('empty',True),('timecode_only',True)]:
            with self.subTest(state=state):
                folder=self.project/state
                folder.mkdir()
                audio=dict(codec_type='audio', index=1)
                result=dict(status='complete',probe=dict(streams=[audio]),tracks=[])
                if state=='timecode_only':
                    audio['analysis_audio']='timecode_only'
                if state in ('failed','empty'):
                    row=dict(stream_index=1,sentences=[],json='a.json',text_file='a.txt',srt='a.srt')
                    for key in ('json','text_file','srt'):
                        (folder/row[key]).write_text('')
                    if state=='failed':
                        row['error']='ASR failed'
                    result['tracks']=[row]
                (folder/'result.json').write_text(json.dumps(result))
                library._seal(folder,'abc','profile','clip.wav',{})
                self.assertEqual(library._valid_object(folder,'abc','profile'),valid)

    def test_corrected_track_cannot_reuse_ordinal_from_previous_mix(self):
        turn=dict(local_speaker='S0',start=0,end=1)
        track=dict(stream_index=0,diarization=dict(model=MODELS['diarization'],turns=[turn]),
                   sentences=[dict(start=0,end=1,text='hello')])
        def register(store,source):
            result=dict(duration=2,tracks=[copy.deepcopy(source)])
            register_voices(store,'abc',result)
            return result['tracks'][0]['speaker_assignments'][0]['person_id']
        with patch('ditnotes.sqlite_safety.require_safe_sqlite'), ProjectStore(self.project/'db.sqlite3', 'test') as store:
            original=register(store,track)
            store.name_person(original,'Operator label')
            track.update(ltc_channels=[1],listen_channels=[0])
            clean=register(store,track)
            self.assertNotEqual(original,clean)
            self.assertEqual(register(store,track),clean)
            people={p['id']:p for p in store.people()}
            self.assertEqual(people[original]['name'],'Operator label')
            observations=store.observations('abc')
            self.assertEqual(_local_people(track, observations, people)['S0'],clean)
            asset={'tracks':[dict(stream=0,voice_route=routing_key(track))]}
            self.assertEqual({o['person_id'] for o in current_voices(asset,observations)},{clean})
            projected=review_people(store,dict(assets=[dict(asset,id='abc')]))
            heard={v['evidence_id'] for p in projected['people'] for v in p['voice_samples']}
            self.assertEqual(heard,{clean})
            self.assertEqual(len(observations),2)
