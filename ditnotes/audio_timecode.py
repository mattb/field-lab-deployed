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

VERSION = 1
EXTENSIONS = {".mov", ".mp4", ".wav", ".wave"}
RATES = (24000 / 1001, 24, 25, 30000 / 1001, 30)


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def _wave(path):
    # Read RIFF headers only, including when iXML follows the audio payload.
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
            if key in (b"fmt ", b"bext", b"iXML") and size <= 262144:
                chunks[key] = f.read(size)
            else:
                f.seek(size, 1)
            f.seek(size % 2, 1)
    fmt, bext = chunks.get(b"fmt ", b""), chunks.get(b"bext", b"")
    if len(fmt) < 16 or len(bext) < 346:
        return {}
    sr = int.from_bytes(fmt[4:8], "little")
    if not 8000 <= sr <= 384000:
        return {}
    samples = int.from_bytes(bext[338:346], "little")
    xml = chunks.get(b"iXML", b"").decode("ascii", "ignore")
    rate = re.search(r"<TIMECODE_RATE>\s*([\d./]+)\s*</TIMECODE_RATE>", xml)
    if not rate and not samples:
        return {}
    if samples / sr >= 86401:
        return {}
    return dict(
        kind="wave",
        clock=samples / sr,
        day=_day(bext[320:330].decode("ascii", "ignore")),
        rate=float(Fraction(rate[1])) if rate else None,
    )


def _frames(signal):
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

    rows = list(_frames(signal))
    if len(rows) < 6:
        return None
    lengths = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[2] == a[2] + 1]
    if len(lengths) < 4:
        return None
    measured = 48000 / float(np.mean(lengths))
    rate = min(RATES, key=lambda r: abs(r - measured))
    if len(lengths) < 20 and hint and min(abs(hint / r - 1) for r in (rate, rate * 2)) < 0.002:
        rate = min(RATES, key=lambda r: min(abs(r - hint), abs(r * 2 - hint)))
    if abs(rate - measured) > 0.12:
        return None
    nominal = round(rate)
    starts = []
    for pos, seconds, frame, drop in rows:
        if frame >= nominal or (drop and nominal != 30):
            continue
        minutes = seconds // 60
        number = seconds * nominal + frame - (2 * (minutes - minutes // 10) if drop else 0)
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


def _camera(path):
    import numpy as np

    info = json.loads(
        _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=start_time:format_tags=creation_time:stream=index,codec_type,channels,start_time,r_frame_rate",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    fmt = info.get("format", {})
    video = next((s for s in info.get("streams", []) if s["codec_type"] == "video"), {})
    hint = float(Fraction(video.get("r_frame_rate") or "0")) if video.get("r_frame_rate") != "0/0" else None
    for stream in info.get("streams", []):
        count = stream.get("channels", 0)
        if not 1 <= count <= 16 or stream.get("codec_type") != "audio":
            continue
        raw = _run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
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
            raise ValueError("No audio samples available yet")
        audio = np.frombuffer(raw, dtype="<f4").reshape(-1, count)
        codes = {i: result for i in range(count) if (result := decode_ltc(audio[:, i], hint))}
        if not codes:
            continue
        clock, rate = next(iter(codes.values()))
        offset = float(stream.get("start_time", 0)) - float(fmt.get("start_time", 0))
        listen = [i for i in range(count) if i not in codes and np.any(audio[:, i])]
        if not listen:
            listen = [i for i in range(count) if i not in codes]
        return dict(
            kind="ltc",
            clock=clock - offset,
            rate=rate,
            stream=stream["index"],
            channels=count if sum(s.get("codec_type") == "audio" for s in info["streams"]) == 1 else None,
            ltc_channels=list(codes),
            listen_channels=listen,
            day=_day(fmt.get("tags", {}).get("creation_time")),
        )
    return {}


@lru_cache(maxsize=2048)
def _read(path, signature):
    return _wave(path) if path.suffix.lower() in (".wav", ".wave") else _camera(path)


def probe_evidence(path):
    """None indicates a retryable probe failure. An empty dict is a completed negative check."""
    path = Path(path)
    if path.suffix.lower() not in EXTENSIONS:
        return {}
    try:
        s = path.stat()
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

    return hashlib.sha256(f"{base}:exclude-ltc-v{VERSION}".encode()).hexdigest()[:20]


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
    # A card may be offloaded days after recording. OffShoot preserves the
    # original modification timestamp, even with a stale MOV creation tag.
    if folder and modified and modified < folder:
        return modified
    if folder:
        return folder
    return modified or stamp


def link_audio(assets, records):
    """Recompute the view on each inventory publication, including late cards."""
    from bisect import bisect_left

    waves = {}
    cameras = []
    for asset in assets:
        asset.pop("synced_audio", None)
        rec = records[asset["relative_path"]]
        asset["audio_check_pending"] = (
            Path(asset["relative_path"]).suffix.lower() in EXTENSIONS and rec.get("clock_version") != VERSION
        )
        tc = rec.get("timecode_audio")
        if not tc:
            asset.pop("timecode_audio", None)
            continue
        asset["timecode_audio"] = tc
        day = recording_day(asset["relative_path"], rec)
        if not day or not asset.get("duration"):
            continue
        if tc["kind"] == "wave":
            waves.setdefault(day, []).append((tc["clock"], asset["id"], asset))
        else:
            cameras.append((day, asset))
    for group in waves.values():
        group.sort(key=lambda row: row[:2])
    for day, camera in cameras:
        code = camera["timecode_audio"]
        group = waves.get(day, [])
        end = code["clock"] + camera["duration"]
        links = []
        for clock, identity, wav in group[: bisect_left(group, (end,))]:
            rate = wav["timecode_audio"]["rate"]
            if rate and not math.isclose(rate, code["rate"], abs_tol=0.001):
                continue
            shift = clock - code["clock"]
            start = max(0.0, shift)
            stop = min(camera["duration"], shift + wav["duration"])
            if stop <= start:
                continue
            label = re.match(r"TX\d+", wav["name"], re.I)
            links.append(
                dict(
                    asset_id=identity,
                    offset_seconds=shift,
                    start=start,
                    end=stop,
                    channel_label=label[0] if label else wav["name"],
                )
            )
        if links:
            camera["synced_audio"] = sorted(
                links, key=lambda x: (x["start"], x["channel_label"], x["asset_id"])
            )
