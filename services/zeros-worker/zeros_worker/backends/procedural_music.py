"""A real, dependency-light instrumental renderer: drums, bass, chord pad and a lead from a song blueprint, with sections, energy and seeds.

This is the T0 DRAFT engine and the test engine. It is not an AI model and it has no vocals: its job is to let the whole Song pipeline (plan, takes, ranking,
mastering, exports, section edits) run on any machine, and to give the metrics something real to measure. Each section is seeded by (seed, section index), so
editing one section ("make the chorus bigger") leaves every other section byte-for-byte unchanged. Production quality comes from a model backend (see backends/command.py).
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
PROGRESSIONS = {"major": [[0, 4, 5, 3], [0, 5, 3, 4], [0, 3, 4, 4]], "minor": [[0, 5, 2, 6], [0, 6, 5, 6], [0, 3, 6, 4]]}
PC = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}
GAIN = {"drums": 0.85, "bass": 0.8, "chords": 0.45, "lead": 0.5}


def parse_key(key: str) -> tuple[int, str]:
    parts = key.strip().replace("♯", "#").replace("♭", "b").split()
    root = PC.get(parts[0].upper().replace("♭", "B"), 9)
    return root, ("minor" if len(parts) > 1 and parts[1].lower().startswith("min") else "major")


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _t(n: int, sr: int) -> np.ndarray:
    return np.arange(n) / sr


def _kick(sr: int, vel: float) -> np.ndarray:
    n = int(sr * 0.28); t = _t(n, sr)
    f = 45 + 95 * np.exp(-t * 32)
    y = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 13)
    return y * vel


def _snare(sr: int, rng: np.random.Generator, vel: float) -> np.ndarray:
    n = int(sr * 0.22); t = _t(n, sr)
    b, a = signal.butter(2, [1500 / (sr / 2), 7000 / (sr / 2)], "band")
    noise = signal.lfilter(b, a, rng.standard_normal(n)) * np.exp(-t * 24)
    return (noise * 0.8 + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.45) * vel


def _hat(sr: int, rng: np.random.Generator, vel: float, open_: bool = False) -> np.ndarray:
    n = int(sr * (0.22 if open_ else 0.06)); t = _t(n, sr)
    noise = np.diff(rng.standard_normal(n + 1))
    return noise * np.exp(-t * (16 if open_ else 80)) * vel * 0.35


def _adsr(n: int, sr: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    ia, idd, ir = int(a * sr), int(d * sr), int(r * sr)
    env = np.ones(n) * s
    ia, idd = min(ia, n), min(idd, max(0, n - ia))
    env[:ia] = np.linspace(0, 1, ia, endpoint=False) if ia else env[:ia]
    env[ia:ia + idd] = np.linspace(1, s, idd, endpoint=False) if idd else env[ia:ia + idd]
    ir = min(ir, n)
    if ir:
        env[n - ir:] *= np.linspace(1, 0, ir)
    return env


def _bass(sr: int, f: float, dur: float, vel: float) -> np.ndarray:
    n = int(sr * dur); t = _t(n, sr)
    saw = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 7))
    y = (np.sin(2 * np.pi * f * t) * 0.8 + saw * 0.35) * _adsr(n, sr, 0.005, 0.08, 0.65, 0.06)
    return signal.lfilter(*signal.butter(2, 700 / (sr / 2)), y) * vel


def _pad(sr: int, hzs: list[float], dur: float, vel: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    n = int(sr * dur); t = _t(n, sr)
    left, right = np.zeros(n), np.zeros(n)
    for f in hzs:
        for cents, pan in ((-7, 0), (0, 0.5), (7, 1)):
            ff = f * 2 ** (cents / 1200)
            ph = rng.random() * 2 * math.pi
            v = sum(np.sin(2 * np.pi * ff * k * t + ph) / k for k in (1, 2, 3, 4))
            left += v * (1 - pan * 0.6); right += v * (0.4 + pan * 0.6)
    env = _adsr(n, sr, 0.15, 0.2, 0.8, min(0.35, dur / 2)) * vel / max(1, len(hzs) * 2.2)
    b, a = signal.butter(2, 2200 / (sr / 2))
    return signal.lfilter(b, a, left) * env, signal.lfilter(b, a, right) * env


def _pluck(sr: int, f: float, dur: float, vel: float) -> np.ndarray:
    n = int(sr * dur); t = _t(n, sr)
    y = np.sin(2 * np.pi * f * t) * np.exp(-t * 5) + 0.5 * np.sin(4 * np.pi * f * t) * np.exp(-t * 9) + 0.25 * np.sin(6 * np.pi * f * t) * np.exp(-t * 14)
    y[: int(sr * 0.002)] *= np.linspace(0, 1, int(sr * 0.002))
    return y * vel * 0.6


def _put(buf: np.ndarray, start: int, y: np.ndarray, pan: float = 0.5) -> None:
    if start >= len(buf):
        return
    y = y[: len(buf) - start].copy()
    f = min(len(y), 288)                            # every note ends on a 6 ms fade: a note cut off mid-sine is a click
    if f:
        y[len(y) - f:] *= np.linspace(1.0, 0.0, f)
    l, r = math.cos(pan * math.pi / 2), math.sin(pan * math.pi / 2)
    buf[start:start + len(y), 0] += y * l * 1.414 / 1.0 * 0.707
    buf[start:start + len(y), 1] += y * r * 1.414 / 1.0 * 0.707


def _reverb(x: np.ndarray, sr: int, seed: int, wet: float = 0.22, length: float = 0.9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(sr * length)
    ir = rng.standard_normal((n, 2)) * np.exp(-np.arange(n) / (sr * 0.22))[:, None]
    ir /= np.sqrt((ir ** 2).sum(axis=0, keepdims=True)) + 1e-9
    out = np.stack([signal.fftconvolve(x[:, c], ir[:, c])[: len(x)] for c in range(2)], axis=1)
    return x * (1 - wet) + out * wet * 2.5


def default_sections(total_bars: int = 16) -> list[dict]:
    plan = [("intro", 2, 0.3, False), ("verse", 4, 0.5, True), ("chorus", 4, 0.85, True), ("verse", 2, 0.55, True), ("chorus", 2, 0.9, True), ("outro", 2, 0.3, False)]
    out = [{"name": n, "bars": b, "energy": e, "vocals": v} for n, b, e, v in plan]
    scale = total_bars / sum(s["bars"] for s in out)
    for s in out:
        s["bars"] = max(1, round(s["bars"] * scale))
    return out


def render(blueprint: dict, seed: int = 1, fs: int = 48000) -> dict:
    """Returns {'mix': (n,2) float64 in [-0.9, 0.9], 'stems': {...}, 'sections': [...], 'fs': fs, 'vocal_windows': [...], 'seconds': float}."""
    tempo = float(blueprint.get("tempo", 100))
    root, mode = parse_key(blueprint.get("key", "A minor"))
    secs = blueprint.get("sections") or default_sections()
    beat = 60.0 / tempo
    bar_s = beat * 4
    tail = int(fs * 1.0)
    starts, t0 = [], 0.0
    for s in secs:
        starts.append(t0)
        t0 += s["bars"] * bar_s
    total = int(t0 * fs) + tail
    stems = {k: np.zeros((total, 2)) for k in GAIN}
    scale = [(root + d) % 12 for d in SCALES[mode]]
    prog_all = PROGRESSIONS[mode]
    meta, vocal_windows = [], []
    for si, sec in enumerate(secs):
        rng = np.random.default_rng([seed, si, int(sec["energy"] * 100) if not sec.get("muted") else 7])
        prog = prog_all[(seed + si // 3) % len(prog_all)]
        e = float(sec["energy"])
        muted = set(sec.get("muted", []))
        extra = set(sec.get("extra", []))
        sec_t0 = starts[si]
        for bar in range(int(sec["bars"])):
            deg = prog[bar % 4]
            chord_pcs = [scale[(deg + k) % 7] for k in (0, 2, 4)]
            bt0 = sec_t0 + bar * bar_s
            base = int(bt0 * fs)
            last_bar = bar == sec["bars"] - 1
            if "chords" not in muted:
                hzs = [hz(48 + ((p - 0) % 12) + (12 if k else 0)) for k, p in enumerate(chord_pcs)]
                if e > 0.6 or "strings" in extra:
                    hzs += [h * 2 for h in hzs[:2]]
                pl, pr = _pad(fs, hzs, bar_s + 0.3, 0.55 + 0.45 * e, rng)
                stems["chords"][base:base + len(pl), 0] += pl[: total - base]
                stems["chords"][base:base + len(pr), 1] += pr[: total - base]
            if e >= 0.3 and "bass" not in muted:
                pat = [1, 0, 0, 1, 0, 1, 0, 0] if e < 0.7 else [1, 0, 1, 1, 0, 1, 1, 0]
                if rng.random() < 0.4:
                    pat = [1, 0, 0, 0, 1, 0, 0, 1]
                root_midi = 36 + chord_pcs[0] % 12
                for i, on in enumerate(pat):
                    if on:
                        note = _bass(fs, hz(root_midi + (12 if (i == 7 and rng.random() < 0.3) else 0)), beat * 0.45, 0.7 + 0.3 * rng.random())
                        _put(stems["bass"], base + int(i * beat / 2 * fs), note, 0.5)
            if e >= 0.35 and "drums" not in muted:
                kicks = [0, 2] if e < 0.7 else [0, 1.5, 2, 3.5] if rng.random() < 0.5 else [0, 2, 2.5]
                for kb in kicks:
                    _put(stems["drums"], base + int(kb * beat * fs), _kick(fs, 0.9), 0.5)
                for sb in (1, 3):
                    _put(stems["drums"], base + int(sb * beat * fs), _snare(fs, rng, 0.75 + 0.15 * rng.random()), 0.5)
                steps = 8 if e < 0.65 else 16
                swing = 0.06 * (seed % 3) * beat
                for i in range(steps):
                    off = i * 4 * beat / steps + (swing if i % 2 else 0)
                    _put(stems["drums"], base + int(off * fs), _hat(fs, rng, (0.9 if i % 4 == 0 else 0.5) * (0.7 + 0.3 * e), open_=(i % 8 == 6)), 0.55)
                if last_bar and e >= 0.5:
                    for k in range(4):
                        _put(stems["drums"], base + int((3 + k / 4) * beat * fs), _snare(fs, rng, 0.45 + 0.1 * k), 0.5)
            if (e >= 0.45 or sec["name"] == "chorus" or "lead" in extra) and "lead" not in muted:
                idx = (seed * 3 + bar) % 7
                t_beat = 0.0
                while t_beat < 4 - 1e-6:
                    dur = float(rng.choice([0.5, 0.5, 1.0, 1.0, 1.5]))
                    dur = min(dur, 4 - t_beat)
                    if rng.random() > 0.2:
                        strong = abs(t_beat % 2) < 1e-6
                        if strong:
                            cand = [d for d in range(7) if scale[d] in chord_pcs] or list(range(7))
                            idx = int(min(cand, key=lambda d: abs(d - idx)))
                        else:
                            idx = int(np.clip(idx + rng.choice([-2, -1, 1, 2]), 0, 13) % 7)
                        octave = 72 if sec["name"] == "chorus" or e > 0.75 else 60
                        midi = octave + scale[idx % 7]
                        _put(stems["lead"], base + int(t_beat * beat * fs), _pluck(fs, hz(midi), max(0.3, dur * beat * 1.1), 0.7 + 0.3 * e), 0.62)
                    t_beat += dur
        meta.append({"name": sec["name"], "start_s": round(sec_t0, 3), "end_s": round(sec_t0 + sec["bars"] * bar_s, 3), "energy": e, "bars": sec["bars"]})
        if sec.get("vocals"):
            vocal_windows.append((round(sec_t0, 3), round(sec_t0 + sec["bars"] * bar_s, 3)))
    wet = {"chords": _reverb(stems["chords"], fs, seed, 0.3), "lead": _reverb(stems["lead"], fs, seed + 1, 0.25)}
    stems.update(wet)
    # fixed gain and a memoryless soft clip (|mix| < 0.8): nothing depends on the whole song, so editing one section cannot change a sample elsewhere
    mix = np.tanh(1.25 * sum(stems[k] * GAIN[k] for k in GAIN)) * 0.8
    stems = {k: np.tanh(v * GAIN[k]) * 0.8 for k, v in stems.items()}
    return {"mix": mix, "stems": stems, "sections": meta, "fs": fs, "vocal_windows": vocal_windows, "seconds": total / fs, "backend": "procedural-draft"}
