import copy
import unittest

from ditnotes.combined_transcript import add_combined_transcripts, project_combined_transcripts


def document(name, words):
    return dict(language='en', speakers=[dict(id=name, name=name)], segments=[
        dict(start=0, duration=10, speaker=name, words=[
            dict(text=text, type='word', start=start, duration=duration)
            for text, start, duration in words])])


class CombinedTranscript(unittest.TestCase):
    def test_word_boundaries_and_native_mapping(self):
        words = [('Before', 1, 3), ('Inside', 4, 1), ('Last', 6, 2), ('After', 7, 1)]
        doc = document('Speaker', words)
        original = copy.deepcopy(doc)
        mic = dict(id='mic', duration=10, transcript_json=doc)
        link = dict(asset_id='mic', offset_seconds=-3, start=0, end=4, channel_label='TX01')
        video = dict(id='v', duration=4, synced_audio=[link], transcript=[])
        add_combined_transcripts([video, mic])
        row, = video['combined_transcript']
        self.assertEqual((row['start'], row['end'], row['text'], row['sourceId']), (1, 4, 'Inside Last', 'mic'))
        self.assertEqual(video['transcript'], [])
        exported = [dict(asset_id='v', duration=4, transcript_json=None),
                    dict(asset_id='mic', transcript_json=doc)]
        project_combined_transcripts([video, mic], exported, [dict(camera_id='v', mics=[link])])
        native = exported[0]['transcript_json']
        self.assertEqual(native['speakers'], doc['speakers'])
        segment, = native['segments']
        self.assertEqual([(w['start'], w['duration']) for w in segment['words']], [(1, 1), (3, 1)])
        self.assertEqual(doc, original)

    def test_bleed_across_different_sentence_splits(self):
        mic = document('A', [('Here.', 1, 1), ('There.', 3, 1)])
        mic['segments'].append(dict(mic['segments'][0], words=[mic['segments'][0]['words'].pop()]))
        camera = document('B', [('here,', 1.08, 1), ('there.', 3.08, 1)])
        video = dict(id='v', duration=10, synced_audio=[
            dict(asset_id='mic', offset_seconds=0, start=0, end=10)], transcript_json=camera)
        add_combined_transcripts([video, dict(id='mic', duration=10, transcript_json=mic)])
        self.assertEqual(len(video['synced_transcript']), 3)
        self.assertEqual([s['text'] for s in video['combined_transcript']], ['Here.', 'There.'])

    def test_legacy_sentences_and_unlink(self):
        video = dict(id='v', duration=5, synced_audio=[
            dict(asset_id='mic', offset_seconds=-1, start=0, end=5)],
            transcript=[dict(start=1, end=2, text='Noise.')])
        mic = dict(id='mic', transcript=[dict(start=2, end=3, text='noise'),
                                         dict(start=4, end=7, text='New words.')])
        add_combined_transcripts([video, mic])
        self.assertEqual([(s['text'], s['end']) for s in video['combined_transcript']],
                         [('noise', 2), ('New words.', 5)])
        del video['synced_audio']
        add_combined_transcripts([video, mic])
        self.assertNotIn('combined_transcript', video)
        self.assertNotIn('synced_transcript', video)

    def test_different_word_order_or_repetition_is_not_bleed(self):
        mic = document('A', [('Hold', 1, .1), ('tight.', 1.1, .1)])
        for phrase in (['Tight', 'hold.'], ['Hold', 'hold', 'tight.']):
            camera = document('B', [(w, 1 + i * .1, .1) for i,w in enumerate(phrase)])
            video = dict(id='v', duration=10, synced_audio=[
                dict(asset_id='mic', offset_seconds=0, start=0, end=10)], transcript_json=camera)
            add_combined_transcripts([video, dict(id='mic', duration=10, transcript_json=mic)])
            self.assertEqual(len(video['combined_transcript']), 2)

    def test_untimed_sentence_does_not_leak_into_next_take(self):
        mic = dict(id='m',transcript=[dict(start=1,end=6,text='One speech event.')])
        first, second = [dict(id=str(i),duration=3,synced_audio=[
            dict(asset_id='m',offset_seconds=-3*i,start=0,end=3)]) for i in range(2)]
        add_combined_transcripts([first,second,mic])
        self.assertTrue(first['combined_transcript'][0]['partial'])
        self.assertEqual(second['combined_transcript'],[])

    def test_late_mic_keeps_word_based_bleed_decisions_in_cached_shoot(self):
        mic = dict(id='tx1', name='TX1.wav', duration=10,
                   transcript_json=document('Mic', [('Here,', 1, 1), ('there.', 3, 1)]))
        camera = document('Camera', [('Here.', 1.08, 1), ('There.', 3.08, 1)])
        camera['segments'].append(dict(camera['segments'][0], words=[camera['segments'][0]['words'].pop()]))
        previous = {'tx1':dict(asset_id='tx1',offset_seconds=0,start=0,end=10)}
        video = dict(id='v',duration=10,synced_audio=list(previous.values()),transcript_json=camera)
        add_combined_transcripts([video,mic])
        before = copy.deepcopy(video['combined_transcript'])
        self.assertEqual([r['text'] for r in before], ['Here, there.'])
        self.assertEqual(len(video['synced_transcript']),3)
        del video['transcript_json'],mic['transcript_json']
        video['synced_audio'].append(dict(previous['tx1'],asset_id='annex'))
        late = dict(id='annex',name='TX0.wav',duration=10,transcript=[])
        add_combined_transcripts([video,mic,late],previous_links=previous)
        self.assertEqual(video['combined_transcript'],before)
        self.assertEqual(len(video['synced_transcript']),3)
        late['transcript'] = [dict(start=1.08,end=2,text='Here.'),dict(start=6,end=7,text='New line.')]
        add_combined_transcripts([video,mic,late],previous_links=previous)
        self.assertEqual([r['text'] for r in video['combined_transcript']], ['Here, there.', 'New line.'])
        self.assertEqual(len(video['synced_transcript']),5)

    def test_shoot_refresh_never_reuses_removed_or_retimed_mics(self):
        first = dict(id='first',transcript=[dict(start=1,end=2,text='Retimed.')])
        second = dict(id='second',transcript=[dict(start=2,end=3,text='Unlinked.')])
        previous = {key:dict(asset_id=key,start=0,end=5,offset_seconds=0)
                    for key in ('first','second')}
        video = dict(id='v',duration=5,synced_audio=list(previous.values()))
        add_combined_transcripts([video,first,second])
        video['synced_audio'] = [dict(previous['first'],offset_seconds=1,start=1,manual=True)]
        add_combined_transcripts([video,first,second],previous_links=previous)
        for key in ('combined_transcript','synced_transcript'):
            self.assertEqual([(r['start'],r['text']) for r in video[key]],[(2,'Retimed.')])

    def test_cached_sentence_split_and_shared_prefix(self):
        mic = dict(id='m',transcript=[dict(start=0,end=1,text='One test.'),
                                     dict(start=1,end=2,text='Second line.')])
        video = dict(id='v',duration=3,synced_audio=[
            dict(asset_id='m',offset_seconds=0,start=0,end=3)],
            transcript=[dict(start=0,end=2,text='One test, second line.'),
                        dict(start=.1,end=.3,text='One.')])
        add_combined_transcripts([video,mic])
        self.assertEqual([r['text'] for r in video['combined_transcript']], ['One test.', 'One.', 'Second line.'])
