"""Short, seekable previews with the camera's timecode channels excluded."""
from pathlib import Path
import os
import math
import select
import socket
import time
import re
import subprocess
import sys
import threading
from urllib.parse import quote

_SEGMENT = 4
_slots = threading.BoundedSemaphore(2)


def _run(source, args, timeout, connection=None):
    fd = source.fileno()
    command = [arg.replace('{source}', f'/dev/fd/{fd}') for arg in args]
    deadline = time.monotonic() + timeout
    disconnected = select.poll()
    if connection:
        disconnected.register(connection, select.POLLIN)
    with subprocess.Popen(command, pass_fds=(fd,), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        try:
            while True:
                if connection and disconnected.poll(0):
                    if not connection.recv(1, socket.MSG_PEEK):
                        raise ConnectionAbortedError('Preview closed')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    data, _ = process.communicate(timeout=min(.25, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)
        return data


def _playlist(relative, duration, route):
    name = quote(Path(relative).name, safe='')
    lines = ['#EXTM3U', '#EXT-X-VERSION:3', f'#EXT-X-TARGETDURATION:{_SEGMENT}',
             '#EXT-X-PLAYLIST-TYPE:VOD', '#EXT-X-INDEPENDENT-SEGMENTS']
    for start in range(0, math.ceil(duration), _SEGMENT):
        lines += [f'#EXTINF:{min(_SEGMENT, duration-start):.6f},', f'{name}?{route}={start}.ts']
    return ('\n'.join(lines) + '\n#EXT-X-ENDLIST\n').encode()


def _audio(info):
    """Preserve stereo pairs, center unpaired mics and never mix timecode."""
    rows = info.get("audio_streams", [info])
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError("Invalid audio tracks")
    by_stream = {}
    for row in rows:
        stream, listen, tone = row["stream"], row["listen_channels"], row["ltc_channels"]
        count = row.get("channels") or 64
        if (
            type(stream) is not int
            or not 0 <= stream < 128
            or stream in by_stream
            or type(count) is not int
            or not 1 <= count <= 64
            or not isinstance(listen, list)
            or not isinstance(tone, list)
            or any(type(c) is not int or not 0 <= c < count for c in listen + tone)
            or len(set(listen + tone)) != len(listen + tone)
        ):
            raise ValueError("Invalid playback channels")
        by_stream[stream] = row
    if (
        not info["ltc_channels"]
        or by_stream.get(info["stream"], {}).get("ltc_channels") != info["ltc_channels"]
    ):
        raise ValueError("Timecode mapping changed")
    active = [row for row in rows if row["listen_channels"]]
    if not active:
        return ["-an"]
    if len(active) == 1 and len(active[0]["listen_channels"]) == 1:
        return [
            "-map",
            f"0:{active[0]['stream']}",
            "-af",
            f"pan=mono|c0<c{active[0]['listen_channels'][0]}",
            "-ar",
            "48000",
        ]
    # Extra channels are often completely silent. Avoid dividing the live mic
    # by their count. Limit only when simultaneously active inputs would clip.
    filters = []
    for n, row in enumerate(active):
        channels = row["listen_channels"]

        def side(i):
            return "+".join(f"c{c}" for c in channels if c % 2 == i or (c ^ 1) not in channels)

        filters.append(f"[0:{row['stream']}]pan=stereo|c0={side(0)}|c1={side(1)}[s{n}]")
    inputs = "".join(f"[s{i}]" for i in range(len(active)))
    mix = f"amix=inputs={len(active)}:normalize=0:duration=longest," if len(active) > 1 else ""
    filters.append(inputs + mix + "alimiter=limit=0.98:level=false:latency=true[out]")
    return ["-filter_complex", ";".join(filters), "-map", "[out]", "-ar", "48000"]


def _probe(source, container, program="ffprobe", connection=None):
    import json

    result = _run(
        source,
        [
            str(program),
            "-v",
            "error",
            "-f",
            container,
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=codec_name,pix_fmt,width,height",
            "-of",
            "json",
            "{source}",
        ],
        12, connection,
    )
    data = json.loads(result)
    duration = float(data["format"]["duration"])
    if not 0 < duration <= 86400:
        raise ValueError("Invalid media duration")
    return duration, next(iter(data.get("streams", [])), {})


# Reuse only small stream descriptors between playlist, range and sample
# requests. Never retain audio or picture data across requests.
_probes = {}
_probe_lock = threading.Lock()


def _preview_info(source, container, connection):
    info = os.fstat(source.fileno())
    key = (container, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    with _probe_lock:
        cached = _probes.get(key)
    if cached is not None:
        return cached
    result = _probe(source, container, connection=connection)
    with _probe_lock:
        if len(_probes) >= 64:
            _probes.pop(next(iter(_probes)))
        _probes[key] = result
    return result


def _hardware_frames(video):
    # Skip the CPU scale and pixel format conversion for supported sizes.
    width, height = video.get("width", 0), video.get("height", 0)
    return (video.get("codec_name") in ("h264", "hevc")
            and 0 < min(width, height) <= 2160 and max(width, height) <= 4096
            and not (width % 2 or height % 2))


def _encode(video, hardware, *, direct=False):
    # Keep source dimensions on standard camera footage up to UHD/DCI 4K.
    # Larger frames need a bounded browser decode size and segment budget.
    pixels = min(4096 * 2160, int(video.get("width", 1920)) * int(video.get("height", 1080)))
    bitrate = max(3, min(32, round(pixels / 300000)))
    args = [] if direct else [
        "-vf",
        "scale=w='min(if(gte(iw,ih),4096,2160),iw)':h='min(if(gte(iw,ih),2160,4096),ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-pix_fmt",
        "yuv420p",
    ]
    args += [
        "-b:v",
        f"{bitrate}M",
        "-maxrate",
        f"{bitrate*2}M",
        "-bufsize",
        f"{bitrate*2}M",
    ]
    if hardware:
        return args + ["-c:v", "h264_videotoolbox", "-allow_sw", "1"]
    return args + ["-c:v", "libx264", "-threads", "3", "-preset", "veryfast"]


def _segment(source, start, audio, container="mov", video=None, connection=None):
    # Each range must start at a keyframe to support precise arbitrary seeks.
    args = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start)]
    inputs = ["-threads", "3", "-f", container, "-i", "{source}", "-t", str(_SEGMENT)]
    output = [
        *audio,
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-filter_threads",
        "2",
        "-output_ts_offset",
        str(start),
        "-muxdelay",
        "0",
        "-f",
        "mpegts",
        "pipe:1",
    ]
    if container == "wav":
        return _run(source, args + inputs + ["-vn"] + output, 15, connection)
    inputs += ["-map", "0:v:0", "-bf", "0"]
    if sys.platform == "darwin":
        hardware = ["-hwaccel", "videotoolbox"]
        options = [(hardware, False), ([], False)]
        if _hardware_frames(video or {}):
            options.insert(0, (hardware + ["-hwaccel_output_format", "videotoolbox_vld"], True))
        for accelerate, direct in options:
            try:
                return _run(source, args + accelerate + inputs + _encode(video or {}, True, direct=direct) + output, 30, connection)
            except subprocess.CalledProcessError:
                source.seek(0)
    return _run(source, args + inputs + _encode(video or {}, False) + output, 30, connection)


def _sample(source, start, length, audio, container="mov", connection=None):
    return _run(
        source,
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-ss",
            str(start),
            "-f",
            container,
            "-i",
            "{source}",
            "-t",
            str(length),
            "-vn",
            *audio,
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
        ],
        15, connection,
    )


def serve(handler, root, relative, catalog, query, head):
    from .server import _open_file

    info = next(
        (a.get("timecode_audio") for a in catalog["assets"] if a.get("relative_path") == relative), None
    )
    segment = re.fullmatch(r"listen=([0-9]{1,5})\.ts", query)
    sample = re.fullmatch(r"listen=sample&start=([0-9]{1,8})&length=([0-9]{1,5})", query)
    if (
        not info
        or Path(relative).suffix.lower() not in (".mov", ".mp4", ".m4v", ".wav", ".wave")
        or not (segment or sample or query == "listen=playlist")
    ):
        handler.send_error(404)
        return
    if not _slots.acquire(timeout=2):
        handler.send_error(503)
        return
    try:
        audio = _audio(info)
        with _open_file(root, relative) as source:
            container = "wav" if Path(relative).suffix.lower() in (".wav", ".wave") else "mov"
            duration, video = _preview_info(source, container, handler.connection)
            if audio == ["-an"] and container == "wav":
                handler.send_error(404)
                return
            source.seek(0)
            if segment:
                start = int(segment[1])
                if start % _SEGMENT or start >= duration:
                    handler.send_error(404)
                    return
                body, mime = _segment(source, start, audio, container, video, handler.connection), "video/mp2t"
            elif sample:
                start, length = int(sample[1]) / 1000, int(sample[2]) / 1000
                if start >= duration or not 0 < length <= 60 or audio == ["-an"]:
                    handler.send_error(404)
                    return
                body, mime = _sample(source, start, length, audio, container, handler.connection), "audio/mp4"
            else:
                body, mime = _playlist(relative, duration, "listen"), "application/vnd.apple.mpegurl"
    except ConnectionError:
        handler.close_connection = True
        return
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError):
        handler.send_error(422)
        return
    finally:
        _slots.release()
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    if not head:
        handler.wfile.write(body)
