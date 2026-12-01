"""Audio analysis used to rank takes: clipping, glitches, silence, tempo, key, spectral balance and the energy contour."""
from __future__ import annotations

import numpy as np
from scipy import signal

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])      # Krumhansl-Kessler key profiles
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _cl(x: np.ndarray) -> np.ndarray:
    x = np.atleast_2d(np.asarray(x, dtype=np.float64))
    return x.T if x.shape[0] < x.shape[1] else x


def mono(x: np.ndarray) -> np.ndarray:
    return _cl(x).mean(axis=1)


def clipping(x: np.ndarray, threshold: float = 0.999, min_run: int = 3) -> dict:
    """Runs of at least `min_run` consecutive samples at or beyond the threshold (digital clipping), per channel."""
    x = _cl(x)
    runs, samples = 0, 0
    for c in range(x.shape[1]):
        hit = (np.abs(x[:, c]) >= threshold).astype(np.int8)
        if not hit.any():
            continue
        d = np.diff(np.concatenate([[0], hit, [0]]))
        starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
        lens = ends - starts
        long = lens >= min_run
        runs += int(long.sum())
        samples += int(lens[long].sum())
    return {"runs": runs, "samples": samples, "fraction": samples / max(1, x.size)}


def glitches(x: np.ndarray, fs: int, sigma: float = 14.0, max_ms: float = 3.0) -> dict:
    """Clicks and drop-outs: a sample whose second difference is an outlier against its own 10 ms block, at least 8x the median of the surrounding 60 ms, and at least 20x the activity just before and after it.

    Broadband content (noise, hats, snares) raises its neighbourhood too, so it is not flagged; a discontinuity in otherwise smooth audio is.
    """
    m = mono(x)
    d2 = np.abs(np.diff(m, 2))
    B = max(64, int(fs * 0.01))
    nb = len(d2) // B
    if nb < 4:
        return {"count": 0, "positions_s": []}
    blocks = d2[: nb * B].reshape(nb, B)
    med = np.median(blocks, axis=1)
    mad = np.median(np.abs(blocks - med[:, None]), axis=1)
    thr = np.repeat(med + sigma * 1.4826 * mad + 0.01, B)
    thr = np.concatenate([thr, np.full(len(d2) - nb * B, thr[-1])])
    cand = np.where(d2 > thr)[0]
    k = max(8, int(fs * 0.002))

    def isolated(i: int) -> bool:
        around = float(np.median(d2[max(0, i - 3 * B): i + 3 * B])) + 1e-9
        before = float(np.median(d2[max(0, i - k - 2): max(1, i - 2)])) if i > 3 else 0.0
        after = float(np.median(d2[i + 3: i + 3 + k])) if i + 3 < len(d2) else 0.0
        return d2[i] > 8 * around and d2[i] > 20 * max(before, after, 1e-9)      # a spike, not a peak inside something noisy

    keep = [int(i) for i in cand if isolated(int(i))]
    if not keep:
        return {"count": 0, "positions_s": []}
    groups, cur = [], [keep[0]]
    for i in keep[1:]:
        if i - cur[-1] <= 2:
            cur.append(i)
        else:
            groups.append(cur)
            cur = [i]
    groups.append(cur)
    max_len = max(1, int(fs * max_ms / 1000))
    hits = [g for g in groups if len(g) <= max_len]
    return {"count": len(hits), "positions_s": [round(g[0] / fs, 3) for g in hits[:20]]}


def silence_gaps(x: np.ndarray, fs: int, thresh_db: float = -60.0, min_ms: float = 300.0) -> list[tuple[float, float]]:
    m = np.abs(mono(x))
    win = max(1, int(fs * 0.01))
    env = np.sqrt(np.convolve(m ** 2, np.ones(win) / win, mode="same"))
    quiet = env < 10 ** (thresh_db / 20)
    d = np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]]))
    out = []
    for s, e in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
        if (e - s) / fs * 1000 >= min_ms:
            out.append((round(s / fs, 3), round(e / fs, 3)))
    return out


def _onset_envelope(m: np.ndarray, fs: int, hop: int = 512, n_fft: int = 2048) -> tuple[np.ndarray, float]:
    _, _, S = signal.stft(m, fs, nperseg=n_fft, noverlap=n_fft - hop, boundary=None)
    mag = np.log1p(10 * np.abs(S))
    flux = np.maximum(0, np.diff(mag, axis=1)).sum(axis=0)
    if flux.size > 9:
        flux = flux - signal.medfilt(flux, 9)
    return np.maximum(flux, 0), fs / hop


def tempo_bpm(x: np.ndarray, fs: int, lo: float = 60.0, hi: float = 200.0) -> dict:
    """Tempo from the autocorrelation of the onset envelope, weighted toward 80-160 BPM with credit for the double and half-time peaks."""
    env, rate = _onset_envelope(mono(x), fs)
    if env.size < rate * 3 or env.max() <= 0:
        return {"bpm": None, "confidence": 0.0}
    env = (env - env.mean()) / (env.std() + 1e-9)
    ac = signal.correlate(env, env, mode="full")[env.size - 1:]
    ac /= ac[0] + 1e-9
    grid = np.arange(ac.size)
    best, best_score = None, -1.0
    for bpm in np.arange(lo, hi + 0.25, 0.25):
        lag = rate * 60.0 / bpm
        if 2 * lag >= ac.size:
            continue
        s = np.interp(lag, grid, ac) + 0.5 * np.interp(2 * lag, grid, ac) + 0.25 * np.interp(lag / 2, grid, ac)
        s *= 1.0 - 0.35 * abs(np.log2(max(bpm, 1) / 120.0)) / 2
        if s > best_score:
            best, best_score = float(bpm), float(s)
    return {"bpm": best, "confidence": float(max(0.0, min(1.0, best_score)))}


def chromagram(x: np.ndarray, fs: int) -> np.ndarray:
    """Pitch-class energy of the harmonic content: drums and noise are suppressed with a harmonic/percussive median-filter mask (Fitzgerald 2010)."""
    from scipy.ndimage import median_filter
    n_fft = 16384                       # 2.9 Hz bins at 48 kHz: a semitone at 70 Hz is about 4 Hz, so bass notes land in the right pitch class
    f, _, S = signal.stft(mono(x), fs, nperseg=n_fft, noverlap=n_fft // 2, boundary=None)
    sel = (f >= 58) & (f <= 2000)
    mag = np.abs(S[sel])
    if mag.shape[1] >= 5:
        h = median_filter(mag, size=(1, 9), mode="nearest")
        pcs = median_filter(mag, size=(17, 1), mode="nearest")
        mag = mag * (h > pcs)
    midi = 69 + 12 * np.log2(f[sel] / 440.0)
    pc = np.mod(np.round(midi).astype(int), 12)
    chroma = np.zeros(12)
    np.add.at(chroma, pc, (mag ** 2).sum(axis=1))
    tot = chroma.sum()
    return chroma / tot if tot > 0 else chroma


def key_scores(x: np.ndarray, fs: int) -> list[tuple[str, float]]:
    c = chromagram(x, fs)
    out = []
    for i in range(12):
        for name, prof in ((f"{NOTE_NAMES[i]} major", MAJOR), (f"{NOTE_NAMES[i]} minor", MINOR)):
            r = float(np.corrcoef(c, np.roll(prof, i))[0, 1]) if c.std() > 0 else 0.0
            out.append((name, r))
    return sorted(out, key=lambda kv: -kv[1])


def key_estimate(x: np.ndarray, fs: int) -> dict:
    ks = key_scores(x, fs)
    return {"key": ks[0][0], "correlation": ks[0][1], "runner_up": ks[1][0]}


_SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}


def in_scale_fraction(x: np.ndarray, fs: int, target: str) -> float:
    """Share of the spectral energy (folded to 12 pitch classes) that sits on the target key's seven scale notes. Chance level is about 7/12."""
    parts = target.strip().replace("♯", "#").split()
    if len(parts) < 2 or parts[0].upper() not in {n.upper() for n in NOTE_NAMES}:
        return 0.0
    root = [n.upper() for n in NOTE_NAMES].index(parts[0].upper())
    scale = {(root + d) % 12 for d in _SCALES["minor" if parts[1].lower().startswith("min") else "major"]}
    c = chromagram(x, fs)
    return float(sum(c[p] for p in scale))


def key_adherence(x: np.ndarray, fs: int, target: str) -> float:
    """How well the music stays in the target key, 0 to 1: the better of (a) the in-scale energy mapped from [0.55, 0.9] and (b) the Krumhansl key match
    (1.0 for the target as the strongest key, 0.75 for its relative major/minor). A four-chord loop can fool (b), which is why (a) exists."""
    frac = max(0.0, min(1.0, (in_scale_fraction(x, fs, target) - 0.55) / (0.9 - 0.55)))
    ks = dict(key_scores(x, fs))
    t = target.strip().replace("♯", "#")
    if t not in ks:
        return round(frac, 3)
    top = max(ks, key=ks.get)
    root, mode = t.split()
    ri = NOTE_NAMES.index(root)
    rel = f"{NOTE_NAMES[(ri + 9) % 12]} minor" if mode == "major" else f"{NOTE_NAMES[(ri + 3) % 12]} major"   # relative minor is 9 semitones up from a major root; relative major is 3 up from a minor root
    prof = 1.0 if top == t else 0.75 if top == rel else max(0.0, min(1.0, ks[t]))
    return round(max(frac, prof), 3)


def spectral_balance(x: np.ndarray, fs: int) -> dict:
    f, pxx = signal.welch(mono(x), fs, nperseg=4096)
    total = float(pxx.sum()) + 1e-18
    bands = {"sub": (20, 60), "bass": (60, 250), "low_mid": (250, 500), "mid": (500, 2000), "presence": (2000, 6000), "air": (6000, 20000)}
    return {k: float(pxx[(f >= lo) & (f < hi)].sum() / total) for k, (lo, hi) in bands.items()}


def energy_contour(x: np.ndarray, fs: int, hop_s: float = 0.5) -> np.ndarray:
    m = mono(x)
    h = max(1, int(fs * hop_s))
    return np.array([float(np.sqrt(np.mean(m[i * h:(i + 1) * h] ** 2))) for i in range(len(m) // h)])


def contour_similarity(actual: np.ndarray, planned: np.ndarray) -> float:
    """Correlation between the measured loudness contour and the planned section energies (resampled to one length), mapped to [0, 1]."""
    if actual.size < 3 or planned.size < 3 or actual.std() == 0 or planned.std() == 0:
        return 0.5
    n = min(actual.size, 64)
    a = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, actual.size), actual)
    p = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, planned.size), planned)
    return float(max(0.0, min(1.0, (np.corrcoef(a, p)[0, 1] + 1) / 2)))
