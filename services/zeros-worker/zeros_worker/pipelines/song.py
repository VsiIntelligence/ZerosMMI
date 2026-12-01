"""Song mode (spec 4.5): understand, plan a blueprint, lyrics with a self-critique rubric, several takes, ranking, a quality gate, mastering and exports.

What runs where: planning, ranking, mastering, loudness, exports and section edits are plain DSP and run on any machine. Audio generation is a backend: the built-in
procedural renderer (an instrumental draft engine, no AI) or a configured model command (ACE-Step and the like, see backends/command.py). Metrics that need a model
(ASR lyric match, CLAP-style text-audio alignment) are reported as unavailable unless that model is configured: they are never invented.
"""
from __future__ import annotations

import asyncio
import json
import os
import zipfile

import numpy as np

from .. import provenance
from ..backends import procedural_music as PM
from ..dsp import analysis as A
from ..dsp import lyrics as LY
from ..dsp import master as M
from ..dsp import wavio
from ..scheduler import ModelNeed
from .base import BadParams, need_str, num, one_of

GENRES = {
    "pop": (108, "major"), "rock": (122, "minor"), "hip-hop": (90, "minor"), "lo-fi": (78, "minor"), "house": (124, "minor"), "edm": (128, "minor"), "ballad": (70, "major"),
    "jazz": (112, "major"), "country": (100, "major"), "folk": (96, "major"), "r&b": (86, "minor"), "metal": (140, "minor"), "ambient": (68, "minor"), "reggae": (76, "major"),
    "latin": (100, "minor"), "funk": (104, "minor"), "indie": (116, "major"), "trap": (140, "minor"), "synthwave": (100, "minor"), "gospel": (84, "major"),
}
KIND_ENERGY = {"intro": 0.3, "verse": 0.5, "prechorus": 0.65, "chorus": 0.85, "bridge": 0.6, "breakdown": 0.4, "drop": 0.95, "solo": 0.8, "outro": 0.3}
KIND_WEIGHT = {"intro": 1, "verse": 3, "prechorus": 1.5, "chorus": 3, "bridge": 1.5, "breakdown": 1.5, "drop": 3, "solo": 2, "outro": 1}
SUNG = ("verse", "prechorus", "chorus", "bridge", "drop")
DEFAULT_STRUCTURE = ["intro", "verse", "chorus", "verse", "chorus", "bridge", "chorus", "outro"]
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


class ProceduralMusic:
    """The built-in instrumental draft renderer behind the same interface a model backend has."""
    name, model_id, vocals = "procedural-draft", None, False

    def render(self, blueprint: dict, seed: int, lyrics: str = "", prompt: str = "", workdir: str | None = None) -> dict:
        return PM.render(blueprint, seed)


def parse_params(p: dict) -> dict:
    out = {
        "prompt": need_str(p, "prompt", 2000),
        "genre": one_of(p, "genre", tuple(GENRES) + ("other",), "pop"),
        "mood": need_str(p, "mood", 200, required=False),
        "language": need_str(p, "language", 8, required=False, default="en").lower() or "en",
        "tempo": num(p, "tempo", 40, 220),
        "key": need_str(p, "key", 16, required=False) or None,
        "duration_s": num(p, "duration_s", 5, 480, 30),
        "lyrics": need_str(p, "lyrics", 6000, required=False) or None,
        "vocal": one_of(p, "vocal", ("none", "female", "male", "duet", "choir", "auto"), "auto"),
        "takes": int(num(p, "takes", 1, 8, 4) or 4),
        "max_mode": bool(p.get("max_mode", False)),
        "seed": int(num(p, "seed", 0, 2**31 - 1, 0) or 0),
        "structure": [str(s).lower() for s in p["structure"]] if isinstance(p.get("structure"), list) else None,
        "targets": {"lufs": -14.0, "true_peak": -1.0, "tempo_tol": 0.03, "lyric_min": 0.90, **(p.get("targets") or {})},
    }
    if out["key"]:
        parts = out["key"].replace("♯", "#").split()
        if len(parts) != 2 or parts[0].upper().replace("B", "B") not in {n.upper() for n in NOTES} | {"DB", "EB", "GB", "AB", "BB"} or parts[1].lower() not in ("major", "minor"):
            raise BadParams('key must look like "A minor" or "C# major"')
    if out["structure"] and (len(out["structure"]) > 24 or any(s not in KIND_ENERGY for s in out["structure"])):
        raise BadParams("structure must be a list of up to 24 of: " + ", ".join(KIND_ENERGY))
    if out["max_mode"]:
        out["takes"] = max(out["takes"], 6)
    return out


def _seed_of(p: dict) -> int:
    return p["seed"] or (sum(ord(c) * (i + 1) for i, c in enumerate(p["prompt"])) % 9973) + 1


def make_sections(structure: list[str], total_bars: int, vocals: bool) -> list[dict]:
    w = [KIND_WEIGHT.get(k, 2) for k in structure]
    raw = [total_bars * x / sum(w) for x in w]
    bars = [max(1, int(r)) for r in raw]
    while sum(bars) < total_bars:
        bars[max(range(len(bars)), key=lambda i: raw[i] - bars[i])] += 1
    while sum(bars) > total_bars and max(bars) > 1:
        bars[max(range(len(bars)), key=lambda i: bars[i] - raw[i])] -= 1
    seen: dict[str, int] = {}
    out = []
    for k, b in zip(structure, bars):
        n = seen.get(k, 0)
        seen[k] = n + 1
        out.append({"name": k, "bars": b, "energy": round(min(1.0, KIND_ENERGY.get(k, 0.5) + 0.05 * n), 2), "vocals": bool(vocals and k in SUNG)})
    return out


def plan_blueprint(p: dict, llm=None, has_vocals: bool = False) -> dict:
    """The Song Blueprint: section map, tempo and key, hook concept, instrumentation, vocal direction and emotional arc. A language model may fill the prose fields;
    tempo, key and the section map always come from the rules below (and the person's own values win), so a model cannot break the plan."""
    seed = _seed_of(p)
    base_tempo, mode = GENRES.get(p["genre"], (100, "minor"))
    tempo = float(p["tempo"]) if p["tempo"] else float(base_tempo + (seed % 9) - 4)
    key = p["key"] or f"{NOTES[(seed * 5) % 12]} {mode}"
    structure = p["structure"] or (DEFAULT_STRUCTURE if p["duration_s"] >= 60 else ["intro", "verse", "chorus", "outro"])
    total_bars = max(len(structure), round(p["duration_s"] / (240.0 / tempo)))
    sections = make_sections(structure, total_bars, has_vocals)
    bp = {"prompt": p["prompt"], "genre": p["genre"], "mood": p["mood"], "language": p["language"], "tempo": round(tempo, 2), "key": key, "time_signature": "4/4", "sections": sections,
          "hook_concept": f"a short, repeatable {p['mood'] or p['genre']} phrase that returns in every chorus", "instrumentation": ["drums", "bass", "chord pad", "lead"],
          "vocal_direction": ("instrumental" if not has_vocals else p["vocal"] if p["vocal"] != "auto" else "lead vocal"), "emotional_arc": " -> ".join(f"{s['name']} {s['energy']:.2f}" for s in sections),
          "seed": seed, "notes": []}
    if llm is not None:
        try:
            r = llm.json("You are a song producer. Fill a blueprint with short, concrete phrases.", json.dumps({"prompt": p["prompt"], "genre": p["genre"], "mood": p["mood"], "keys": ["hook_concept", "instrumentation (list of at most 6 strings)", "vocal_direction", "emotional_arc"]}))
            for k in ("hook_concept", "vocal_direction", "emotional_arc"):
                if isinstance(r.get(k), str) and 3 <= len(r[k]) <= 400:
                    bp[k] = r[k]
            if isinstance(r.get("instrumentation"), list):
                bp["instrumentation"] = [str(x)[:40] for x in r["instrumentation"][:6]] or bp["instrumentation"]
            bp["notes"].append("blueprint prose refined by the language model; tempo, key and sections come from rules")
        except Exception as e:  # noqa: BLE001  the plan stands without the model
            bp["notes"].append(f"language model unavailable for the blueprint ({type(e).__name__}); used the rules")
    return bp


def blueprint_windows(bp: dict) -> list[tuple[float, float]]:
    bar_s, t, out = 240.0 / bp["tempo"], 0.0, []
    for s in bp["sections"]:
        if s.get("vocals"):
            out.append((round(t, 3), round(t + s["bars"] * bar_s, 3)))
        t += s["bars"] * bar_s
    return out


def planned_contour(bp: dict, hop_s: float = 0.5) -> np.ndarray:
    bar_s, vals = 240.0 / bp["tempo"], []
    for s in bp["sections"]:
        vals += [s["energy"]] * max(1, int(round(s["bars"] * bar_s / hop_s)))
    return np.array(vals)


def produce_lyrics(p: dict, bp: dict, llm) -> tuple[str | None, dict | None, list[str]]:
    """User lyrics are used as written (and only scored). Otherwise a language model writes original lyrics and revises them against the rubric (at most 2 rounds);
    with neither, the song is an instrumental, and the notes say so."""
    notes: list[str] = []
    if p["lyrics"]:
        r = LY.rubric(p["lyrics"], p["language"])
        notes.append("lyrics used exactly as written; the rubric only reports")
        return p["lyrics"], r, notes
    if p["vocal"] == "none":
        return None, None, ["instrumental requested"]
    if llm is None:
        return None, None, ["no lyrics were given and no language model is configured, so this is an instrumental"]
    sung = [s for s in bp["sections"] if s["vocals"]]
    spec = [{"section": s["name"], "lines": max(2, s["bars"] // 2 * 2)} for s in sung]
    best, best_r, feedback = None, None, ""
    for attempt in range(3):
        try:
            r = llm.json("You write ORIGINAL song lyrics: no quotes from existing songs, concrete imagery, a repeatable hook line, consistent line lengths. Reply with {\"lyrics\": \"[Verse]\\nline\\n...\"} using [Section] tags.",
                         json.dumps({"theme": p["prompt"], "genre": p["genre"], "mood": p["mood"], "language": p["language"], "sections": spec, "fix_these": feedback}), 1800)
            text = str(r.get("lyrics", "")).strip()
        except Exception as e:  # noqa: BLE001
            notes.append(f"lyrics attempt {attempt + 1} failed: {type(e).__name__}")
            continue
        rep = LY.rubric(text, p["language"]) if text else None
        if rep and (best_r is None or rep["score"] > best_r["score"]):
            best, best_r = text, rep
        if rep and rep["passes"]:
            break
        feedback = "; ".join((rep or {}).get("fixes", [])) or "write complete lyrics"
    if best is None:
        notes.append("the language model produced no usable lyrics, so this is an instrumental")
    else:
        notes.append(f"lyrics written by the language model, rubric score {best_r['score']} after {attempt + 1} attempt(s)")
    return best, best_r, notes


def rank_take(take: dict, bp: dict, targets: dict, lyrics: str | None = None, transcript: str | None = None) -> dict:
    x, fs = take["mix"], take["fs"]
    tempo = A.tempo_bpm(x, fs)
    bpm, tgt = tempo["bpm"], float(bp["tempo"])
    err = min(abs(bpm - tgt) / tgt, abs(bpm * 2 - tgt) / tgt, abs(bpm / 2 - tgt) / tgt) if bpm else 1.0      # half- and double-time are accepted
    key_ad = A.key_adherence(x, fs, bp["key"])
    clip, gl = A.clipping(x)["runs"], A.glitches(x, fs)["count"]
    contour = A.contour_similarity(A.energy_contour(x, fs, 0.5), planned_contour(bp, 0.5))
    bal = A.spectral_balance(x, fs)
    low, high = bal["sub"] + bal["bass"], bal["presence"] + bal["air"]
    balance = 1.0 if 0.05 <= low <= 0.8 and high > 0.002 else 0.5
    scores = {"tempo": max(0.0, 1 - err / 0.05), "key": key_ad, "clipping": 1.0 if clip == 0 else 0.0, "glitches": max(0.0, 1 - gl / 5), "structure": contour, "balance": balance}
    weights = {"tempo": 1.5, "key": 1.5, "clipping": 2.0, "glitches": 1.5, "structure": 1.0, "balance": 0.5}
    unavailable = [{"metric": "text_audio_alignment", "reason": "needs a CLAP-class model; none is installed"}]
    lyric = None
    if lyrics and transcript is not None:
        lyric = LY.lyric_match(lyrics, transcript)
        scores["lyric_match"], weights["lyric_match"] = lyric["match"], 3.0
    elif lyrics:
        unavailable.append({"metric": "lyric_match", "reason": "no ASR command configured (ZEROS_WORKER_ASR_CMD), so the words were not checked against the audio"})
    failed = []
    if err > targets["tempo_tol"]:
        failed.append(f"tempo is {err * 100:.1f}% off the plan (limit {targets['tempo_tol'] * 100:.0f}%)")
    if key_ad < 0.5:
        failed.append(f"the music does not stay in {bp['key']} (adherence {key_ad:.2f})")
    if clip:
        failed.append(f"{clip} clipped run(s)")
    if gl:
        failed.append(f"{gl} click(s) or drop-out(s)")
    if lyric and lyric["match"] < targets["lyric_min"]:
        failed.append(f"sung words match the lyrics only {lyric['match'] * 100:.0f}% (target {targets['lyric_min'] * 100:.0f}%)")
    total = sum(scores[k] * weights[k] for k in scores) / sum(weights[k] for k in scores)
    return {"score": round(total, 4), "scores": {k: round(v, 3) for k, v in scores.items()}, "failed": failed, "passes": not failed,
            "metrics": {"tempo_bpm": bpm, "tempo_error": round(err, 4), "key_adherence": key_ad, "clipped_runs": clip, "glitches": gl, "contour_similarity": round(contour, 3), "balance": {k: round(v, 3) for k, v in bal.items()}, "lyric": lyric},
            "available": sorted(scores), "unavailable": unavailable}


def stitch(segments: list[np.ndarray], fs: int, xfade_s: float = 0.5) -> np.ndarray:
    """Join generated segments with equal-power crossfades (Max Mode: 3 to 8 minute songs are generated segment by segment and stitched)."""
    out = segments[0]
    n = int(fs * xfade_s)
    for seg in segments[1:]:
        k = min(n, len(out), len(seg))
        if k <= 0:
            out = np.concatenate([out, seg])
            continue
        t = np.linspace(0, np.pi / 2, k)[:, None]
        mixed = out[-k:] * np.cos(t) + seg[:k] * np.sin(t)
        out = np.concatenate([out[:-k], mixed, seg[k:]])
    return out


def _save_take(path: str, take: dict) -> None:
    np.savez_compressed(path, mix=take["mix"].astype(np.float32), fs=take["fs"], **{f"stem_{k}": v.astype(np.float32) for k, v in take["stems"].items()})


def _load_take(path: str, meta: dict) -> dict:
    z = np.load(path)
    return {"mix": z["mix"].astype(np.float64), "fs": int(z["fs"]), "stems": {k[5:]: z[k].astype(np.float64) for k in z.files if k.startswith("stem_")}, **meta}


def _zip_stems(path: str, stems: dict, fs: int, comment: str) -> None:
    import tempfile
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z, tempfile.TemporaryDirectory() as d:
        for k, v in stems.items():
            f = os.path.join(d, f"{k}.wav")
            wavio.write_wav(f, np.clip(v, -1, 1), fs, 24, True, {"ICMT": comment})
            z.write(f, f"{k}.wav")


def _export(ctx, workdir: str, name: str, audio: np.ndarray, fs: int, stems: dict, bp: dict, lyrics: str | None, report: dict, backend: str, models: list[str], params: dict, mp3: bool = True) -> dict:
    prov = provenance.manifest(ctx.id, "song", backend, models, params)
    c = provenance.comment(prov)
    ids: dict[str, str] = {}
    wav = os.path.join(workdir, f"{name}.wav")
    M.export_wav(wav, audio, fs, c)
    meta = {"prompt": params.get("prompt"), "plan": bp, "seeds": {"seed": bp.get("seed")}, "models": models, "backend": backend, "critic": report.get("critic"), "master": report.get("master")}
    ids["wav"] = ctx.asset(wav, "audio", "audio/wav", meta)["id"]
    if mp3:
        mp = os.path.join(workdir, f"{name}.mp3")
        M.export_mp3(wav, mp, "256k", c)
        ids["mp3"] = ctx.asset(mp, "audio", "audio/mpeg", meta)["id"]
    if stems:
        zp = os.path.join(workdir, f"{name}-stems.zip")
        _zip_stems(zp, stems, fs, c)
        ids["stems"] = ctx.asset(zp, "stems", "application/zip", meta)["id"]
    if lyrics:
        timed = LY.spread_lines([l for _, ls in LY.parse_sections(lyrics) for l in ls], blueprint_windows(bp))
        lp = os.path.join(workdir, f"{name}.lrc")
        with open(lp, "w", encoding="utf-8") as f:
            f.write(LY.to_lrc(timed, title=bp["prompt"][:60], artist="Zeros"))
        ids["lrc"] = ctx.asset(lp, "lyrics", "text/plain", meta)["id"]
    rp = os.path.join(workdir, f"{name}.report.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump({**report, "provenance": prov}, f, indent=2, default=str)
    ids["report"] = ctx.asset(rp, "report", "application/json", meta)["id"]
    return ids


def song_needs(params: dict) -> list[ModelNeed]:
    return []        # the service replaces this for a model backend (it knows the registry entry's VRAM); the procedural renderer needs none


async def song_runner(ctx, raw: dict) -> dict:
    p = parse_params(raw)
    ex = ctx.extras
    backend, llm, asr = ex.get("music") or ProceduralMusic(), ex.get("llm"), ex.get("asr")
    targets = p["targets"]
    ctx.emit("Understanding", 3, f'{p["genre"]}, {p["duration_s"]:.0f} s, {p["takes"]} take(s), backend {backend.name}')

    def plan() -> dict:
        lyrics, rep, notes = produce_lyrics(p, plan_blueprint(p, None, True), llm)
        bp = plan_blueprint(p, llm, bool(lyrics))
        bp["notes"] += notes
        if lyrics and not backend.vocals:
            bp["vocal_direction"] = "instrumental (the lyrics are timed in the .lrc but not sung)"
            bp["notes"].append(f"the {backend.name} backend makes instrumentals only: the lyrics are scored and exported as .lrc but are not sung")
        return {"blueprint": bp, "lyrics": lyrics, "lyrics_report": rep}

    ctx.emit("Planning", 10, "blueprint and lyrics")
    planned = await ctx.step("plan", plan, blocking=True)
    bp, lyrics = planned["blueprint"], planned["lyrics"]
    ctx.emit("Planning", 20, f'{bp["tempo"]:.0f} BPM in {bp["key"]}, {len(bp["sections"])} sections' + (f' (lyrics rubric {planned["lyrics_report"]["score"]})' if planned["lyrics_report"] else ""))

    rounds = 3                                    # the spec's maximum of three revision rounds; the loop stops at the first round that passes
    base = bp["seed"]
    history, best = [], None
    for r in range(rounds):
        round_best = None
        for i in range(p["takes"]):
            seed = base + r * 1000 + i * 101
            ctx.emit("Generating", 20 + 40 * (r * p["takes"] + i) / (rounds * p["takes"]), f"round {r + 1}, take {i + 1} (seed {seed})")

            def make(seed=seed) -> dict:
                take = backend.render(bp, seed, lyrics or "", p["prompt"], ctx.workdir)
                path = os.path.join(ctx.workdir, f"take-{seed}.npz")
                _save_take(path, take)
                transcript = None
                if asr is not None and lyrics:
                    wp = os.path.join(ctx.workdir, f"take-{seed}.wav")
                    wavio.write_wav(wp, np.clip(take["mix"], -1, 1), take["fs"], 16, False)
                    transcript = asr.transcribe(wp)
                rk = rank_take(take, bp, targets, lyrics, transcript)
                return {"path": path, "seed": seed, "rank": rk, "backend": take.get("backend")}

            t = await ctx.step(f"take-{seed}", make, blocking=True)
            if round_best is None or t["rank"]["score"] > round_best["rank"]["score"]:
                round_best = t
            history.append({"round": r + 1, "seed": seed, "score": t["rank"]["score"], "failed": t["rank"]["failed"]})
        if best is None or round_best["rank"]["score"] > best["rank"]["score"]:
            best = round_best
        ctx.emit("Checking", 62 + 4 * r, f"round {r + 1}: best score {round_best['rank']['score']}" + ("" if round_best["rank"]["passes"] else f" (not passing: {'; '.join(round_best['rank']['failed'])})"))
        if round_best["rank"]["passes"]:
            break

    def finish() -> dict:
        take = _load_take(best["path"], {})
        st = M.MasterSettings(target_lufs=targets["lufs"], true_peak_db=targets["true_peak"] - M.MEASUREMENT_HEADROOM_DB)
        mastered, mrep = M.master(take["mix"], take["fs"], st)
        post = {"clipped_runs": A.clipping(mastered)["runs"], "glitches": A.glitches(mastered, take["fs"])["count"], **mrep["after"]}
        failed = list(best["rank"]["failed"])
        if not mrep["reached_target"]:
            failed.append(f'loudness/true peak missed the target ({mrep["after"]["lufs"]} LUFS, {mrep["after"]["true_peak_db"]} dBTP)')
        if post["clipped_runs"]:
            failed.append("clipping after mastering")
        return {"mastered_path": os.path.join(ctx.workdir, "mastered.npy"), "mrep": mrep, "post": post, "failed": failed, "arr": mastered, "fs": take["fs"], "stems": take["stems"]}

    ctx.emit("Checking", 70, "mastering the best take to the loudness targets")
    fin = await asyncio.to_thread(finish)
    ctx.check()
    status = "final" if not fin["failed"] else "draft"
    candidates = sorted(({"seed": h["seed"], "round": h["round"], "score": h["score"], "failed": h["failed"]} for h in history), key=lambda c: -c["score"])
    report = {"status": status, "failed_checks": fin["failed"], "chosen_seed": best["seed"], "backend": best["backend"], "blueprint": bp, "lyrics_rubric": planned["lyrics_report"],
              "critic": best["rank"], "master": {"settings": fin["mrep"]["settings"], "before": fin["mrep"]["before"], "after": fin["mrep"]["after"], "iterations": fin["mrep"]["iterations"],
                                                  "reached_target": fin["mrep"]["reached_target"], "notes": fin["mrep"]["notes"]}, "post_master": fin["post"], "candidates": candidates}
    ctx.emit("Polishing", 85, f"exporting WAV 48 kHz/24-bit, MP3, stems and lyrics ({status})")
    models = [backend.model_id] if getattr(backend, "model_id", None) else []
    ids = await ctx.step("export", lambda: _export(ctx, ctx.workdir, "song", fin["arr"], fin["fs"], fin["stems"], bp, lyrics, report, backend.name, models, {"prompt": p["prompt"], "genre": p["genre"], "seed": bp["seed"]}), blocking=True)
    return {"status": status, "failed_checks": fin["failed"], "assets": ids, "blueprint": bp, "lyrics": lyrics, "chosen_seed": best["seed"], "candidates": candidates, "master": report["master"],
            "post_master": fin["post"], "critic": best["rank"], "notes": bp["notes"]}


# ---------------------------------------------------------------------------------------------------- section edits (procedural backend)
EDIT_RULES = [
    (r"\b(bigger|huge|massive|epic|anthemic|fuller|more energy|louder|lift)\b", {"energy_delta": +0.2, "extra": ["strings"]}),
    (r"\b(quieter|softer|stripped|intimate|minimal|calmer|less energy|tone it down)\b", {"energy_delta": -0.3}),
    (r"\b(no|without|remove|drop|mute)\s+(the\s+)?drums\b", {"mute": ["drums"]}),
    (r"\b(no|without|remove|drop|mute)\s+(the\s+)?bass\b", {"mute": ["bass"]}),
    (r"\b(no|without|remove|drop|mute)\s+(the\s+)?(lead|melody)\b", {"mute": ["lead"]}),
    (r"\b(add|with|bring in)\s+(the\s+)?(drums|beat)\b", {"unmute": ["drums"]}),
    (r"\b(add|with|bring in)\s+(a\s+|the\s+)?(lead|melody)\b", {"extra": ["lead"]}),
    (r"\b(add|with|bring in)\s+(some\s+)?(strings|choir|pad|orchestra)\b", {"extra": ["strings"]}),
]


def parse_edit(instruction: str) -> dict:
    import re
    ch = {"energy_delta": 0.0, "mute": [], "unmute": [], "extra": []}
    hit = False
    for rx, rule in EDIT_RULES:
        if re.search(rx, instruction.lower()):
            hit = True
            ch["energy_delta"] += rule.get("energy_delta", 0.0)
            for k in ("mute", "unmute", "extra"):
                ch[k] += [x for x in rule.get(k, []) if x not in ch[k]]
    if not hit:
        raise BadParams("I could not map that instruction to an edit the procedural backend can make. Try: bigger, quieter, no drums, no bass, no lead, add strings, add a lead, add drums. "
                        "Free-form edits ('make the chorus a gospel choir') need a model backend with a repaint command.")
    return ch


def apply_edit(bp: dict, index: int, ch: dict) -> dict:
    new = json.loads(json.dumps(bp))
    s = new["sections"][index]
    s["energy"] = round(max(0.1, min(1.0, s["energy"] + ch["energy_delta"])), 2)
    muted = (set(s.get("muted", [])) | set(ch["mute"])) - set(ch["unmute"])
    s["muted"], s["extra"] = sorted(muted), sorted(set(s.get("extra", [])) | set(ch["extra"]))
    return new


def _section_index(bp: dict, section) -> int:
    secs = bp["sections"]
    if isinstance(section, int) or (isinstance(section, str) and section.isdigit()):
        i = int(section)
        if 0 <= i < len(secs):
            return i
    else:
        names = [i for i, s in enumerate(secs) if s["name"] == str(section).lower()]
        if names:
            return names[0]
    raise BadParams(f"section must be an index 0 to {len(secs) - 1} or one of: {', '.join(sorted({s['name'] for s in secs}))}")


async def song_edit_runner(ctx, raw: dict) -> dict:
    bp = raw.get("blueprint")
    if not isinstance(bp, dict) or "sections" not in bp or "tempo" not in bp or "key" not in bp:
        raise BadParams("blueprint (the one a song job returned) is required")
    if (ctx.extras.get("music") is not None) and not isinstance(ctx.extras.get("music"), ProceduralMusic):
        raise BadParams("section edits are available on the procedural backend; a model backend needs its repaint command")
    seed = int(num(raw, "seed", 0, 2**31 - 1, bp.get("seed", 1)) or 1)
    idx = _section_index(bp, raw.get("section", 0))
    ch = parse_edit(need_str(raw, "instruction", 300))
    new_bp = apply_edit(bp, idx, ch)
    ctx.emit("Generating", 30, f'editing section {idx} ({bp["sections"][idx]["name"]}): {ch}')

    def work() -> dict:
        before, after = PM.render(bp, seed), PM.render(new_bp, seed)
        fs = after["fs"]
        s0, s1 = bp["sections"][idx], after["sections"][idx]
        margin = int(1.2 * fs)
        a, b = int(s1["start_s"] * fs) - margin, int(s1["end_s"] * fs) + margin
        n = min(len(before["mix"]), len(after["mix"]))
        outside = np.ones(n, dtype=bool)
        outside[max(0, a):min(n, b)] = False
        diff = float(np.max(np.abs(before["mix"][:n][outside] - after["mix"][:n][outside]))) if outside.any() else 0.0
        inside = float(np.max(np.abs(before["mix"][max(0, a):min(n, b)] - after["mix"][max(0, a):min(n, b)])))
        mastered, mrep = M.master(after["mix"], fs, M.MasterSettings())
        return {"arr": mastered, "fs": fs, "stems": after["stems"], "diff_outside": diff, "diff_inside": inside, "mrep": mrep}

    r = await asyncio.to_thread(work)
    report = {"edit": {"section": idx, "instruction": raw.get("instruction"), "changes": ch, "unchanged_outside_the_section": r["diff_outside"] < 1e-9, "max_change_outside": r["diff_outside"], "max_change_inside": r["diff_inside"]},
              "master": {"after": r["mrep"]["after"], "reached_target": r["mrep"]["reached_target"]}, "blueprint": new_bp}
    ids = await ctx.step("export", lambda: _export(ctx, ctx.workdir, "song-edited", r["arr"], r["fs"], r["stems"], new_bp, None, report, "procedural-draft", [], {"edit": raw.get("instruction")}, mp3=False), blocking=True)
    return {"blueprint": new_bp, "assets": ids, "edit": report["edit"], "master": report["master"]}


# ---------------------------------------------------------------------------------------------------- mastering and analysis of supplied audio
async def master_runner(ctx, raw: dict) -> dict:
    path = ctx.extras["resolve_upload"](need_str(raw, "upload_id", 64))
    st = M.MasterSettings(target_lufs=num(raw, "target_lufs", -24, -6, -14.0), true_peak_db=num(raw, "true_peak_db", -6, 0, -1.0), low_shelf_db=num(raw, "low_shelf_db", -6, 6, 0.0), high_shelf_db=num(raw, "high_shelf_db", -6, 6, 0.0))

    def work() -> dict:
        x, fs = wavio.read_any(path)
        if x.shape[0] / fs > 1800:
            raise BadParams("the audio is longer than 30 minutes")
        y, rep = M.master(x, fs, st)
        return {"y": y, "fs": fs, "rep": rep}

    ctx.emit("Checking", 30, "mastering")
    r = await asyncio.to_thread(work)
    ids = await ctx.step("export", lambda: _export(ctx, ctx.workdir, "mastered", r["y"], r["fs"], {}, {"prompt": "mastered upload", "seed": 0, "sections": [], "tempo": 0, "key": ""}, None, {"master": r["rep"], "critic": None}, "mastering-chain", [], {"upload": raw.get("upload_id")}), blocking=True)
    return {"assets": ids, "master": r["rep"], "status": "final" if r["rep"]["reached_target"] else "draft"}


async def analyze_runner(ctx, raw: dict) -> dict:
    path = ctx.extras["resolve_upload"](need_str(raw, "upload_id", 64))

    def work() -> dict:
        from ..dsp import loudness as L
        x, fs = wavio.read_any(path)
        return {"seconds": round(x.shape[0] / fs, 2), "loudness": M.measure(x, fs), "tempo": A.tempo_bpm(x, fs), "key": A.key_estimate(x, fs), "clipping": A.clipping(x), "glitches": A.glitches(x, fs),
                "silence_gaps": A.silence_gaps(x, fs)[:20], "spectral_balance": A.spectral_balance(x, fs), "short_term_lufs_max": round(float(np.max(L.short_term_lufs(x, fs))), 2)}

    return await asyncio.to_thread(work)
