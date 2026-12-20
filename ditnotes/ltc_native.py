"""Load the optional libltc adapter once at service startup."""
import ctypes as c
from pathlib import Path


def load(path):
    try:
        decode = c.CDLL(str(path)).field_lab_frames
    except (OSError, AttributeError):
        return None
    decode.argtypes = [c.c_void_p, c.c_size_t, c.c_int, c.c_void_p, c.c_int]
    decode.restype = c.c_int
    return decode


decoder = load(Path(__file__).resolve().parents[1] / "bin/ltc_frames.so")


def frames(signal, hint):
    import numpy as np

    if not len(signal) or not np.isfinite(signal).all():
        return []
    peak = np.max(np.abs(signal))
    if peak < 0.0001:
        return []
    # libltc converts floats to unsigned 8-bit samples internally.
    samples = np.ascontiguousarray(signal * (0.9 / peak), dtype=np.float32)
    rate = hint or 25
    if rate >= 47:
        rate /= 2
    apv = round(48000 / rate) if 23 <= rate <= 31 else 1920
    rows = np.empty((len(samples) // 1500 + 4, 4), dtype=np.int32)
    n = decoder(samples.ctypes.data, len(samples), apv, rows.ctypes.data, len(rows))
    if n < 0:
        raise MemoryError("Could not allocate a timecode decoder")
    return rows[:n].tolist()
