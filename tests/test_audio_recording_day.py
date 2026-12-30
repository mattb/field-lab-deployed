"""Recording day comes from local shoot evidence, even after a later dump."""
from datetime import datetime
import os
import time
import unittest
from unittest.mock import patch

from ditnotes import audio_timecode as tc


class RecordingDayTests(unittest.TestCase):
    def test_nz_midnight_before_delayed_offload(self):
        with patch.dict(os.environ, TZ="Pacific/Auckland"):
            self.addCleanup(time.tzset)
            time.tzset()
            start = tc._camera_day({"tags": {"creation_time": "2026-12-20T10:59:55Z"}})
            self.assertEqual(start, "2026-12-20")
            closed = datetime.fromisoformat("2026-12-20T11:00:05+00:00")
            for rate in tc.RATES:
                with self.subTest(rate=rate):
                    record = dict(timecode_audio=dict(kind="ltc", day=start, rate=rate),
                                  duration=10, stat=dict(mtime_ns=int(closed.timestamp() * 1e9)))
                    self.assertEqual(tc.recording_day("20261223/Ninja/cam.mov", record), start)

    def test_stale_camera_never_overrides_preserved_recording_day(self):
        record = dict(timecode_audio=dict(kind="ltc", day="2018-12-04"),
                      duration=10, stat=dict(mtime_ns=int(datetime(2026, 12, 21, 0, 0, 5).timestamp() * 1e9)))
        self.assertEqual(tc.recording_day("20261223/Ninja/cam.mov", record), "2026-12-21")
