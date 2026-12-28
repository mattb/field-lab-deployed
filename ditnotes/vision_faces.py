"""Supplement existing YuNet detections on selected stills, keeping SFace identity space."""
import json
from pathlib import Path
import subprocess
import time

import numpy as np

from .faces import FaceModels

HELPER = Path(__file__).parent / 'native' / 'vision_faces'


def vision_boxes(paths):
    """Batch once per clip. None means unavailable, [] means no face found."""
    if not paths:
        return []
    try:
        raw = subprocess.run([str(HELPER), *map(str, paths)], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=6, check=True)
        batch = json.loads(raw.stdout)
        if isinstance(batch, list) and len(batch) == len(paths):
            return [frame if isinstance(frame, list) else None for frame in batch]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return [None] * len(paths)


def overlaps(a, b):
    """Also catch an inset face box inside a larger one."""
    w = min(a[0]+a[2], b[0]+b[2]) - max(a[0], b[0])
    h = min(a[1]+a[3], b[1]+b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and w*h >= .6 * min(a[2]*a[3], b[2]*b[3])


def pixel_boxes(boxes, shape):
    h, w = shape[:2]
    for box in boxes or ():
        if (isinstance(box, list) and len(box) == 4 and
                all(isinstance(v, (float, int)) and 0 <= v <= 1 for v in box)
                and min(box[2:]) > 0):
            yield np.array(box) * [w, h, w, h]


class VisionFaceModels(FaceModels):
    def load(self):
        if self.detector is None:
            super().load()
            # Keep weaker proposals for corroboration, never admit them on score alone.
            self.detector.setScoreThreshold(.70)

    def _detector_pass(self, image, long_side, max_upscale):
        rows, bad = super()._detector_pass(image, long_side, max_upscale)
        self._passes.append(rows)
        return [r for r in rows if r[-1] > np.float32(.9)], bad

    def _detect_faces(self, image):
        self._passes = []
        rows, stats = super()._detect_faces(image)
        index, boxes = next(self._frames)
        if len(rows) >= self.max_per_frame:
            return rows, stats
        vision = list(pixel_boxes(boxes, image.shape))
        def unseen(r):
            return not any(overlaps(r, old) for old in rows)
        def usable(r):
            return min(r[2:4]) >= self.min_face_pixels and np.linalg.norm(r[4:6]-r[6:8]) >= 12
        # Only spend a third pass on plausible misses. A 960px source often
        # preserves more contrast around goggles than either resized pass.
        if max(image.shape[:2]) > 640 and (any(unseen(b) for b in vision) or
                any(r[-1] >= .75 and unseen(r) for group in self._passes for r in group)):
            _, bad = self._detector_pass(image, 960, 1.)
            stats['detector_passes'] += 1
            stats['invalid_rows'] += bad
        candidates = [(r,i) for i,group in enumerate(self._passes) for r in group if usable(r)]
        for row, i in sorted(candidates, key=lambda pair: -pair[0][-1]):
            if len(rows) >= self.max_per_frame:
                break
            if not unseen(row):
                continue
            if any(overlaps(row, b) for b in vision):
                source = 'vision+yunet'
            elif row[-1] >= .82 and any(j != i and other[-1] >= .75 and overlaps(row, other)
                                        for j,group in enumerate(self._passes) for other in group):
                source = 'yunet-multiscale'
            else:
                continue
            self._extra[f'{index}-{len(rows)}'] = source
            rows.append(row)
        return rows, stats

    def analyze(self, frames, output, *, input_root=None):
        start = time.perf_counter()
        root = Path(input_root or output).resolve()
        paths = [(root / f['frame']).resolve() for f in frames[:self.max_frames]]
        if any(not p.is_relative_to(root) for p in paths):
            raise ValueError('Face frame outside output')
        batch = vision_boxes(paths)
        self._frames = enumerate(batch)
        self._extra = {}
        result = super().analyze(frames, output, input_root=root)
        counts = result['counts']
        counts.update(vision_frames=len(batch)-batch.count(None), vision_unavailable=batch.count(None),
                      vision_added=0, multiscale_added=0)
        kept = []
        for observation in result['observations']:
            source = self._extra.get(observation['detection_id'])
            if source:
                if observation['embedding'] is None:
                    # An unusable extra crop would create a blank Person.
                    (Path(output) / observation['crop']).unlink()
                    counts['cropped'] -= 1
                    continue
                observation['quality_components']['detector'] = source
                counts['vision_added' if source == 'vision+yunet' else 'multiscale_added'] += 1
            kept.append(observation)
        result['observations'] = kept
        result['detection_policy'] = 'yunet-vision-multiscale-v1'
        result['timing']['total_seconds'] = time.perf_counter() - start
        return result
