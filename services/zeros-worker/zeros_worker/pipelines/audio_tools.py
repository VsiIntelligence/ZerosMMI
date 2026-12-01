"""Stem separation job (spec 4.5): harmonic, percussive, centre and side stems from supplied audio, with reconstruction errors measured."""
from __future__ import annotations

import asyncio
import os

import numpy as np

from ..dsp import loudness as L
from ..dsp import stems as S
from ..dsp import wavio
from .base import BadParams, need_str

MAX_SECONDS = 900


async def stems_runner(ctx, raw: dict) -> dict:
    path = ctx.extras["resolve_upload"](need_str(raw, "upload_id", 32))

    def work() -> dict:
        x, fs = wavio.read_any(path, fs=48000, channels=2)
        x = np.asarray(x, dtype=np.float64)
        if x.ndim == 1:
            x = x[:, None]
        if x.shape[0] / fs > MAX_SECONDS:
            raise BadParams(f"the audio is longer than {MAX_SECONDS // 60} minutes")
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        H, P = S.hpss(x, fs)
        mid, side = S.centre_side(x)
        stems = {"harmonic": H, "percussive": P, "centre": np.stack([mid, mid], 1), "side": np.stack([side, -side], 1)}
        err_hpss = float(np.max(np.abs(H + P - x)))
        err_cs = float(np.max(np.abs(np.stack([mid + side, mid - side], 1) - x)))
        return {"stems": stems, "fs": fs, "err_hpss": err_hpss, "err_cs": err_cs, "seconds": round(x.shape[0] / fs, 3)}

    res = await asyncio.to_thread(work)
    assets, measures = {}, {}
    for name, sig in res["stems"].items():
        f = os.path.join(ctx.workdir, f"{name}.wav")
        wavio.write_wav(f, np.clip(sig, -1.0, 1.0), res["fs"], bits=24)
        lufs = L.integrated_lufs(sig, res["fs"])
        peak = float(np.max(np.abs(sig))) if sig.size else 0.0
        measures[name] = {"lufs": round(float(lufs), 2) if np.isfinite(lufs) else None, "peak_dbfs": round(20 * np.log10(peak), 2) if peak > 0 else None}
        assets[name] = ctx.asset(f, "audio", "audio/wav", {"models": [], "backend": "classical-stems", "stem": name})["id"]
    exact = max(res["err_hpss"], res["err_cs"]) < 1e-6
    report = {"seconds": res["seconds"], "sample_rate": res["fs"], "reconstruction_error": {"harmonic_plus_percussive": res["err_hpss"], "centre_plus_side": res["err_cs"]},
              "stems": measures, "status": "final" if exact else "draft",
              "limits": "classical separation: not a trained separator. The side stem is an instrumental approximation; it drops anything panned to the centre."}
    return {"status": report["status"], "assets": assets, "report": report, "notes": [report["limits"]]}
