"""Repair optional Premiere word timings without touching the saved analysis."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from ditnotes.premiere_transcript import convert_tracks, project_transcript, validate_adobe
from tests.test_premiere_transcript import track


class NativeTimingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / '_DIT_NOTES/.objects/content/profile/result.json'
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({'tracks': [track()]}))
        self.asset = dict(id='content', duration=11.8, result_url='/notes/.objects/content/profile/result.json')
        self.events = []

    def project(self):
        return project_transcript(self.root, self.asset, timing_issue=lambda *row: self.events.append(row))

    def test_clip_assembled_word_not_tokens_and_replay_diagnostics_on_cache_hit(self):
        before = self.path.read_bytes()
        for _ in range(2):
            self.events.clear()
            doc, state = self.project()
            validate_adobe(doc, 11.8)
            self.assertEqual(state['words'], 3)
            final = doc['segments'][0]['words'][-1]
            self.assertEqual(final['text'], 'changes.')
            self.assertAlmostEqual(final['start'] + final['duration'], 11.8)
            self.assertEqual(self.events, [('word', 11.2, 12., 'trimmed')])
        with self.assertRaises(ValueError):
            project_transcript(self.root, self.asset)
        self.assertEqual(self.path.read_bytes(), before)

    def test_explicit_overrun_and_wholly_late_word(self):
        original, _ = convert_tracks([track()], 20, content_id='content')
        before = copy.deepcopy(original)
        self.asset.update(transcript_json=original, duration=10.9)
        doc, state = self.project()
        self.assertEqual(state['state'], 'ready')
        validate_adobe(doc, 10.9)
        self.assertEqual([w['text'] for w in doc['segments'][0]['words']], ['Sea', 'ice,'])
        self.assertEqual(self.events, [('segment', 10., 12., 'trimmed'),
                                       ('word', 10.6, 11., 'trimmed'),
                                       ('word', 11.2, 12., 'omitted')])
        self.assertEqual(original, before)

    def test_malformed_native_transcript_stays_local_to_clip(self):
        self.path.write_text('{truncated')
        for extra in ({}, {'transcript_json': {'segments': [None]}}, {'transcript_json': {}}):
            self.asset.update(extra)
            doc, state = self.project()
            self.assertIsNone(doc)
            self.assertEqual(state['state'], 'unavailable')
            self.assertEqual(self.events[-1][-1], 'omitted')

    def test_valid_explicit_words_keep_exact_duration_and_representation(self):
        doc, _ = convert_tracks([track()], 20, content_id='content')
        doc['segments'][0]['words'][0]['duration'] = .1
        self.asset.update(transcript_json=doc, duration=20)
        self.assertEqual(json.dumps(self.project()[0]), json.dumps(doc))
        self.assertEqual(self.events, [])

    def test_end_only_word_also_provides_duration_required_by_the_panel(self):
        doc, _ = convert_tracks([track()], 20, content_id='content')
        last = doc['segments'][0]['words'][-1]
        last['end'] = last['start'] + last.pop('duration')
        self.asset.update(transcript_json=doc)
        word = self.project()[0]['segments'][0]['words'][-1]
        self.assertAlmostEqual(word['duration'], .6)
        self.assertEqual(word['end'], 11.8)
        self.assertNotIn('duration', last)

    def test_large_overrun_reports_all_counts_and_bounds_cached_examples(self):
        self.path.write_text(json.dumps({'tracks': [track()] * 40}))
        for _ in range(2):
            self.events.clear()
            self.project()
            self.assertEqual(len(self.events), 40)
            self.assertEqual(sum(e[1] is not None for e in self.events), 24)

    def test_reversed_and_negative_spans_report_original_times(self):
        doc, _ = convert_tracks([track()], 20, content_id='content')
        doc['segments'][0]['duration'] = -2.
        self.asset.update(transcript_json=doc)
        self.assertIsNone(self.project()[0])
        self.assertEqual(self.events, [('segment', 10., 8., 'omitted')])
        self.asset.pop('transcript_json')
        bad = track()
        bad['sentences'][0]['tokens'][0]['start'] = -.1
        self.path.write_text(json.dumps({'tracks': [bad]}))
        self.assertIsNone(self.project()[0])
        self.assertEqual(self.events[-1], ('word', -.1, 10.2, 'omitted'))

    def test_still_refuse_foreign_paths(self):
        self.asset['result_url'] = '/notes/.objects/other/profile/result.json'
        with self.assertRaises(ValueError):
            self.project()
