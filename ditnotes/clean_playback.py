"""Short, seekable previews with the camera's timecode channels excluded."""
from pathlib import Path
import re
import subprocess
import sys

from .osmo import _duration, _playlist, _run, _SEGMENT, _slots


def _audio(info):
    """Map only allowlisted channels. Never fall back to the original mix."""
    stream = info["stream"]
    listen, tone = info["listen_channels"], info["ltc_channels"]
    if (
        type(stream) is not int
        or not 0 <= stream < 128
        or not isinstance(listen, list)
        or not isinstance(tone, list)
        or not tone
        or any(type(c) is not int or not 0 <= c < 64 for c in listen + tone)
        or set(listen).intersection(tone)
    ):
        raise ValueError("Invalid playback channels")
    if not listen:
        return ["-an"]
    mix = "+".join("c" + str(c) for c in sorted(set(listen)))
    return ["-map", f"0:{stream}", "-af", "pan=mono|c0<" + mix, "-ar", "48000"]


def _segment(source, start, audio):
    # Decode only the requested window. A keyframe starts every independent segment.
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-ss",
        str(start),
        "-threads",
        "3",
        "-f",
        "mov",
        "-i",
        "{source}",
        "-t",
        str(_SEGMENT),
        "-map",
        "0:v:0",
        *audio,
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-filter_threads",
        "2",
        "-vf",
        "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-pix_fmt",
        "yuv420p",
        "-b:v",
        "3M",
        "-bf",
        "0",
        "-output_ts_offset",
        str(start),
        "-muxdelay",
        "0",
    ]
    end = ["-f", "mpegts", "pipe:1"]
    if sys.platform == "darwin":
        try:
            accelerated = (
                args[: args.index("-threads")] + ["-hwaccel", "videotoolbox"] + args[args.index("-threads") :]
            )
            return _run(source, accelerated + ["-c:v", "h264_videotoolbox", "-allow_sw", "1"] + end, 30)
        except subprocess.CalledProcessError:
            source.seek(0)
    return _run(source, args + ["-c:v", "libx264", "-threads", "3", "-preset", "veryfast"] + end, 30)


def _sample(source, start, length, audio):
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
            "mov",
            "-i",
            "{source}",
            "-t",
            str(length),
            "-vn",
            *audio,
            "-c:a",
            "aac",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
        ],
        15,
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
        or Path(relative).suffix.lower() not in (".mov", ".mp4", ".m4v")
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
            duration = _duration(source)
            source.seek(0)
            if segment:
                start = int(segment[1])
                if start % _SEGMENT or start >= duration:
                    handler.send_error(404)
                    return
                body, mime = _segment(source, start, audio), "video/mp2t"
            elif sample:
                start, length = int(sample[1]) / 1000, int(sample[2]) / 1000
                if start >= duration or not 0 < length <= 60 or not info["listen_channels"]:
                    handler.send_error(404)
                    return
                body, mime = _sample(source, start, length, audio), "audio/mp4"
            else:
                body, mime = _playlist(relative, duration, "listen"), "application/vnd.apple.mpegurl"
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
