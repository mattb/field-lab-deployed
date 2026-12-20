"""Check the new microphone items against the edit's actual camera cuts."""
import math


def _times(row):
    if not isinstance(row, dict):
        raise ValueError("Check the synced clip in Premiere.")
    values = [row.get(k) for k in ("start", "end", "source_start", "source_end")]
    if (
        not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in values)
        or values[1] <= values[0]
        or values[3] <= values[2]
    ):
        raise ValueError("Check the time range of the synced clip in Premiere.")
    return values


def verify_extension(take, saved):
    """Existing editor tracks stay untouched. Each added recording gets a new track."""
    cuts = saved.get("cuts")
    added = saved.get("added")
    base = saved.get("base")
    rows = saved.get("mics")
    wanted = {m["asset_id"]: m for m in take["mics"]}
    camera_tracks = saved.get("camera_tracks")
    if (
        not isinstance(cuts, list)
        or not 1 <= len(cuts) <= 500
        or type(base) is not int
        or type(camera_tracks) is not int
        or not 1 <= camera_tracks <= base
        or not isinstance(added, list)
        or not added
        or not isinstance(rows, list)
        or not all(isinstance(m, str) and m in wanted for m in added)
        or len(set(added)) != len(added)
        or len(added) >= len(wanted)
    ):
        raise ValueError("Check the new microphone tracks in Premiere.")
    prior_end = 0
    timeline = []
    for cut in cuts:
        start, end, source, out = _times(cut)
        if start < prior_end or abs(end - start - out + source) > 0.001:
            raise ValueError("Check the camera cuts in Premiere.")
        timeline.append((start - source, source, out))
        prior_end = end
    pos = 0
    for track, asset_id in enumerate(added, base + 1):
        mic = wanted[asset_id]
        before = pos
        for shift, source, out in timeline:
            lo = max(source, mic["start"])
            hi = min(out, mic["end"])
            if lo >= hi:
                continue
            row = rows[pos] if pos < len(rows) else None
            start, end, src_in, src_out = _times(row)
            offset = shift + mic["offset_seconds"]
            if (
                row.get("asset_id") != asset_id
                or type(row.get("track")) is not int
                or row["track"] != track
                or abs(start - shift - lo) > 0.022
                or abs(end - shift - hi) > 0.022
                or abs(start - src_in - offset) > 0.001
                or abs(end - src_out - offset) > 0.001
            ):
                raise ValueError("Check the timing of the new microphone tracks in Premiere.")
            pos += 1
        if before == pos:
            raise ValueError("No matching camera cut for this microphone.")
    if pos != len(rows):
        raise ValueError("Check for extra microphone clips in Premiere.")
