"""Read camera LTC and Broadcast WAV clocks. All timestamps are seconds on the recording clock."""
from datetime import date, datetime
from fractions import Fraction
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import struct
import subprocess

from . import ltc_native

VERSION = 1
MATCH_VERSION = 2
DECODER = "libltc" if ltc_native.decoder else "builtin"
DETECTOR_RECIPE = "audio-scan-" + DECODER
EXTENSIONS = {".mov", ".mp4", ".wav", ".wave"}
RATES = (24000 / 1001, 24, 25, 30000 / 1001, 30)


# SMPTE ST 12-1 §12.1. A single LTC word addresses a pair of pictures at
# 48/50/60 fps. ffprobe displays the full picture number for high-rate tmcd.
PICTURE_RATES = RATES + tuple(2 * r for r in RATES)


def _picture_rate(rate):
    known = min(PICTURE_RATES, key=lambda r: abs(r - rate))
    return known if abs(known - rate) <= 0.005 else None


def _same_rate(a, b):
    def address_rate(rate):
        known = _picture_rate(rate)
        return known / 2 if known and known > 30 else (known or rate)

    return math.isclose(address_rate(a), address_rate(b), abs_tol=0.001)


def recipe_current(recipe):
    # A temporary fallback should never undo an existing libltc result.
    return recipe == DETECTOR_RECIPE or recipe == "audio-scan-libltc"


def clock_current(record):
    return record.get("clock_version") == VERSION and recipe_current(record.get("clock_recipe"))


def set_clock(record, routing):
    record.update(timecode_audio=routing, clock_version=VERSION, clock_recipe=DETECTOR_RECIPE)


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def _camera_day(fmt):
    tags = fmt.get("tags", {})
    # QuickTime creationdate includes the camera's own local offset. ffprobe
    # usually renders creation_time as UTC. BWF dates are recorder-local.
    explicit = _day(tags.get("com.apple.quicktime.creationdate"))
    if explicit:
        return explicit
    value = tags.get("creation_time")
    if value:
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if stamp.tzinfo is not None and not stamp.utcoffset():
                return stamp.astimezone().date().isoformat()
        except (ValueError, OverflowError, OSError):
            pass
    return _day(value)


def _xml_field(xml, key):
    match = re.search(r"<" + key + r">\s*([^<>]{1,64}?)\s*</" + key + r">", xml, re.I)
    return match[1] if match else None


def _wave(path):
    # Skip payloads without reading them. RF64 stores its true data size in ds64.
    chunks = {}
    with path.open("rb") as f:
        head = f.read(12)
        if head[:4] not in (b"RIFF", b"RF64", b"BW64") or head[8:] != b"WAVE":
            return {}
        for _ in range(128):
            h = f.read(8)
            if len(h) != 8:
                break
            key, size = struct.unpack("<4sI", h)
            if key == b"data" and size == 0xFFFFFFFF and len(chunks.get(b"ds64", b"")) >= 16:
                size = struct.unpack_from("<Q", chunks[b"ds64"], 8)[0]
            if key in (b"fmt ", b"bext", b"iXML", b"ds64") and size <= 262144:
                chunks[key] = f.read(size)
            else:
                f.seek(size, 1)
            f.seek(size % 2, 1)
    fmt, bext = chunks.get(b"fmt ", b""), chunks.get(b"bext", b"")
    if len(fmt) < 16:
        return {}
    sr = int.from_bytes(fmt[4:8], "little")
    if not 8000 <= sr <= 384000:
        return {}
    xml = chunks.get(b"iXML", b"").decode("ascii", "ignore")
    rate = _xml_field(xml, "TIMECODE_RATE")
    try:
        fps = float(Fraction(rate)) if rate else None
    except (ValueError, ZeroDivisionError, OverflowError):
        fps = None
    if fps is not None and not 0 < fps <= 240:
        fps = None
    stamp = _day(bext[320:330].decode("ascii", "ignore")) or _day(_xml_field(xml, "BWF_ORIGINATION_DATE"))
    clocks = []
    if len(bext) >= 346:
        samples = int.from_bytes(bext[338:346], "little")
        # A zeroed timestamp can also be an unset BWF field. Require timecode
        # metadata or independent midnight evidence before accepting it.
        if samples or fps or (stamp and bext[330:338] == b"00:00:00"):
            clocks.append(samples / sr)
    for prefix in ("TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_", "BWF_TIME_REFERENCE_"):
        lo = _xml_field(xml, prefix + "LO")
        hi = _xml_field(xml, prefix + "HI") or "0"
        unit = _xml_field(xml, "TIMESTAMP_SAMPLE_RATE") if prefix.startswith("TIMESTAMP") else None
        if lo and lo.isdecimal() and hi.isdecimal() and max(int(lo), int(hi)) < 2**32:
            denominator = int(unit) if unit and unit.isdecimal() and int(unit) else sr
            clocks.append(((int(hi) << 32) + int(lo)) / denominator)
    if not clocks or min(clocks) >= 86401:
        return {}
    result = dict(kind="wave", clock=clocks[0], day=stamp, rate=fps)
    if max(clocks) - min(clocks) > 1 / sr:
        result["clock_conflict"] = True
    return result


def _fallback_frames(signal):
    """Find forward sync words in bi-phase transition intervals at 48 kHz."""
    import numpy as np

    if not len(signal) or np.max(np.abs(signal)) < 0.0001:
        return
    crossings = np.flatnonzero(np.diff(signal > 0)) + 1
    if len(crossings) < 300:
        return
    widths = np.diff(crossings)
    # A zero takes one bit period. A one takes two half periods.
    pattern = "".join("ss" if c == "1" else "l" for c in "0011111111111101")
    pulses = (
        np.select([(widths >= 7) & (widths <= 16), (widths >= 17) & (widths <= 30)], [ord("s"), ord("l")], 0)
        .astype("uint8")
        .tobytes()
    )
    prev = None
    for match in re.finditer(pattern.encode(), pulses):
        begin, end = match.span()
        if prev is not None and 1580 <= crossings[end] - crossings[prev] <= 2025:
            bits = pulses[prev:begin].replace(b"ss", b"1").replace(b"l", b"0")
            if len(bits) == 64 and not bits.strip(b"01"):

                def field(i, n):
                    return int(bits[i : i + n][::-1], 2)

                def pair(i, n):
                    return field(i, 4) + 10 * field(i + 8, n)

                frame, sec, minute, hour = pair(0, 2), pair(16, 3), pair(32, 3), pair(48, 2)
                if hour < 24 and minute < 60 and sec < 60 and frame < 30:
                    yield int(crossings[prev]), hour * 3600 + minute * 60 + sec, frame, bool(field(10, 1))
        prev = end


def decode_ltc(signal, hint=None):
    import numpy as np

    rows = ltc_native.frames(signal, hint) if ltc_native.decoder else list(_fallback_frames(signal))
    if len(rows) < 6:
        return None
    lengths = [
        b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[2] == a[2] + 1 and 1580 <= b[0] - a[0] <= 2025
    ]
    if len(lengths) < 4:
        return None
    # libltc can extrapolate the first frame boundary. A few samples of
    # startup error can turn 23.976 into 24 on a short burst. The picture
    # rate may itself be rounded, so prefer the observed audio cadence.
    typical = np.median(lengths)
    measured = 48000 / float(np.mean([n for n in lengths if abs(n - typical) <= 5] or lengths))
    rate = min(RATES, key=lambda r: abs(r - measured))
    if abs(rate - measured) > 0.12:
        return None
    nominal = round(rate)
    starts = []
    for pos, seconds, frame, drop in rows:
        minutes = seconds // 60
        if frame >= nominal or (drop and (
            rate != 30000 / 1001 or (minutes % 10 and seconds % 60 == 0 and frame < 2)
        )):
            continue
        number = seconds * nominal + frame - (2 * (minutes - minutes // 10) if drop else 0)
        if rows[0][1] > 23 * 3600 and seconds < 3600:
            number += 86400 * nominal - (2592 if drop else 0)
        starts.append(number / rate - pos / 48000)
    if len(starts) < 6:
        return None
    start = float(np.median(starts))
    if sum(abs(t - start) < 0.002 for t in starts) < max(6, len(rows) * 0.8):
        return None
    return start, rate


def _run(args):
    return subprocess.run(
        args, check=True, timeout=12, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ).stdout


def _embedded(info, video):
    fmt = info.get("format", {})
    tagged = [s for s in info.get("streams", []) if s.get("codec_tag_string") == "tmcd"]
    for stream in tagged + [video, fmt]:
        label = stream.get("tags", {}).get("timecode") or ""
        match = re.fullmatch(r"(\d\d):(\d\d):(\d\d)([:;])(\d\d)", label)
        if not match:
            continue
        h, m, s, drop, frame = match.groups()
        h, m, s, frame = map(int, (h, m, s, frame))
        try:
            hints = (stream.get("r_frame_rate"), stream.get("avg_frame_rate"), video.get("r_frame_rate"))
            rate_hint = next((v for v in hints if v and v not in ("0/0", "0/1")), "0")
            rate = float(Fraction(rate_hint))
        except (ValueError, ZeroDivisionError):
            continue
        known = _picture_rate(rate)
        if not known:
            continue
        nominal = round(known)
        if h >= 24 or m >= 60 or s >= 60 or frame >= nominal:
            continue
        minutes = 60 * h + m
        number = (minutes * 60 + s) * nominal + frame
        if drop == ";":
            skipped = {30000 / 1001: 2, 60000 / 1001: 4}.get(known)
            if not skipped or (m % 10 and not s and frame < skipped):
                continue
            number -= skipped * (minutes - minutes // 10)
        try:
            origin = float(stream.get("start_time", fmt.get("start_time", 0))) - float(fmt.get("start_time", 0))
        except (TypeError, ValueError):
            continue  # Bad tmcd metadata mustn't discard decoded audio timecode.
        if not math.isfinite(origin):
            continue
        return dict(
            kind="embedded",
            clock=number / known - origin,
            rate=known,
            day=_camera_day(fmt),
        )
    return {}


def _windows(duration, deep=False):
    # At most six seconds per track by default. A deliberate retry fills in
    # gaps, while retaining all three normal windows for consistency checks.
    if deep and duration > 4:
        intervals = max(4, min(14, 2 * math.ceil((duration - 2) / 4)))
        for i in range(intervals + 1):
            yield (duration - 2) * i / intervals
        return
    yield 0.0
    if duration > 4:
        yield duration / 2 - 1
    if duration > 2.5:
        yield duration - 2


def _camera(path, wave=None, *, deep=False):
    import numpy as np

    info = json.loads(
        _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=start_time,duration:format_tags=creation_time,com.apple.quicktime.creationdate,timecode:stream=index,codec_type,codec_tag_string,channels,start_time,duration,r_frame_rate,avg_frame_rate:stream_tags=timecode",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    hint = float(Fraction(video.get("r_frame_rate") or "0")) if video.get("r_frame_rate") != "0/0" else None
    observations = []
    routes = []
    for stream in streams:
        count = stream.get("channels", 0)
        if not 1 <= count <= 64 or stream.get("codec_type") != "audio":
            continue
        offset = float(stream.get("start_time", fmt.get("start_time", 0))) - float(fmt.get("start_time", 0))
        duration = float(stream.get("duration") or fmt.get("duration") or 0)
        tone = set()
        for t in _windows(duration, deep):
            seek = ["-ss", str(t + offset)] if t and t + offset > 0 else []
            raw = _run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    *seek,
                    "-i",
                    str(path),
                    "-map",
                    "0:" + str(stream["index"]),
                    "-t",
                    "2",
                    "-ar",
                    "48000",
                    "-f",
                    "f32le",
                    "-",
                ]
            )
            if not raw:
                if t:
                    continue
                raise ValueError("No audio samples available yet")
            audio = np.frombuffer(raw, dtype="<f4").reshape(-1, count)
            for i in range(count):
                result = decode_ltc(audio[:, i], hint)
                if result:
                    clock, rate = result
                    tone.add(i)
                    observations.append(dict(clock=clock - offset - t, rate=rate, at=offset + t,
                                             stream=stream["index"], channel=i))
        routes.append(
            dict(
                stream=stream["index"],
                channels=count,
                ltc_channels=sorted(tone),
                listen_channels=[i for i in range(count) if i not in tone],
            )
        )
    if not observations:
        if wave is not None:
            return wave
        counter = _embedded(info, video)
        if counter and not routes:
            counter["has_clean_audio"] = False
        return counter
    anchor = next(r for r in routes if r["ltc_channels"])
    # LTC is the shared recorder clock. A camera's independent tmcd track may
    # have a different source. Keep muting if the audio clocks disagree.
    # A window past midnight can project the clip start into the previous
    # day. A non-drop 23.976 clock wraps after 24 hours of labelled frames.
    for row in observations:
        r = row["rate"]
        if row["clock"] < 0:
            periods = [86400 * round(r) / r]
            if r == 30000 / 1001:
                periods.append((86400 * 30 - 2592) / r)
            for other in observations:
                if other["rate"] == r and other["clock"] > 23 * 3600:
                    row["clock"] += min(periods, key=lambda p: abs(row["clock"] + p - other["clock"]))
                    break

    # Vote within each channel. Two matching windows can rescue a dropout
    # or a bad section. Duplicating one feed across channels must never
    # override an independent, conflicting timecode feed.
    channels = {}
    for row in observations:
        channels.setdefault((row["stream"], row["channel"]), []).append(row)
    choices = []
    conflict = False
    for windows in channels.values():
        def peers(sample):
            return [w for w in windows if w["rate"] == sample["rate"]
                    and abs(w["clock"] - sample["clock"]) <= 1 / sample["rate"]]
        majority = max((peers(w) for w in windows), key=len)
        if len(majority) <= len(windows) / 2:
            conflict = True
        choices.append((float(np.median([w["clock"] for w in majority])), majority[0]["rate"]))
    clock, rate = choices[0]
    day = wave.get("day") if wave is not None else _camera_day(fmt)
    result = dict(
        anchor,
        kind="wave" if wave is not None else "ltc",
        clock=clock,
        rate=rate,
        day=day,
        audio_streams=routes,
    )
    if wave is None:
        embedded = _embedded(info, video)
        if embedded:
            result["embedded"] = embedded
    result["ltc_windows"] = len(observations)
    result["ltc_agree"] = sum(r["rate"] == rate and abs(r["clock"] - clock) <= 1 / rate
                              for r in observations)
    result["ltc_observations"] = observations[:15]
    if conflict or any(r != rate or abs(c - clock) > 1 / rate for c, r in choices):
        result["clock_conflict"] = True
    if wave and (
        wave.get("clock_conflict")
        or abs(wave["clock"] - clock) > 1 / rate
        or (wave.get("rate") and not _same_rate(wave["rate"], rate))
    ):
        result["clock_conflict"] = True
    return result


@lru_cache(maxsize=2048)
def _read(path, signature):
    if path.suffix.lower() in (".wav", ".wave"):
        wave = _wave(path)
        if signature[2] < 2048 and wave:
            return wave
        return _camera(path, wave)
    return _camera(path)


def probe_evidence(path, *, deep=False):
    """None indicates a retryable probe failure. An empty dict is a completed negative check."""
    path = Path(path)
    if path.suffix.lower() not in EXTENSIONS:
        return {}
    try:
        s = path.stat()
        if deep:
            wave = _wave(path) if path.suffix.lower() in (".wav", ".wave") else None
            return _camera(path, wave, deep=True)
        return dict(_read(path, (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)))
    except (OSError, ValueError, OverflowError, ZeroDivisionError, subprocess.SubprocessError, ImportError):
        return None


def probe_audio(path):
    return probe_evidence(path) or {}


def audio_profile(base, audio):
    """Only LTC sources need a new analysis object when the channel policy changes."""
    if not audio or not audio.get("ltc_channels"):
        return base
    import hashlib

    channels = audio.get("audio_streams") or [audio]
    routing = [(row.get("stream"), row.get("ltc_channels"), row.get("listen_channels")) for row in channels]
    return hashlib.sha256(f"{base}:exclude-ltc-v{VERSION}:{routing}".encode()).hexdigest()[:20]


def recording_day(relative, record):
    stamp = (record.get("timecode_audio") or {}).get("day")
    if stamp and record["timecode_audio"]["kind"] == "wave":
        return stamp
    folder = next(
        (_day(p) for p in Path(relative).parts[:-1] if re.fullmatch(r"20\d{6}", p) and _day(p)), None
    )
    mtime = (record.get("stat") or {}).get("mtime_ns")
    modified = datetime.fromtimestamp(mtime / 1e9).date().isoformat() if mtime else None
    # Recorders with unset clocks can be years off. Prefer the recording date
    # over a later card dump when its timestamp agrees with the file date.
    if stamp and (stamp == modified or stamp == folder):
        return stamp
    # A recorder can write its modification time at the end of a take
    # that began before local midnight. Keep the corroborated start date.
    duration = record.get("duration") or 0
    if stamp and mtime and duration > 0:
        start = datetime.fromtimestamp(mtime / 1e9 - duration)
        if start.date().isoformat() == stamp:
            return stamp
    # A card may be offloaded days after recording. OffShoot preserves the
    # original modification timestamp, even with a stale MOV creation tag.
    if folder and modified and modified < folder:
        return modified
    if folder:
        return folder
    return modified or stamp


def link_audio(assets, records):
    """Publish the clock facts once. The shoot view can join these across volumes."""
    for asset in assets:
        rec = records[asset["relative_path"]]
        asset["audio_check_pending"] = Path(asset["relative_path"]).suffix.lower() in EXTENSIONS and not clock_current(rec)
        for key in ("timecode_audio", "recording_day", "audio_overrides", "audio_match_version", "alternate_wave_day"):
            asset.pop(key, None)
        if rec.get("audio_overrides"):
            asset["audio_overrides"] = rec["audio_overrides"]
        if rec.get("timecode_audio"):
            asset["timecode_audio"] = dict(rec["timecode_audio"])
            asset["recording_day"] = recording_day(asset["relative_path"], rec)
            # A recorder may stamp local wall time while the laptop has since
            # crossed the date line. Use the preserved file date only to
            # propose a sound check, never to publish a clock-only match.
            mtime = (rec.get("stat") or {}).get("mtime_ns")
            if mtime and asset["timecode_audio"]["kind"] == "wave" and asset["recording_day"]:
                local = datetime.fromtimestamp(mtime / 1e9).date()
                if abs((local - date.fromisoformat(asset["recording_day"])).days) == 1:
                    asset["alternate_wave_day"] = local.isoformat()
    match_audio(assets, records)


def recording_aliases(assets):
    """Both active and retired copies refer to the first ingest on their own primary."""
    aliases = {}
    for asset in assets:
        if asset.get("copy_rank", 0):
            continue
        prefix = asset["primary_id"] + "::" if asset.get("primary_id") else ""
        for key in asset.get("recording_ids") or asset.get("retired_ids", ()):
            aliases[prefix + key] = asset["id"]
    return aliases


def canonical_choices(choices, aliases, prefix=""):
    result = {}
    for key, value in choices.items():
        key = key if "::" in key else prefix + key
        target = aliases.get(key, key)
        if target == key or target not in result:
            result[target] = value
    return result


def match_audio(assets, records=None, *, measure=None):
    """Join time intervals on the recording day, including takes crossing midnight."""
    from collections import defaultdict
    from bisect import bisect_left
    waves = defaultdict(list)
    cameras = []
    by_id = {a["id"]: a for a in assets}
    aliases = recording_aliases(assets)
    overrides = defaultdict(dict)
    # An explicit survivor decision (including unlink) wins over a later copy.
    for source in sorted((a for a in assets if a.get("audio_overrides")),
                         key=lambda a: a.get("copy_rank", 0)):
        prefix = source["primary_id"] + "::" if source.get("primary_id") else ""
        winner = overrides[aliases.get(source["id"], source["id"])]
        for key, value in canonical_choices(source["audio_overrides"], aliases, prefix).items():
            winner.setdefault(key, value)
    for asset in assets:
        code = asset.get("timecode_audio") or {}
        day = asset.get("recording_day")
        asset.pop("synced_audio", None)
        asset.pop("audio_candidates", None)
        asset.pop("audio_match_reason", None)
        if code.get("clock") is not None and code.get("kind") != "wave":
            asset["audio_match_version"] = MATCH_VERSION
        if aliases.get(asset["id"], asset["id"]) != asset["id"]:
            continue
        if asset["id"] in overrides:
            cameras.append(asset)
        if code.get("clock_conflict") and code.get("kind") == "wave":
            asset["audio_match_reason"] = "clock_conflict"
        elif not day or code.get("clock") is None or not asset.get("duration"):
            asset["audio_match_reason"] = "no_clock"
        elif code["kind"] == "wave":
            waves[date.fromisoformat(day).toordinal()].append((code["clock"],asset["id"]))
            if asset.get("alternate_wave_day"):
                waves[date.fromisoformat(asset["alternate_wave_day"]).toordinal()].append((code["clock"],asset["id"]))
        elif asset["id"] not in overrides:
            cameras.append(asset)
    for group in waves.values():
        group.sort()
    for camera in cameras:
        code = camera.get("timecode_audio") or {}
        explicit = overrides.get(camera["id"], {})
        choices = explicit.copy()
        methods = {}
        alternatives = {}
        candidates = []
        links = []
        day = camera.get("recording_day")
        if day and camera.get("duration") and not camera.get("audio_match_reason"):
            ordinal = date.fromisoformat(day).toordinal()
            reason = "no_overlap" if waves.get(ordinal) else "no_same_day"
            # Prefer a stable tone over the camera
            # counter, but try the counter first when tone readings are split.
            clocks = [code]
            if code.get("embedded"):
                clocks.insert(0 if code.get("clock_conflict") else 1, code["embedded"])
            for source in clocks:
                for delta in (-1, 0, 1):
                    group = waves.get(ordinal + delta, [])
                    start = source["clock"] - delta * 86400
                    for i in range(bisect_left(group, (start + camera["duration"],))):
                        clock, identity = group[i]
                        if identity in explicit:
                            continue
                        wav = by_id[identity]
                        shift = clock - start
                        if shift + wav["duration"] <= 0:
                            continue
                        if identity in choices:
                            # A long WAV can overlap *both* clocks. Keep one job
                            # and one cached result even if the first clock fails.
                            if len(clocks) > 1 and source is clocks[1] and abs(shift - choices[identity]) > .5:
                                alternatives[identity] = dict(offset_seconds=shift, start=max(0., shift),
                                    end=min(camera["duration"], shift + wav["duration"]))
                            continue
                        rate = wav["timecode_audio"].get("rate")
                        if wav["recording_day"] != date.fromordinal(ordinal + delta).isoformat():
                            method = "day_recovery"
                        elif rate and source.get("rate") and not _same_rate(rate, source["rate"]):
                            method = "rate_recovery"
                        elif source is not code:
                            method = "embedded_recovery"
                        elif (code.get("clock_conflict")
                              or code.get("ltc_agree", 0) < code.get("ltc_windows", 0)
                              or (code.get("embedded") and abs(code["embedded"]["clock"] - source["clock"]) > .5)):
                            method = "ltc_recovery"
                        else:
                            method = source["kind"]
                        methods[identity] = method
                        choices[identity] = shift
            camera["audio_match_reason"] = reason
        for identity, shift in choices.items():
            wav = by_id.get(identity)
            if shift is None:
                camera["audio_match_reason"] = "excluded"
                continue
            if not wav or not camera.get("duration") or not wav.get("duration"):
                continue
            start, stop = max(0.,shift), min(camera["duration"],shift+wav["duration"])
            if stop <= start:
                continue
            label = re.match(r"TX\d+", wav["name"], re.I)
            link = dict(asset_id=identity, offset_seconds=shift, start=start, end=stop,
                        channel_label=label[0] if label else wav["name"])
            if identity in explicit:
                link["manual"] = True
                link["match_method"] = "manual"
            else:
                from .audio_alignment import apply_alignment, current_alignment
                link["match_method"] = methods[identity]
                if identity in alternatives:
                    link["alternate_clock"] = alternatives[identity]
                if methods[identity] != "ltc":
                    link["requires_waveform"] = True
                result = None
                if measure:
                    result = measure(camera, wav, link)
                elif records and records[camera["relative_path"]].get("audio_alignment"):
                    result = current_alignment(records[camera["relative_path"]], records[wav["relative_path"]], link)
                if result:
                    apply_alignment(link, result, camera["duration"], wav["duration"])
                if link.get("requires_waveform") and not link.get("alignment", {}).get("verified"):
                    candidates.append(link)
                    continue
            if link["end"]-link["start"] < 1 and not link.get("manual"):
                link["brief_overlap"] = True
            links.append(link)
            wav["audio_match_reason"] = "linked"
        if candidates:
            camera["audio_candidates"] = candidates
            camera["audio_match_reason"] = ("checking_audio" if any("alignment" not in l for l in candidates)
                                            else "possible_match")
        if links:
            camera["audio_match_reason"] = "manual" if any(l.get("manual") for l in links) else "linked"
            camera["synced_audio"] = sorted(links,key=lambda x:(x["start"],x["channel_label"],x["asset_id"]))
