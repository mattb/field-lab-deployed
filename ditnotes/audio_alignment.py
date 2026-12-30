"""Check waveforms in the background. Keep the original clock and apply reliable offsets once."""
import math
from pathlib import Path
import statistics
import subprocess
import time

VERSION = 2
_RATE = 8000
_WINDOW = 5.0
_WIDE_RADIUS = 15.0
_RADIUS = 0.5  # seconds on either side of the timecode prediction


def _reference(routing):
    """Select a clean reference. Mix only channels explicitly cleared by the probe."""
    if routing.get("has_clean_audio") is False:
        return None
    rows = routing.get("audio_streams") or [routing]
    if routing.get("kind") == "embedded" and not routing.get("ltc_channels") and rows == [routing] and "listen_channels" not in routing:
        return ["-map", "0:a:0", "-ac", "1"]
    filters = []
    for row in rows:
        listen = row.get("listen_channels", [])
        if not listen:
            continue
        stream = row["stream"]
        tone = row.get("ltc_channels", [])
        if (type(stream) is not int or not 0 <= stream < 128 or len(listen) > 64
                or any(type(c) is not int or not 0 <= c < 64 or c in tone for c in listen)):
            return None
        mono = "+".join(f"c{c}" for c in listen)
        filters.append(f"[0:{stream}]pan=mono|c0<{mono}[m{len(filters)}]")
    if not filters or len(filters) > 64:
        return None
    labels = "".join(f"[m{i}]" for i in range(len(filters)))
    filters.append(f"{labels}amix=inputs={len(filters)}:normalize=0[reference]")
    return ["-filter_complex", ";".join(filters), "-map", "[reference]"]


def _samples(path, start, length, route, deadline):
    import numpy as np

    timeout = deadline - time.monotonic()
    if timeout <= 0:
        raise TimeoutError()
    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-ss", f"{start:.7f}",
         "-i", str(Path(path).absolute()), *route, "-t", f"{length:.7f}", "-ar", str(_RATE),
         "-f", "f32le", "-"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
    ).stdout
    return np.frombuffer(raw, dtype="<f4")


def _match(camera, mic):
    """Phase correlation tolerates gain, polarity and frequency-response differences."""
    import numpy as np

    n = min(len(camera), len(mic))
    if n < 2 * _RATE:
        return None
    a, b = np.diff(camera[:n]), np.diff(mic[:n])
    if any(not np.all(np.isfinite(x)) or np.max(np.abs(x)) < 1e-6 for x in (a, b)):
        return None
    # A single tone can produce a convincing zero-lag peak at the cut edges.
    # Require at least 10% of the energy outside the strongest eight bins.
    window = np.hanning(n - 1)
    for x in (a, b):
        energy = np.abs(np.fft.rfft(x * window))**2
        if np.partition(energy, -8)[-8:].sum() >= 0.9 * energy.sum():
            return None
    size = 1 << (2 * n - 1).bit_length()
    cross = np.fft.rfft(a, size) * np.fft.rfft(b, size).conj()
    power = np.abs(cross)
    # Suppress weak bins and reject periodic / ambiguous offsets.
    weighted = cross / np.maximum(power, max(float(power.max()) * 1e-5, 1e-14))
    values = np.abs(np.fft.irfft(weighted, size))
    radius = round(_RATE * _RADIUS)
    peaks = np.concatenate((values[-radius:], values[:radius + 1]))
    peak = int(np.argmax(peaks))
    score = float(peaks[peak]) / max(float(np.sqrt(np.mean(peaks**2))), 1e-12)
    if not math.isfinite(score) or score < 9:
        return None
    apart = np.abs(np.arange(len(peaks)) - peak) > 0.015 * _RATE
    if peaks[peak] < 1.4 * peaks[apart].max():
        return None
    return (peak - radius) / _RATE, round(score, 2)


def _energy(samples):
    """One value per 5 ms of sound, insensitive to polarity and microphone gain."""
    import numpy as np
    width = _RATE // 200
    blocks = samples[:len(samples) // width * width].reshape(-1, width)
    # Reduce low frequency rumble in the camera track.
    return np.log(1e-12 + np.mean(np.diff(blocks, axis=1)**2, axis=1, dtype=np.float64))


def _coarse(camera, mic, predicted):
    """Find a distinct shared sound pattern near the predicted sample offset."""
    import numpy as np
    a, b = _energy(camera), _energy(mic)
    if min(len(a), len(b)) < 4 * 200:
        return None
    # Normalize each lag over just its shared interval. This also covers a mic
    # that started after the camera, or stopped before the end of a take.
    lags = np.arange(1 - len(b), len(a))
    i, j = np.maximum(0, lags), np.maximum(0, -lags)
    count = np.minimum(len(a) - i, len(b) - j)
    valid = (count >= 4 * 200) & (np.abs(lags / 200 - predicted) <= _WIDE_RADIUS)
    if not valid.any():
        return None
    i, j, count, lags = i[valid], j[valid], count[valid], lags[valid]

    def stats(x, at):
        def sums(values):
            total = np.cumsum(np.r_[0., values])
            return total[at + count] - total[at]
        mass = sums(x)
        return mass / count, np.maximum(0, sums(x*x) / count - (mass/count)**2)

    ma, va = stats(a, i)
    mb, vb = stats(b, j)
    product = np.correlate(a, b, 'full')[valid] / count
    scores = (product - ma * mb) / np.maximum(np.sqrt(va * vb), 1e-9)
    peak = np.argmax(scores)
    rivals = scores[np.abs(lags - lags[peak]) > 50]
    score = float(scores[peak])
    if not math.isfinite(score) or score < .45 or (len(rivals) and score < 1.1 * rivals.max()):
        return None
    return float(lags[peak] / 200), round(score, 3)


def _windows(start, end):
    if end - start < 4:
        return
    count = 3 if end - start >= 6 else 2
    length = min(_WINDOW, (end - start) / count)
    for i in range(count):
        yield start + i * ((end - start) - length) / (count - 1), length


def _measure(windows, correction=0.):
    out = dict(status="inconclusive", correction_seconds=None, drift_seconds=None,
               checks=0, matches=0, points=[])
    for t, camera, mic in windows:
        out["checks"] += 1
        match = _match(camera, mic)
        if match is not None:
            shift, score = match
            out["matches"] += 1
            out["points"].append(dict(camera_seconds=round(t, 6),
                                      correction_seconds=round(correction + shift, 6), score=score))
    if out["matches"] < 2:
        return out
    offsets = [p["correction_seconds"] for p in out["points"]]
    change = offsets[-1] - offsets[0]
    center = statistics.median(offsets)
    if len(offsets) == 3 and abs(offsets[1] - (offsets[0] + offsets[2]) / 2) > 0.015:
        return out
    if abs(change) > 0.020 and len(offsets) < 3:
        return out
    out.update(correction_seconds=round(center, 6), drift_seconds=round(change, 6))
    out["status"] = "drift" if abs(change) > 0.020 else "offset" if abs(center) > 0.040 else "confirmed"
    return out


def compare_audio(camera_path, wav_path, link, camera_routing, wav_routing=None):
    """Try the second recorder clock if the first yielded no shared sound."""
    result = _compare_clock(camera_path, wav_path, link, camera_routing, wav_routing)
    alternate = link.get("alternate_clock")
    if alternate and result["status"] == "inconclusive":
        other = _compare_clock(camera_path, wav_path, alternate, camera_routing, wav_routing)
        if other["status"] in ("confirmed", "offset"):
            return dict(other, alternate=True)
    return result


def _compare_clock(camera_path, wav_path, link, camera_routing, wav_routing):
    """Try the clock first. If needed, search a bounded stretch of sound in memory.

    Positive correction moves the microphone later on the camera timeline.
    Drift is the change between the first and last matched windows.
    """
    out = _measure(())
    try:
        if any(Path(path).suffix.lower() == ".osv" for path in (camera_path, wav_path)):
            return out
        start, end, offset = (float(link[k]) for k in ("start", "end", "offset_seconds"))
        if not all(map(math.isfinite, (start, end, offset))) or start < max(0.0, offset):
            return out
        route = _reference(camera_routing)
        mic_route = (_reference(wav_routing) if (wav_routing or {}).get("ltc_channels")
                     else ["-map", "0:a:0", "-ac", "1"])
        if not route or not mic_route:
            return out
        deadline = time.monotonic() + 3
        out = _measure((t + length / 2,
                        _samples(camera_path, t, length, route, deadline),
                        _samples(wav_path, t - offset, length, mic_route, deadline))
                       for t, length in _windows(start, end))
        if out["status"] != "inconclusive":
            return out

        # Read at most 42 seconds per file even on a long interview. The local
        # origins may differ where either recording begins near this window.
        middle = (start + end) / 2
        span = _WIDE_RADIUS + 6
        c0, m0 = max(0., middle - span), max(0., middle - offset - span)
        camera = _samples(camera_path, c0, 2 * span, route, deadline)
        mic = _samples(wav_path, m0, 2 * span, mic_route, deadline)
        predicted = offset - c0 + m0
        coarse = _coarse(camera, mic, predicted)
        if not coarse:
            return out
        shift, score = coarse
        # Envelope similarity only nominates a position. Check actual samples
        # at independent points before returning a new alignment.
        def samples(data, t, length):
            pos = round(_RATE * t)
            return data[pos:pos + round(_RATE * length)]
        stop = min(len(camera) / _RATE, shift + len(mic) / _RATE)
        wide = _measure(((c0 + t + length/2, samples(camera, t, length),
                         samples(mic, t - shift, length))
                         for t, length in _windows(max(0., shift), stop)), shift - predicted)
        wide.update(method="wide", envelope_score=score)
        return wide
    except (OSError, subprocess.SubprocessError, ImportError, KeyError, TypeError,
            ValueError, AttributeError, OverflowError):
        out["status"] = "unavailable"
        return out


def clock_link(link):
    """Recover the raw measurement interval from a corrected playback link."""
    if "clock_offset_seconds" not in link:
        return link
    shift = link["clock_offset_seconds"]
    return dict(link, offset_seconds=shift, start=max(0., shift), end=link["clock_end"])


def apply_alignment(link, result, camera_duration, wav_duration):
    """Adjust only a published view. Manual choices and recorder clocks stay intact."""
    if link.get("manual"):
        return
    raw = clock_link(link)
    if raw is not link:
        link.update({k: raw[k] for k in ("offset_seconds", "start", "end")})
        link.pop("clock_offset_seconds")
        link.pop("clock_end")
    evidence = dict(result)
    evidence.pop("applied", None)
    evidence.pop("verified", None)
    link["alignment"] = evidence
    points = evidence.get("points", [])
    if evidence.get("status") not in ("confirmed", "offset") or len(points) < 2:
        return
    # Require strong independent windows within 10 ms of one another. A moving
    # source, inconsistent peaks or a drifting clock should not move the take.
    offsets = [p["correction_seconds"] for p in points]
    limit = _WIDE_RADIUS if evidence.get("method") == "wide" else _RADIUS
    if (any(not math.isfinite(x) or abs(x) > limit for x in offsets)
            or any(p.get("score", 0) < 9 for p in points)
            or max(offsets) - min(offsets) > .010
            or len({p.get("camera_seconds") for p in points}) < 2):
        return
    correction = round(statistics.median(offsets), 6)
    if correction != evidence.get("correction_seconds"):
        return
    base = link.get("alternate_clock") if evidence.get("alternate") else link
    if not base:
        return
    adjusted = base["offset_seconds"] + correction
    start, end = max(0., adjusted), min(camera_duration, adjusted + wav_duration)
    if end <= start:
        return
    evidence["verified"] = True
    if adjusted == link["offset_seconds"]:
        return
    link.update(clock_offset_seconds=link["offset_seconds"], clock_end=link["end"],
                offset_seconds=adjusted, start=start, end=end)
    evidence["applied"] = True


def _signature(camera, wav, link):
    link = clock_link(link)
    # Clip IDs survive ordinary renames. The stat and recipe also guard against
    # bytes or channel routing changing while a comparison is in flight.
    def source(row):
        return [row.get(key) for key in ("asset_id", "stat", "clock_version", "clock_recipe", "timecode_audio")]
    return [VERSION, source(camera), source(wav), link["offset_seconds"], link["start"], link["end"]]


def usable_measurement(result):
    """A partial measurement from a previous run can be rebuilt from the media."""
    if not isinstance(result, dict) or not result.get("status"):
        return False
    if result["status"] not in ("offset", "confirmed"):
        return True
    points = result.get("points", [])
    return isinstance(points, list) and all(
        isinstance(p, dict) and type(p.get("correction_seconds")) in (int, float)
        and type(p.get("score")) in (int, float) and type(p.get("camera_seconds")) in (int, float)
        for p in points)


def current_alignment(camera_record, wav_record, link):
    """Return measured evidence only for the same recordings and clock interval."""
    entry = camera_record.get("audio_alignment", {}).get(wav_record["asset_id"])
    if not entry or not usable_measurement(entry.get("result")):
        return None
    key = _signature(camera_record, wav_record, link)
    if entry.get("signature") == key or (
            entry.get("signature") == [1, *key[1:]]
            and entry["result"].get("status") in ("confirmed", "offset")):
        return entry["result"]
    return None


class AlignmentPass:
    """One short batch on an idle preview tick. No decoding under the project lock."""

    def __init__(self):
        self.completed = None
        self.retry = {}
        self.wake = 0

    def step(self, project, stop, verify):
        from .audio_timecode import clock_current
        from .library import _catalog, _lock, _read, _safe_source, _save, _stat

        notes = project / "_DIT_NOTES"
        catalog = notes / "catalog.json"
        state = notes / "state.json"
        if notes.is_symlink() or not catalog.is_file() or not state.is_file():
            return
        signature = (_stat(catalog), _stat(state))
        if self.completed == signature and time.monotonic() < self.wake:
            return
        inventory = _read(catalog, {})
        assets = {a["id"]: a for a in inventory.get("assets", [])}
        paths = _read(state, {})["paths"]
        finished = []
        deadline = time.monotonic() + 1
        wake = float("inf")

        def same(path, record):
            return (".." not in Path(path).parts and not Path(path).is_absolute()
                    and _safe_source(project/path, project) and _stat(project/path) == record["stat"])

        for cam in assets.values():
            for link in cam.get("synced_audio", []) + cam.get("audio_candidates", []):
                if stop.is_set():
                    return
                take = assets.get(link["asset_id"])
                if not take or link.get("manual"):
                    continue
                a, b = cam["relative_path"], take["relative_path"]
                camera, wav = paths.get(a), paths.get(b)
                if not camera or not wav or not clock_current(camera) or not clock_current(wav):
                    continue
                if any(r["asset_id"] != asset["id"] or r["timecode_audio"] != asset.get("timecode_audio")
                       for r, asset in ((camera, cam), (wav, take))):
                    continue
                result = current_alignment(camera, wav, link)
                # Recover a complete state write interrupted before catalog publication.
                if result is not None:
                    expected = dict(link)
                    apply_alignment(expected, result, cam["duration"], take["duration"])
                    if expected == link and link.get("match_method"):
                        continue
                if time.monotonic() < self.retry.get((a,b), 0):
                    wake = min(wake, self.retry[a,b])
                    continue
                if not same(a, camera) or not same(b, wav):
                    continue
                if result is None:
                    result = compare_audio(project/a, project/b, clock_link(link), camera["timecode_audio"], wav["timecode_audio"])
                if result["status"] == "unavailable":
                    self.retry[a,b] = time.monotonic() + 120
                    wake = 0  # Resume at the next pair on the following tick.
                else:
                    self.retry.pop((a,b), None)
                    finished.append((a, b, link, _signature(camera, wav, link), result))
                if len(finished) >= 4 or time.monotonic() >= deadline:
                    break
            else:
                continue
            break
        if not finished:
            self.completed, self.wake = signature, wake
            return
        if stop.is_set():
            return
        verify()
        with _lock(notes):
            snapshot = _read(state, {})
            fresh = snapshot["paths"]
            identity = _read(notes/"project.json", {})
            if not identity.get("id") or identity["id"] != inventory.get("project", {}).get("id"):
                return
            changed = set()
            for a, b, link, key, result in finished:
                if a not in fresh or b not in fresh or key != _signature(fresh[a], fresh[b], link):
                    continue
                if same(a, fresh[a]) and same(b, fresh[b]):
                    cache = fresh[a].setdefault("audio_alignment", {})
                    cache[fresh[b]["asset_id"]] = dict(signature=key, result=result)
                    changed.add(a)
            if changed and not stop.is_set():
                _save(state, snapshot)
                _catalog(notes, identity, fresh, changed=changed)
