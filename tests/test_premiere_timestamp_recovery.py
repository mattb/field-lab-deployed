"""Exercise the journal on existing paired libraries with bad source timings."""
import json
import unittest

from ditnotes.premiere_bridge import PremiereJournalWorker
from tests.test_premiere_recovery import saved
from ditnotes.premiere_transcript import validate_adobe
from ditnotes.project_store import ProjectStore
from tests import test_premiere_bridge as fixture
from tests.test_premiere_transcript import track


class TimestampRecovery(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp
    tearDown = fixture.BridgeTests.tearDown
    write_catalog = fixture.BridgeTests.write_catalog

    def test_one_bad_highlight_keeps_both_cards_people_and_original_notes(self):
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            person = store.assign_clip_person('sha', name='Lee')['person_id']
            store.add_annotation('sha', 'Older, longer cut', start=14, end=15)
            original_notes = store.annotations('sha')

        clip = self.cat['assets'][0]
        clip['transcript'].append(dict(start=9.8, end=10.06, text='Last word'))
        clip['highlights'].append(dict(seconds=11, note='Past end'))
        (self.project / 'next.mov').write_bytes(b'next card')
        self.cat['assets'].append(dict(id='next', content_id='b', relative_path='next.mov',
                                        duration=15, outline=[dict(start=2, end=7, text='Follow')]))
        self.write_catalog()
        before = (self.notes / 'catalog.json').read_bytes()

        op = self.bridge.queue_snapshot()
        rows = {a['asset_id']: a for a in op['assets']}
        self.assertEqual(rows['next']['markers'][0]['name'], 'Follow')
        first = rows['asset-1']
        self.assertEqual(first['people'], [dict(id=person, name='Lee')])
        self.assertEqual([row['text'] for row in first['transcript']], ['We saw a fox.', 'Last word'])
        self.assertEqual(first['transcript'][-1]['end'], 10)
        self.assertCountEqual([m['name'] for m in first['markers']], ['A red fox', 'Use this detail'])
        self.assertCountEqual([n['text'] for n in first['notes']], [n['text'] for n in original_notes])
        self.assertCountEqual([t['name'] for t in first['tags']], ['Interview', 'Wildlife'])

        self.assertEqual((self.notes / 'catalog.json').read_bytes(), before)
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            self.assertEqual(store.annotations('sha'), original_notes)

    def test_legacy_transcript_and_outline_keep_good_rows_around_bad_rows(self):
        rows = [dict(start=1, end=2, text='First'), dict(start=5, end=3, text='Reversed'),
                dict(start=13, end=14, text='Outside'), dict(start=7, end=8, text='Last')]
        self.cat['assets'][0].update(outline=rows, transcript={'sentences': rows})
        self.write_catalog()
        clip = self.bridge.queue_snapshot()['assets'][0]
        self.assertEqual([m['name'] for m in clip['markers'] if m['source'] == 'ai_visual'],
                         ['First', 'Last'])
        self.assertEqual(clip['transcript'], [rows[0], rows[-1]])

    def test_provided_transcript_past_end_keeps_the_clip(self):
        document = fixture.ProductionTranscriptBridgeTests.native_words(self)
        document['segments'][0]['duration'] = 10
        self.cat['assets'][0]['transcript_json'] = document
        self.write_catalog()
        clip = self.bridge.queue_snapshot()['assets'][0]
        self.assertEqual(clip['asset_id'], 'asset-1')
        validate_adobe(clip['transcript_json'], 10)
        self.assertEqual(clip['transcript_json']['segments'][0]['duration'], 9)

    def test_native_word_exceeds_duration_without_blocking_next_recording(self):
        for key, duration in [('short', 11.8), ('complete', 20)]:
            path = self.notes / '.objects' / key / 'profile' / 'result.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'tracks': [track()]}))
            (self.project / f'{key}.mov').write_bytes(key.encode())
            self.cat['assets'].append(dict(id=key, content_id=key, relative_path=f'{key}.mov',
                                            duration=duration, result_url=f'/notes/.objects/{key}/profile/result.json'))
        self.write_catalog()
        rows = {a['asset_id']: a for a in self.bridge.queue_snapshot()['assets']}
        self.assertEqual(rows['complete']['transcript_status']['state'], 'ready')
        short = rows['short']
        validate_adobe(short['transcript_json'], 11.8)
        words = short['transcript_json']['segments'][-1]['words']
        self.assertEqual(words[-1]['text'], 'changes.')
        self.assertAlmostEqual(words[-1]['start'] + words[-1]['duration'], 11.8)
        original = self.notes / '.objects' / 'short' / 'profile' / 'result.json'
        self.assertEqual(json.loads(original.read_text()), {'tracks': [track()]})

    def test_mic_fallback_keeps_dialogue_in_sync_across_an_invalid_row(self):
        (self.project / 'mic.wav').write_bytes(b'external microphone')
        camera = self.cat['assets'][0]
        camera['synced_audio'] = [dict(asset_id='mic', start=2, end=10, offset_seconds=2)]
        self.cat['assets'].append(dict(
            id='mic', content_id='voice', kind='audio', relative_path='mic.wav', duration=8,
            transcript=[dict(start=2, end=3, text='First line'),
                        dict(start=None, end=5, text='Bad start'),
                        dict(start=7, end=8.4, text='Last line')]))
        self.write_catalog()
        op = self.bridge.queue_snapshot()
        self.assertEqual(op['synced_takes'][0]['mics'], camera['synced_audio'])
        clip = next(row for row in op['assets'] if row['asset_id'] == camera['id'])
        self.assertEqual([(r['start'], r['end'], r['text']) for r in clip['transcript']],
                         [(1, 3, 'We saw a fox.'), (4, 5, 'First line'), (9, 10, 'Last line')])

    def test_missing_optional_words_still_sends_people_and_retries_when_file_arrives(self):
        clip = self.cat['assets'][0]
        clip.update(duration=20, result_url='/notes/.objects/sha/profile/result.json',
                    highlights=[dict(time=2, text='Early catalog')])
        with ProjectStore(self.notes / 'project.sqlite3', project_id='synthetic') as store:
            store.assign_clip_person('sha', name='Jo')
        self.write_catalog()
        worker = PremiereJournalWorker(self.project)
        worker.tick()
        request = self.bridge.exchange / 'request.json'
        op = json.loads(request.read_text())
        asset = op['assets'][0]
        self.assertEqual(asset['people'][0]['name'], 'Jo')
        self.assertIn('Early catalog', [m['name'] for m in asset['markers']])
        self.assertEqual(asset['transcript'], clip['transcript'])
        self.assertIsNone(asset['transcript_json'])
        self.bridge.acknowledge(saved(op))
        path = self.notes / '.objects/sha/profile/result.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'tracks': [track()]}))
        worker.tick()
        fresh = json.loads(request.read_text())
        self.assertEqual(fresh['revision'], 2)
        self.assertTrue(fresh['assets'][0]['transcript_json'])
