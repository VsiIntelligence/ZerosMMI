"""WAV reading and writing without third-party packages: PCM 16/24/32, float32, WAVE_FORMAT_EXTENSIBLE, and a LIST/INFO chunk for provenance."""
from __future__ import annotations

import struct
import subprocess

import numpy as np


def read_wav(path: str) -> tuple[np.ndarray, int]:
    """Returns float64 samples shaped (n, channels) in [-1, 1] and the sample rate."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            tag, ch, fs, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, ch, fs, bits)
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError("WAV has no fmt or data chunk")
    tag, ch, fs, bits = fmt
    if tag == 3 and bits == 32:
        x = np.frombuffer(raw, "<f4").astype(np.float64)
    elif tag == 3 and bits == 64:
        x = np.frombuffer(raw, "<f8")
    elif tag == 1 and bits == 16:
        x = np.frombuffer(raw, "<i2").astype(np.float64) / 32768.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw[: len(raw) // 3 * 3], np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        x = v.astype(np.float64) / 8388608.0
    elif tag == 1 and bits == 32:
        x = np.frombuffer(raw, "<i4").astype(np.float64) / 2147483648.0
    else:
        raise ValueError(f"unsupported WAV format tag={tag} bits={bits}")
    return x[: len(x) // ch * ch].reshape(-1, ch), fs


def write_wav(path: str, x: np.ndarray, fs: int, bits: int = 24, dither: bool = True, info: dict[str, str] | None = None, seed: int = 0) -> None:
    """Writes integer PCM with TPDF dither (so quantisation noise is uncorrelated) and optional LIST/INFO text such as ICMT (comment) or ISFT."""
    x = np.atleast_2d(np.asarray(x, dtype=np.float64))
    if x.shape[0] < x.shape[1]:
        x = x.T
    n, ch = x.shape
    if bits == 32:
        q = np.round(np.clip(x, -1, 1) * 2147483647.0).astype("<i4").tobytes()
    else:
        scale = float(2 ** (bits - 1))
        y = x * (scale - 1)
        if dither:
            rng = np.random.default_rng(seed)
            y = y + (rng.random(y.shape) - rng.random(y.shape))
        qi = np.clip(np.round(y), -scale, scale - 1).astype(np.int32)
        if bits == 16:
            q = qi.astype("<i2").tobytes()
        elif bits == 24:
            q = qi.reshape(-1).astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
        else:
            raise ValueError("bits must be 16, 24 or 32")
    block = ch * bits // 8
    fmt = struct.pack("<HHIIHH", 1, ch, fs, fs * block, block, bits)
    chunks = [b"fmt " + struct.pack("<I", len(fmt)) + fmt]
    if info:
        items = b""
        for k, v in info.items():
            s = v.encode("utf-8", "replace") + b"\x00"
            if len(s) & 1:
                s += b"\x00"
            items += k.encode()[:4].ljust(4) + struct.pack("<I", len(s)) + s
        chunks.append(b"LIST" + struct.pack("<I", 4 + len(items)) + b"INFO" + items)
    chunks.append(b"data" + struct.pack("<I", len(q)) + q + (b"\x00" if len(q) & 1 else b""))
    body = b"WAVE" + b"".join(chunks)
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)


def read_info(path: str) -> dict[str, str]:
    """The LIST/INFO text items of a WAV (e.g. ICMT), for checking that provenance was embedded."""
    with open(path, "rb") as f:
        data = f.read()
    out, pos = {}, 12
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if cid == b"LIST" and data[pos + 8:pos + 12] == b"INFO":
            p, end = pos + 12, pos + 8 + size
            while p + 8 <= end:
                k, sz = data[p:p + 4].decode("ascii", "replace"), struct.unpack("<I", data[p + 4:p + 8])[0]
                out[k] = data[p + 8:p + 8 + sz].rstrip(b"\x00").decode("utf-8", "replace")
                p += 8 + sz + (sz & 1)
        pos += 8 + size + (size & 1)
    return out


def read_any(path: str, fs: int = 48000, channels: int = 2) -> tuple[np.ndarray, int]:
    """WAV directly, anything else (mp3, ogg, flac, m4a ...) through ffmpeg decoded to float32."""
    if path.lower().endswith((".wav", ".wave")):
        try:
            return read_wav(path)
        except ValueError:
            pass
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", str(channels), "-ar", str(fs), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, "<f4").astype(np.float64).reshape(-1, channels), fs
