"""Offline diagnostic evidence, never an authorization to remove a file."""
import hashlib
from pathlib import Path
import re
import subprocess
import time


def stream_digest(path, cancel):
    """Fingerprint encoded video and audio payloads in track order, or None.

    Stream copy ignores container tags, timing and non-AV tracks. Equal payloads
    can still represent different edits, timecode or camera metadata.
    """
    path = Path(path)
    if cancel.is_set() or path.suffix.lower() not in {'.mp4', '.mov', '.m4v'}:
        return None
    command = [
        'ffmpeg',
        '-nostdin',
        '-v',
        'error',
        '-xerror',
        '-protocol_whitelist',
        'file',
        '-f',
        'mov',
        '-i',
        str(path.absolute()),
        '-map',
        '0:V',
        '-map',
        '0:a?',
        '-c',
        'copy',
        '-f',
        'streamhash',
        '-hash',
        'sha256',
        'pipe:1',
    ]
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            deadline = time.monotonic() + 600
            try:
                while not cancel.is_set() and time.monotonic() < deadline:
                    try:
                        output, _ = proc.communicate(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                else:
                    return None
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode or cancel.is_set():
                return None
    except OSError:
        return None

    tracks = []
    for line in output.splitlines():
        match = re.fullmatch(rb'\d+,([va]),SHA256=([a-f0-9]{64})', line)
        if not match or match[2] == hashlib.sha256(b'').hexdigest().encode():
            return None
        tracks.append((match[1].decode(), match[2].decode()))
    return tuple(tracks) if tracks and tracks[0][0] == 'v' else None
