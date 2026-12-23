"""Seek to the same camera keyframes in batches and bound Vision's distance matrix."""
from pathlib import Path
import json
import hashlib
from itertools import islice
import math
from tempfile import TemporaryDirectory

from .engine import AnalysisError, _run, _save
from .osmo import cube_filter


def _batch_size(video):
    # FFmpeg opens a decoder per input. Keep concurrent decoded pixels bounded
    # even on intraframe cameras, where a sequential pass would decode everything.
    pixels = int(video.get('width') or 4096) * int(video.get('height') or 2160)
    return min(12, max(1, (4 * 4096 * 2160) // pixels))


def _batch(engine, source, video, origin, width, directory, items):
    command = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-copyts', '-filter_threads', '1']
    for _, seconds in items:
        command += ['-threads', '1', '-skip_frame', 'nokey', '-ss', str(seconds),
                    '-noaccurate_seek', '-i', str(source)]
    scale = cube_filter(width) if source.suffix.lower() == '.lrf' else f'scale={width}:-2'
    with TemporaryDirectory(dir=directory) as scratch:
        for slot, _ in enumerate(items):
            # FFmpeg interleaves stderr from concurrent filters. Embed the
            # source timestamp directly in each scratch image's filename.
            pattern = str(Path(scratch)/str(slot)).replace('%','%%') + '_%d.jpg'
            command += ['-map', f"{slot}:{video['index']}", '-an', '-frames:v', '1',
                        '-threads', '1', '-vf', f'trim=end_frame=1,{scale}', '-q:v', '3',
                        '-fps_mode', 'passthrough', '-avoid_negative_ts', 'disabled',
                        '-enc_time_base', '1:1000000', '-frame_pts', '1', pattern]
        try:
            _run(command, engine._remaining())
            paths = sorted(Path(scratch).glob('*.jpg'))
            times = {}
            for path in paths:
                slot, pts = path.stem.split('_')
                times[int(slot)] = path, int(pts)/1_000_000
            if len(paths) != len(items) or times.keys() != set(range(len(items))):
                raise AnalysisError('extraction', 'No decoded keyframe at requested offset')
        except (AnalysisError, ValueError):
            # A decoder may reject parallel inputs or image2 may lack frame
            # timestamps. Retry that group using ordinary independent seeks.
            return [engine._frame(source, seconds, index, width, directory, origin, video['index'])
                    for index, seconds in items]
        rows = []
        for slot, (index, seconds) in enumerate(items):
            path, pts = times[slot]
            image = directory / f'{index:04}.jpg'
            path.replace(image)
            rows.append(dict(seconds=pts-origin, source_pts=pts, requested_seconds=seconds,
                             image=str(image)))
        return rows


def _extract(engine, source, video, origin, width, directory, times):
    size = _batch_size(video)
    items = enumerate(times)
    while batch := list(islice(items, size)):
        yield from _batch(engine, source, video, origin, width, directory, batch)


def _shortlist(frames, duration, limit):
    """Retain regular coverage and high-change moments, including brief shots."""
    if len(frames) <= limit:
        return frames
    # The same time grid is used throughout extraction. A closer sample can
    # replace an earlier one without privileging the last batch of a long take.
    grid = (limit * 2 // 3 - 1) / duration
    closest = {}
    for i, frame in enumerate(frames):
        pos = frame['requested_seconds'] * grid
        slot = round(pos)
        candidate = (abs(pos - slot), i)
        if slot not in closest or candidate < closest[slot]:
            closest[slot] = candidate
    keep = {i for _, i in closest.values()}
    # The final sample also needs the next batch's incoming change score.
    keep.update((0, len(frames)-1))
    for i in sorted(range(len(frames)), key=lambda i: frames[i]['change'], reverse=True):
        keep.add(i)
        if len(keep) == limit:
            break
    for i, row in enumerate(frames):
        if i not in keep:
            Path(row['image']).unlink()
    return [frames[i] for i in sorted(keep)]


def sample_video(engine, source, probe, work, output):
    source = Path(source)
    if source.suffix.lower() == '.osv':
        raise AnalysisError('input', 'Use the matching .LRF for 360° frames.')
    video = next((s for s in probe['streams'] if s['codec_type']=='video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if not video:
        return []
    from PIL import Image
    duration = float(video.get('duration') or probe['format']['duration'])
    origin = float(probe['format'].get('start_time', 0) or 0)
    directory = work/'candidates'
    directory.mkdir()
    offsets = (i*engine.interval for i in range(max(1, math.ceil(duration/engine.interval))))
    # Bound the native selector to 18,336 pairs at the default 12 highlights.
    limit = max(192, engine.max_frames)
    frames, thumbnails, timestamps = [], set(), set()
    previous = None
    for frame in _extract(engine, source, video, origin, 320, directory, offsets):
        path = Path(frame['image'])
        with Image.open(path) as image:
            raw = image.convert('RGB').resize((16,16)).tobytes()
        key = hashlib.sha256(raw).digest()
        if max(raw) < 12 or frame['seconds'] in timestamps or key in thumbnails:
            path.unlink()
            continue
        thumbnails.add(key)
        timestamps.add(frame['seconds'])
        change = 0
        if previous is not None:
            change = sum(abs(a-b) for a,b in zip(raw, previous))
            frames[-1]['change'] += change
        previous = raw
        frames.append(dict(frame, change=change))
        if len(frames) >= limit + 48:
            frames = _shortlist(frames, duration, limit)
    if not frames:
        return []
    selected = _shortlist(frames, duration, limit)
    for frame in selected:
        del frame['change']
    if len(selected)>1:
        if not engine.native.is_file():
            raise AnalysisError('selection', 'Native selector is missing; run prepare-offline')
        _save(work/'candidates.json', {'frames':selected, 'duration':duration})
        _run([str(engine.native),str(work/'candidates.json'),str(work/'selection.json'),
              str(engine.max_frames)], engine._remaining())
        result = json.loads((work/'selection.json').read_text())
        unique = []
        for i in result['selected_indices']:
            if all(result['distances'][i][j]>.25 for j in unique):
                unique.append(i)
        selected = [result['frames'][i] for i in unique]
    refined = output/'frames'
    refined.mkdir(exist_ok=True)
    times = [row['requested_seconds'] for row in selected]
    rows = []
    for frame, high in zip(selected, _extract(engine, source, video, origin, engine.vision_width,
                                             refined, times), strict=True):
        if abs(high['seconds']-frame['seconds'])>.002:
            raise AnalysisError('extraction','Selected full-resolution timestamp differs')
        rows.append(dict(seconds=high['seconds'],source_pts=high['source_pts'],
                         frame=str(Path(high['image']).relative_to(output)),absolute_image=high['image']))
    return rows
