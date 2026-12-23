"""Osmo analysis and direct camera preview playback."""
from pathlib import Path


def analysis_source(path):
    """Keep original IDs, paths and hashes. Only the camera LRF can feed media tools."""
    path = Path(path)
    if path.suffix.lower() != '.osv':
        return path
    for ext in ('.LRF', '.lrf'):
        companion = path.with_suffix(ext)
        if companion.is_file() and not companion.is_symlink() and not companion.samefile(path):
            return companion
    return None


def source_profile(base, audio, path):
    """Keep existing six-view results usable without rescanning a shoot."""
    from .audio_timecode import audio_profile
    if Path(path).suffix.lower() != '.osv':
        return audio_profile(base, audio)
    import hashlib
    return hashlib.sha256(f'{base}:osmo-cube-194-v1'.encode()).hexdigest()[:20]


def cube_filter(width):
    # Equatorial views followed by the reverse and both poles. No stretched
    # polar regions or subjects split across the edges of a single panorama.
    tile = max(2, width // 6 * 2)
    return ('[0:v:0]v360=dfisheye:c3x2:ih_fov=194:iv_fov=194:out_forder=lfrbud:'
            f'w={tile*3}:h={tile*2},showinfo[v]')


def serve_preview(handler, root, relative, query, head):
    if query == 'osmo=proxy':
        for ext in ('.LRF', '.lrf'):
            try:
                handler._file(root, str(Path(relative).with_suffix(ext)), head)
                return
            except FileNotFoundError:
                continue
    handler.send_error(404)
