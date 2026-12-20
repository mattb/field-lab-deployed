"""Local Osmo preview. No proxy writes on the shoot drive."""
import json
from functools import lru_cache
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


def source_profile(base, audio, path):
    """Refresh only Osmo frames when the lens projection changes."""
    from .audio_timecode import audio_profile
    if Path(path).suffix.lower() != '.osv':
        return audio_profile(base, audio)
    import hashlib
    return hashlib.sha256(f'{base}:osmo-cube-194-v1'.encode()).hexdigest()[:20]


def cube_filter(width):
    # Equatorial views followed by the reverse and both poles. No stretched
    # polar regions or subjects split across the edges of a single panorama.
    tile = max(2, width // 6 * 2)
    side = tile * 2
    return (f'[0:v:0]scale={side}:{side}[a];[0:v:1]scale={side}:{side}[b];'
            f'[a][b]hstack,v360=dfisheye:c3x2:ih_fov=194:iv_fov=194:out_forder=lfrbud:'
            f'w={tile*3}:h={tile*2},showinfo[v]')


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


# These are derived editing masters. Never give Premiere a dual-fisheye raw
# clip or the camera's .LRF. Rendering runs outside the journal and SQLite.
def _proxy_path(project, asset):
    sha = asset.get("content_id")
    relative = Path(asset["relative_path"])
    if (
        asset.get("projection") != "dji-dual-fisheye"
        or relative.suffix.lower() != ".osv"
        or relative.is_absolute()
        or ".." in relative.parts
        or asset.get("provisional")
        or not isinstance(sha, str)
        or not re.fullmatch("[a-f0-9]{64}", sha)
        or not 0 < (asset.get("duration") or 0) <= 86400
    ):
        return None
    # No camera filename can escape into a path component. The stable path
    # survives renames and byte-identical copies from another card.
    return project / "_DIT_NOTES" / "osmo-proxies" / f"Osmo 360 - {sha}.mp4"


@lru_cache(maxsize=2048)
def _read_seal(project, path, signature):
    from .server import _open_file
    with _open_file(project, str(path.relative_to(project))) as stream:
        return json.loads(stream.read(1024))


def editing_proxy(project, asset):
    """Only completed, atomically published files within the project."""
    path = _proxy_path(project, asset)
    try:
        if path and path.resolve(strict=True) == path and path.is_file():
            receipt = path.with_suffix(".json")
            st = receipt.lstat()
            seal = _read_seal(project, receipt, (st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns))
            if (
                isinstance(seal, dict)
                and seal.get("sha256") == asset["content_id"]
                and seal.get("bytes") == path.stat().st_size
                and seal["bytes"] > 0
                and abs(seal["duration"] - asset["duration"]) <= 0.1
            ):
                return path
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        pass
    return None


def _encode(source, output, duration, stop, hardware_decode):
    import time

    # The managed macOS build has no libx264. Retry decode independently.
    codec = (
        ["-c:v", "h264_videotoolbox", "-allow_sw", "1"]
        if sys.platform == "darwin"
        else ["-c:v", "libx264", "-preset", "veryfast", "-threads", "2"]
    )
    command = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-v",
        "error",
        *(["-hwaccel", "videotoolbox"] if hardware_decode else []),
        "-threads",
        "3",
        "-f",
        "mov",
        "-i",
        f"/dev/fd/{source.fileno()}",
        "-filter_complex_threads",
        "2",
        "-filter_complex",
        "[0:v:0]scale=960:960[a];[0:v:1]scale=960:960[b];"
        "[a][b]hstack,v360=dfisheye:equirect:ih_fov=194:iv_fov=194:w=1920:h=960[v]",
        "-map",
        "[v]",
        "-map",
        "0:a:0?",
        *codec,
        "-b:v",
        "3M",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-f",
        "mp4",
        f"/dev/fd/{output.fileno()}",
    ]
    deadline = time.monotonic() + max(120, duration * 8)
    with subprocess.Popen(
        command,
        pass_fds=(source.fileno(), output.fileno()),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            while True:
                try:
                    result = process.wait(timeout=0.4)
                    if result:
                        raise subprocess.CalledProcessError(result, "ffmpeg")
                    return
                except subprocess.TimeoutExpired:
                    if stop.is_set() or time.monotonic() > deadline:
                        raise InterruptedError()
        finally:
            if process.poll() is None:
                process.kill()


class LowSpace(OSError):
    pass


def _publish(directory, part, path, asset, duration):
    temporary = ".rendering.json"
    try:
        os.unlink(temporary, dir_fd=directory)
    except FileNotFoundError:
        pass
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o644, dir_fd=directory)
    with os.fdopen(fd, "w") as f:
        json.dump(
            dict(
                sha256=asset["content_id"], bytes=os.stat(part, dir_fd=directory).st_size, duration=duration
            ),
            f,
        )
        f.flush()
        os.fsync(f.fileno())
    os.rename(part, path.name, src_dir_fd=directory, dst_dir_fd=directory)
    os.rename(temporary, path.with_suffix(".json").name, src_dir_fd=directory, dst_dir_fd=directory)
    os.fsync(directory)


def render_proxy(project, asset, stop):
    import fcntl
    from .server import _open_file
    from .library import _stat

    path = _proxy_path(project, asset)
    if not path or stop.is_set():
        return
    notes = project / "_DIT_NOTES"
    if notes.resolve(strict=True) != notes:
        raise ValueError("Invalid notes directory")
    path.parent.mkdir(exist_ok=True)
    if path.parent.resolve(strict=True) != path.parent:
        raise ValueError("Invalid editing directory")
    relative = asset["relative_path"]
    with _open_file(project, relative) as source, _open_file(project, "_DIT_NOTES/state.json") as state:
        record = json.load(state)["paths"][relative]

        def current():
            info = os.fstat(source.fileno())
            return (
                record["sha256"] == asset["content_id"]
                and record["asset_id"] == asset["id"]
                and _stat(project / relative) == record["stat"]
                and (info.st_dev, info.st_ino) == (record["stat"]["device"], record["stat"]["inode"])
            )

        if not current():
            raise ValueError("Recording changed")
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            # Serialize across processes. Never follow a pre-existing partial
            # or truncate another file through a link after interruption.
            lock = os.open(".render.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            with os.fdopen(lock, "rb+") as held:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if editing_proxy(project, asset):
                    return
                part = ".rendering.mp4"
                try:
                    os.unlink(part, dir_fd=directory)
                except FileNotFoundError:
                    pass
                space = os.fstatvfs(directory)
                if space.f_bavail * space.f_frsize < 2_000_000_000 + asset["duration"] * 850000:
                    raise LowSpace("Free space for the Osmo editing preview")
                fd = os.open(
                    part, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o644, dir_fd=directory
                )
                try:
                    with os.fdopen(fd, "rb+") as output:
                        try:
                            _encode(source, output, asset["duration"], stop, sys.platform == "darwin")
                        except subprocess.CalledProcessError:
                            if sys.platform != "darwin" or stop.is_set():
                                raise
                            source.seek(0)
                            output.truncate(0)
                            _encode(source, output, asset["duration"], stop, False)
                        output.seek(0)
                        duration = _duration(output)
                        if abs(duration - asset["duration"]) > 0.1 or stop.is_set() or not current():
                            raise ValueError("Incomplete editing preview")
                        os.fsync(output.fileno())
                    _publish(directory, part, path, asset, duration)
                finally:
                    try:
                        os.unlink(part, dir_fd=directory)
                    except FileNotFoundError:
                        pass
        finally:
            os.close(directory)


class EditingPreviews:
    def __init__(self, project, stop):
        self.project = project
        self.stop = stop
        self.thread = None
        self.retry = {}
        self.status = dict(pending=0, failed=0, low_space=False, rendering=False)

    def tick(self, assets):
        import time

        if self.stop.is_set() or self.thread and self.thread.is_alive():
            return
        pending = {}
        awaiting_hash = 0
        for asset in assets:
            if asset.get("projection") != "dji-dual-fisheye" or asset.get("copy_rank"):
                continue
            path = _proxy_path(self.project, asset)
            if not path:
                awaiting_hash += 1
            elif not editing_proxy(self.project, asset):
                pending[path] = asset
        self.retry = {p: r for p, r in self.retry.items() if p in pending}
        self.status = dict(
            pending=len(pending) + awaiting_hash,
            failed=len(self.retry),
            rendering=False,
            low_space=any(low for _, low in self.retry.values()),
        )
        for path, asset in pending.items():
            if self.retry.get(path, (0, False))[0] > time.monotonic():
                continue

            def render():
                try:
                    render_proxy(self.project, asset, self.stop)
                    self.retry.pop(path, None)
                except (OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                    self.retry[path] = (time.monotonic() + 300, isinstance(exc, LowSpace))

            self.status["rendering"] = True
            self.thread = threading.Thread(target=render, name="osmo-editing-preview", daemon=True)
            self.thread.start()
            return
