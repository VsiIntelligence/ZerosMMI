"""Loudness per ITU-R BS.1770-4 / EBU R128: K-weighted, gated integrated loudness (LUFS) and true peak (dBTP, 4x oversampled).

Cross-checked in tests against ffmpeg's independent ebur128 filter on synthetic signals.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal


def _biquad_high_shelf(fs: float, gain_db: float = 3.999843853973347, q: float = 0.7071752369554196, fc: float = 1681.974450955533):
    """BS.1770 stage 1 (the 'pre-filter' shelf), derived for any sample rate by the bilinear transform as libebur128 does."""
    K = math.tan(math.pi * fc / fs)
    Vh = 10.0 ** (gain_db / 20.0)
    Vb = Vh ** 0.4996667741545416
    a0 = 1.0 + K / q + K * K
    b = np.array([(Vh + Vb * K / q + K * K) / a0, 2.0 * (K * K - Vh) / a0, (Vh - Vb * K / q + K * K) / a0])
    a = np.array([1.0, 2.0 * (K * K - 1.0) / a0, (1.0 - K / q + K * K) / a0])
    return b, a


def _biquad_high_pass(fs: float, q: float = 0.5003270373238773, fc: float = 38.13547087602444):
    """BS.1770 stage 2 (the revised low-frequency B-curve high pass)."""
    K = math.tan(math.pi * fc / fs)
    a0 = 1.0 + K / q + K * K
    return np.array([1.0, -2.0, 1.0]), np.array([1.0, 2.0 * (K * K - 1.0) / a0, (1.0 - K / q + K * K) / a0])


def k_weight(x: np.ndarray, fs: float) -> np.ndarray:
    """Apply the K-weighting filter (high shelf then high pass) along axis 0."""
    b1, a1 = _biquad_high_shelf(fs)
    b2, a2 = _biquad_high_pass(fs)
    return signal.lfilter(b2, a2, signal.lfilter(b1, a1, x, axis=0), axis=0)


def _channels_last(x: np.ndarray) -> np.ndarray:
    x = np.atleast_2d(np.asarray(x, dtype=np.float64))
    return x.T if x.shape[0] < x.shape[1] else x


def _blocks(z: np.ndarray, fs: float, block_s: float, step_s: float) -> np.ndarray:
    """Mean-square energy per block (rows) per channel (columns)."""
    n, ch = z.shape
    blen, step = int(round(block_s * fs)), int(round(step_s * fs))
    if n < blen:
        return np.mean(z ** 2, axis=0, keepdims=True)
    csum = np.vstack([np.zeros((1, ch)), np.cumsum(z ** 2, axis=0)])
    starts = np.arange(0, n - blen + 1, step)
    return (csum[starts + blen] - csum[starts]) / blen


def integrated_lufs(x: np.ndarray, fs: float) -> float:
    """Gated integrated loudness: absolute gate -70 LUFS, relative gate -10 LU, 400 ms blocks with 75% overlap. Channels are weighted 1.0 (L, R, mono)."""
    z = k_weight(_channels_last(x), fs)
    e = _blocks(z, fs, 0.4, 0.1).sum(axis=1)             # sum of channel mean squares per block
    l = -0.691 + 10 * np.log10(np.maximum(e, 1e-12))
    keep = l > -70.0
    if not keep.any():
        return -math.inf
    rel = -0.691 + 10 * math.log10(max(float(np.mean(e[keep])), 1e-12)) - 10.0
    gated = keep & (l > rel)
    if not gated.any():
        return -math.inf
    return float(-0.691 + 10 * math.log10(max(float(np.mean(e[gated])), 1e-12)))


def short_term_lufs(x: np.ndarray, fs: float) -> np.ndarray:
    """Short-term loudness (3 s windows, 1 s hop): for loudness-range style statistics."""
    e = _blocks(k_weight(_channels_last(x), fs), fs, 3.0, 1.0).sum(axis=1)
    return -0.691 + 10 * np.log10(np.maximum(e, 1e-12))


def true_peak_db(x: np.ndarray, fs: float, oversample: int = 4) -> float:
    """Inter-sample ('true') peak in dBTP, estimated on a 4x oversampled signal as BS.1770-4 annex 2 describes."""
    x = _channels_last(x)
    peak = 0.0
    for c in range(x.shape[1]):
        y = signal.resample_poly(x[:, c], oversample, 1)
        peak = max(peak, float(np.max(np.abs(y))) if y.size else 0.0)
    return -math.inf if peak <= 0 else 20 * math.log10(peak)


def sample_peak_db(x: np.ndarray) -> float:
    p = float(np.max(np.abs(x))) if np.size(x) else 0.0
    return -math.inf if p <= 0 else 20 * math.log10(p)


def loudness_range(x: np.ndarray, fs: float) -> float:
    """EBU 3342 style loudness range: the spread (95th minus 10th percentile) of short-term loudness after a -20 LU relative gate."""
    st = short_term_lufs(x, fs)
    st = st[st > -70]
    if st.size < 2:
        return 0.0
    rel = -0.691 + 10 * math.log10(float(np.mean(10 ** ((st + 0.691) / 10)))) - 20
    st = st[st > rel]
    return float(np.percentile(st, 95) - np.percentile(st, 10)) if st.size > 1 else 0.0
