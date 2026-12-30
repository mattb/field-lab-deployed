"""Recover mis-set recording clocks from speech without trusting repetitive sound."""
import unittest
from unittest.mock import patch

import numpy as np

from ditnotes import audio_alignment as audio


def speech(seed, seconds):
    rng = np.random.default_rng(seed)
    size = seconds * audio._RATE
    # Vary the sound level like syllables and pauses. Each word is broadband.
    gains = np.exp(rng.uniform(-4, 0, seconds * 8))
    return (rng.normal(size=size) * np.repeat(gains, audio._RATE // 8)).astype('f')


class WideComparison(unittest.TestCase):
    def compare(self, camera, mic, prediction):
        rate = audio._RATE
        duration, length = len(camera) / rate, len(mic) / rate
        link = dict(start=max(0, prediction), end=min(duration, prediction + length),
                    offset_seconds=prediction, requires_waveform=True)
        def read(path, start, seconds, route, deadline):
            self.assertGreaterEqual(start, 0)
            self.assertLessEqual(seconds, 60)
            source = camera if path == 'cam' else mic
            return source[round(start * rate):round((start + seconds) * rate)]
        with patch.object(audio, '_samples', side_effect=read) as spy:
            evidence = audio.compare_audio('cam', 'mic', link, {'kind':'embedded'})
            self.assertLessEqual(spy.call_count, 8)
        audio.apply_alignment(link, evidence, duration, length)
        return link

    def test_five_second_error_both_directions_on_a_long_recording(self):
        sound = speech(1, 110)
        camera = sound[12 * audio._RATE:99 * audio._RATE]
        mic = -.7 * sound + .02 * speech(4, 110)
        for prediction in (-17.005, -6.995):
            with self.subTest(prediction=prediction):
                link = self.compare(camera, mic, prediction)
                self.assertAlmostEqual(link['offset_seconds'], -12, delta=.001)
                self.assertTrue(link['alignment']['verified'])
                self.assertEqual(link['alignment']['method'], 'wide')
                self.assertEqual(audio.clock_link(link)['offset_seconds'], prediction)

    def test_tiny_predicted_overlap_can_be_repaired(self):
        cam = speech(7, 12)
        mic = cam[5 * audio._RATE:]
        link = self.compare(cam, mic, 11)
        self.assertAlmostEqual(link['offset_seconds'], 5, delta=.001)
        self.assertEqual(link['start'], 5)
        self.assertTrue(link['alignment']['verified'])

    def test_already_aligned_needs_no_correction(self):
        source = speech(1, 18)
        link = self.compare(source, -source, 0)
        self.assertTrue(link['alignment']['verified'])
        self.assertFalse(link['alignment'].get('applied'))

    def test_reject_silence_unrelated_and_repeated_words(self):
        word = speech(1, 3)
        examples = [(speech(2, 17), speech(3, 22)), (np.zeros(16 * audio._RATE), speech(4, 22)),
                    (np.tile(word, 8), np.tile(word, 10))]
        for i, (cam, mic) in enumerate(examples):
            with self.subTest(case=i):
                link = self.compare(cam, mic, -4.5)
                self.assertEqual(link['offset_seconds'], -4.5)
                self.assertFalse(link['alignment'].get('verified'))

    def test_correlated_envelopes_without_correlated_waveforms_stay_unconfirmed(self):
        # A different voice with identical syllable timing should not pass.
        gain = np.repeat(np.exp(np.random.default_rng(2).uniform(-5, 2, 200)), audio._RATE // 8)
        rng = np.random.default_rng(5)
        cam, mic = rng.normal(size=(2, len(gain))) * gain
        link = self.compare(cam, mic, -6)
        self.assertEqual(link['offset_seconds'], -6)
        self.assertFalse(link['alignment'].get('verified'))
