"""Local Osmo preview. No proxy writes on the shoot drive."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from urllib.parse import quote

_SEGMENT = 4
_slots = threading.BoundedSemaphore(2)


def _run(source, args, timeout):
    fd = source.fileno()
    return subprocess.run([arg.replace('{source}', f'/dev/fd/{fd}') for arg in args],
                          pass_fds=(fd,), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=timeout, check=True).stdout


def _duration(source):
    data = _run(source, ['ffprobe', '-v', 'error', '-f', 'mov', '-show_entries', 'format=duration',
                         '-of', 'json', '{source}'], 12)
    duration = float(json.loads(data)['format']['duration'])
    if not 0 < duration <= 86400:
        raise ValueError('Invalid recording length')
    return duration


def _playlist(relative, duration, route='osmo'):
    name = quote(Path(relative).name, safe='')
    lines = ['#EXTM3U', '#EXT-X-VERSION:3', f'#EXT-X-TARGETDURATION:{_SEGMENT}',
             '#EXT-X-PLAYLIST-TYPE:VOD', '#EXT-X-INDEPENDENT-SEGMENTS']
    for start in range(0, math.ceil(duration), _SEGMENT):
        lines += [f'#EXTINF:{min(_SEGMENT, duration-start):.6f},', f'{name}?{route}={start}.ts']
    return ('\n'.join(lines) + '\n#EXT-X-ENDLIST\n').encode()


def _segment(source, start):
    codec = (['-c:v','h264_videotoolbox','-allow_sw','1'] if sys.platform == 'darwin'
             else ['-c:v','libx264','-preset','veryfast'])
    return _run(source, ['ffmpeg','-nostdin','-v','error','-ss',str(start),
        *(['-hwaccel','videotoolbox'] if sys.platform == 'darwin' else []), '-threads','3','-f','mov','-i','{source}','-t',str(_SEGMENT),'-filter_complex_threads','2',
        '-filter_complex','[0:v:0]scale=768:768[l];[0:v:1]scale=768:768[r];[l][r]hstack,fps=24[v]',
        '-map','[v]','-map','0:a:0?',*codec,'-pix_fmt','yuv420p','-b:v','4M','-bf','0',
        '-c:a','aac','-ac','2','-output_ts_offset',str(start),'-muxdelay','0','-f','mpegts','pipe:1'], 35)


def serve_preview(handler, root, relative, query, head):
    from .server import _open_file
    if query == 'osmo=proxy':
        for ext in ('.LRF', '.lrf'):
            try:
                handler._file(root, str(Path(relative).with_suffix(ext)), head)
                return
            except FileNotFoundError:
                continue
        handler.send_error(404)
        return
    segment = re.fullmatch(r'osmo=([0-9]{1,5})\.ts', query)
    if not segment and query != 'osmo=playlist':
        handler.send_error(404)
        return
    if not _slots.acquire(timeout=2):
        handler.send_error(503)
        return
    try:
        with _open_file(root, relative) as source:
            duration = _duration(source)
            if segment:
                start = int(segment[1])
                if start % _SEGMENT or start >= duration:
                    handler.send_error(404)
                    return
                source.seek(0)
                body, mime = _segment(source, start), 'video/mp2t'
            else:
                body, mime = _playlist(relative, duration), 'application/vnd.apple.mpegurl'
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        handler.send_error(422)
        return
    finally:
        _slots.release()
    handler.send_response(200)
    handler.send_header('Content-Type', mime)
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    if not head:
        handler.wfile.write(body)
