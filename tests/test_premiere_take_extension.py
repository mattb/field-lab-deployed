import unittest
from copy import deepcopy
from ditnotes.take_extension import verify_extension


class TakeExtension(unittest.TestCase):
    def setUp(self):
        self.take = dict(
            mics=[dict(asset_id=id, start=0, end=8, offset_seconds=-10) for id in ("old", "new")]
        )
        self.saved = dict(
            extended=True,
            added=["new"],
            camera_tracks=2,
            base=4,
            cuts=[
                dict(start=0, end=2, source_start=4, source_end=6),
                dict(start=3, end=5, source_start=0, source_end=2),
            ],
            mics=[
                dict(asset_id="new", track=5, start=0, end=2, source_start=14, source_end=16),
                dict(asset_id="new", track=5, start=3, end=5, source_start=10, source_end=12),
            ],
        )

    def test_reordered_cuts_and_gap(self):
        verify_extension(self.take, self.saved)
        for change in (dict(track=4), dict(source_start=14.003), dict(end=1.9), dict(asset_id="old")):
            bad = deepcopy(self.saved)
            bad["mics"][0].update(change)
            with self.assertRaises(ValueError):
                verify_extension(self.take, bad)

    def test_missing_duplicate_or_overlapping_readback(self):
        for changes in (
            dict(added=[]),
            dict(base=1),
            dict(added=["new", "new"]),
            dict(mics=self.saved["mics"][:1]),
            dict(cuts=self.saved["cuts"] * 2),
            dict(mics=self.saved["mics"] * 2),
        ):
            with self.assertRaises(ValueError):
                verify_extension(self.take, dict(self.saved, **changes))
