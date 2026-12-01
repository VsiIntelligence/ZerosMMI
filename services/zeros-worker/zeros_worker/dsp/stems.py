"""Classical stem separation for supplied audio (spec 4.5 step 6). No learned model: these methods run on any CPU and are NOT Demucs-class.

hpss        harmonic-percussive separation by median filtering of the spectrogram (Fitzgerald 2010): sustained tones versus
            clicks and drums. The two parts add back to the input.
centre_side mid/side split: material panned to the centre (vocals, bass, kick) versus material spread across the stereo field.
            Removing the centre also removes centred bass and kick, so the instrumental it gives is an approximation.
Both decompositions are exact, so their reconstruction error is measured and reported. The separation quality is not.
"""
from __future__ import annotations

import numpy as np
from scipy import signal
from scipy.ndimage import median_filter


def _cl(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        return x[:, None]
    return x.T if x.shape[0] < x.shape[1] else x


def hpss(x: np.ndarray, fs: int, kernel: int = 17, n_fft: int = 2048) -> tuple[np.ndarray, np.ndarray]:
    x = _cl(x)
    hop = n_fft // 4
    H = np.zeros_like(x)
    P = np.zeros_like(x)
    for c in range(x.shape[1]):
        _, _, S = signal.stft(x[:, c], fs, nperseg=n_fft, noverlap=n_fft - hop, boundary="zeros")
        mag = np.abs(S)
        mh = median_filter(mag, size=(1, kernel))              # smooth over time: sustained partials survive
        mp = median_filter(mag, size=(kernel, 1))              # smooth over frequency: transients survive
        wh = mh ** 2 / (mh ** 2 + mp ** 2 + 1e-12)
        _, yh = signal.istft(S * wh, fs, nperseg=n_fft, noverlap=n_fft - hop)
        _, yp = signal.istft(S * (1.0 - wh), fs, nperseg=n_fft, noverlap=n_fft - hop)
        H[:, c] = yh[: len(x)]
        P[:, c] = yp[: len(x)]
    return H, P


def centre_side(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Returns (mid, side) as mono signals: L = mid + side and R = mid - side exactly."""
    x = _cl(x)
    if x.shape[1] == 1:
        return x[:, 0], np.zeros(x.shape[0])
    mid = (x[:, 0] + x[:, 1]) / 2.0
    side = (x[:, 0] - x[:, 1]) / 2.0
    return mid, side
