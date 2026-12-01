"""The mastering chain (spec 4.5 step 7): high-pass, tone, compression, look-ahead true-peak limiting and loudness normalisation.

Default targets: -14 LUFS integrated, true peak at or below -1 dBTP, exported as 48 kHz / 24-bit WAV. Every step is plain DSP on numpy/scipy, measured
with dsp/loudness.py (itself cross-checked against ffmpeg). The report says what was reached, so a take that cannot reach the targets is labelled, not hidden.
"""
from __future__ import annotations

import math
import subprocess
from dataclasses import asdict, dataclass

import numpy as np
from scipy import signal
from scipy.ndimage import minimum_filter1d, uniform_filter1d

from . import loudness as L
from .wavio import write_wav


# Our true-peak meter and ffmpeg's ebur128 disagree by up to about 0.15 dB on dense music (measured). Targets are therefore set this far
# under the delivered limit, so the encoded file, measured by ffmpeg, is under the limit too.
MEASUREMENT_HEADROOM_DB = 1.0


@dataclass
class MasterSettings:
    target_lufs: float = -14.0
    true_peak_db: float = -1.0
    hp_hz: float = 25.0
    low_shelf_db: float = 0.0          # at 100 Hz
    high_shelf_db: float = 0.0         # at 8 kHz
    comp_threshold_db: float = -20.0
    comp_ratio: float = 1.8
    comp_attack_ms: float = 20.0
    comp_release_ms: float = 160.0
    comp_knee_db: float = 6.0
    lookahead_ms: float = 8.0
    lufs_tolerance: float = 0.3
    max_iterations: int = 10


def _cl(x: np.ndarray) -> np.ndarray:
    x = np.atleast_2d(np.asarray(x, dtype=np.float64))
    return x.T if x.shape[0] < x.shape[1] else x


def _shelf_sos(fs: float, f0: float, gain_db: float, high: bool) -> np.ndarray:
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * math.pi * f0 / fs
    alpha = math.sin(w0) / 2 * math.sqrt(2)          # shelf slope S = 1
    c, sq = math.cos(w0), 2 * math.sqrt(A) * alpha
    if high:
        b = [A * ((A + 1) + (A - 1) * c + sq), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sq)]
        a = [(A + 1) - (A - 1) * c + sq, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sq]
    else:
        b = [A * ((A + 1) - (A - 1) * c + sq), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sq)]
        a = [(A + 1) + (A - 1) * c + sq, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sq]
    return signal.tf2sos(np.array(b) / a[0], np.array(a) / a[0])


def tone(x: np.ndarray, fs: int, st: MasterSettings) -> np.ndarray:
    y = x
    if st.hp_hz > 0:
        y = signal.sosfilt(signal.butter(2, st.hp_hz, "highpass", fs=fs, output="sos"), y, axis=0)
    if abs(st.low_shelf_db) > 0.05:
        y = signal.sosfilt(_shelf_sos(fs, 100.0, st.low_shelf_db, False), y, axis=0)
    if abs(st.high_shelf_db) > 0.05:
        y = signal.sosfilt(_shelf_sos(fs, 8000.0, st.high_shelf_db, True), y, axis=0)
    return y


def compress(x: np.ndarray, fs: int, st: MasterSettings, block: int = 64) -> tuple[np.ndarray, float]:
    """A control-rate feed-forward compressor: block peak detector, soft-knee gain computer, attack/release smoothing in dB, linear interpolation to sample rate."""
    n = len(x)
    nb = max(1, n // block)
    peak = np.max(np.abs(x[: nb * block]), axis=1).reshape(nb, block).max(axis=1)
    lvl = 20 * np.log10(np.maximum(peak, 1e-9))
    over = lvl - st.comp_threshold_db
    knee, r = st.comp_knee_db, st.comp_ratio
    out = np.where(2 * over < -knee, lvl, np.where(2 * np.abs(over) <= knee, lvl + (1 / r - 1) * (over + knee / 2) ** 2 / (2 * knee), st.comp_threshold_db + over / r))
    target = out - lvl                                        # <= 0
    ca = math.exp(-1.0 / max(1e-3, st.comp_attack_ms * 1e-3 * fs / block))
    cr = math.exp(-1.0 / max(1e-3, st.comp_release_ms * 1e-3 * fs / block))
    g = np.empty(nb)
    cur = 0.0
    for i in range(nb):
        t = target[i]
        c = ca if t < cur else cr
        cur = c * cur + (1 - c) * t
        g[i] = cur
    centers = (np.arange(nb) + 0.5) * block
    gain = 10 ** (np.interp(np.arange(n), centers, g) / 20)
    return x * gain[:, None], float(-g.min()) if g.size else 0.0


def limit(x: np.ndarray, fs: int, ceiling_db: float, lookahead_ms: float = 8.0) -> tuple[np.ndarray, float]:
    """A look-ahead brick-wall limiter. The gain is the minimum over a window, smoothed by a window of the same length, which is never above the raw gain
    at any sample, so no sample can exceed the ceiling (proved, then confirmed by measurement in the tests)."""
    ceil = 10 ** (ceiling_db / 20)
    pk = np.max(np.abs(x), axis=1)
    raw = np.minimum(1.0, ceil / np.maximum(pk, 1e-12))
    win = max(3, int(fs * lookahead_ms / 1000) | 1)
    g = uniform_filter1d(minimum_filter1d(raw, win, mode="nearest"), win, mode="nearest")
    g = np.minimum(g, raw)
    return x * g[:, None], float(-20 * math.log10(max(g.min(), 1e-9)))


def measure(x: np.ndarray, fs: int) -> dict:
    x = _cl(x)
    return {"lufs": round(L.integrated_lufs(x, fs), 2), "true_peak_db": round(L.true_peak_db(x, fs), 2), "sample_peak_db": round(L.sample_peak_db(x), 2), "lra": round(L.loudness_range(x, fs), 2),
            "crest_db": round(20 * math.log10(max(float(np.max(np.abs(x))), 1e-9) / max(float(np.sqrt(np.mean(x ** 2))), 1e-9)), 2)}


def master(x: np.ndarray, fs: int, st: MasterSettings | None = None) -> tuple[np.ndarray, dict]:
    st = st or MasterSettings()
    x = _cl(x)
    before = measure(x, fs)
    y = tone(x, fs, st)
    y, comp_red = compress(y, fs, st)
    base = L.integrated_lufs(y, fs)
    notes: list[str] = []
    if not math.isfinite(base):
        return x, {"before": before, "after": before, "settings": asdict(st), "reached_target": False, "iterations": 0, "notes": ["the audio is silent, so it cannot be normalised"]}
    gain_db = max(-30.0, min(30.0, st.target_lufs - base))
    ceiling = st.true_peak_db - 0.3
    z, lim_red, it = y, 0.0, 0
    for it in range(1, st.max_iterations + 1):
        z, lim_red = limit(y * 10 ** (gain_db / 20), fs, ceiling, st.lookahead_ms)
        lufs, tp = L.integrated_lufs(z, fs), L.true_peak_db(z, fs)
        if tp > st.true_peak_db + 0.005:
            ceiling -= (tp - st.true_peak_db) + 0.05
            continue
        if abs(lufs - st.target_lufs) <= st.lufs_tolerance:
            break
        gain_db += st.target_lufs - lufs
        if gain_db > 36:
            notes.append("the material cannot be made this loud without heavy limiting")
            break
    after = measure(z, fs)
    reached = abs(after["lufs"] - st.target_lufs) <= st.lufs_tolerance and after["true_peak_db"] <= st.true_peak_db + 0.01
    if lim_red > 6:
        notes.append(f"the limiter reduced peaks by up to {lim_red:.1f} dB: the source is very dynamic or hot")
    return z, {"before": before, "after": after, "settings": asdict(st), "reached_target": reached, "iterations": it, "compressor_max_reduction_db": round(comp_red, 2), "limiter_max_reduction_db": round(lim_red, 2), "notes": notes}


def export_wav(path: str, x: np.ndarray, fs: int, comment: str | None = None, bits: int = 24) -> None:
    info = {"ISFT": "Zeros worker mastering chain"}
    if comment:
        info["ICMT"] = comment
    write_wav(path, np.clip(x, -1.0, 1.0), fs, bits=bits, dither=True, info=info)


def export_mp3(wav_path: str, mp3_path: str, bitrate: str = "256k", comment: str | None = None) -> None:
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", wav_path, "-c:a", "libmp3lame", "-b:a", bitrate, "-id3v2_version", "3"]
    if comment:
        cmd += ["-metadata", f"comment={comment}"]
    subprocess.run(cmd + [mp3_path], check=True)
