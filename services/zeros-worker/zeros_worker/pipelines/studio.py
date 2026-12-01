"""Studio mode (spec phase 5): one request orchestrates several modes. A music video is Song -> keyframes aligned to the song's sections -> Video -> final cut.

Each stage is a checkpointed step of one job, so a cancel or a failure resumes at the stage that did not finish. The film's length is the song's section map
minus the dissolve overlaps; the soundtrack is trimmed to that length, and the report says so. Keyframes come from the image command when one is verified or
cleared, else from procedural art. Nothing here calls a paid service.
"""
from __future__ import annotations

import asyncio
import colorsys
import os

import numpy as np

from ..dsp import master as M
from ..dsp import wavio
from . import song, video
from .base import need_str, num, one_of

CAMERA_FOR = {"intro": "pan_left", "verse": "static", "prechorus": "push", "chorus": "push", "bridge": "pull", "breakdown": "static", "drop": "zoom", "solo": "pan_right", "outro": "pull"}


def _section_colour(name: str, energy: float) -> str:
    hue = {"chorus": 0.02, "drop": 0.0, "verse": 0.58, "intro": 0.55, "outro": 0.7, "bridge": 0.8}.get(name, 0.45)
    r, g, b = colorsys.hls_to_rgb(hue, 0.25 + 0.4 * energy, 0.6 + 0.2 * energy)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def plan_studio(p: dict) -> dict:
    sp = song.parse_params({"prompt": p["prompt"], "genre": p["genre"], "duration_s": p["duration_s"], "tempo": p.get("tempo"), "key": p.get("key"),
                            "takes": 1, "seed": p["seed"], "vocal": "none"})
    bp = song.plan_blueprint(sp, None, False)
    bp["notes"].append("studio music video: the soundtrack is instrumental (the built-in engine does not sing)")
    shots = []
    for i, sec in enumerate(bp["sections"]):
        seconds = round(sec["bars"] * 240.0 / bp["tempo"], 3)
        shots.append({"idx": i, "text": sec["name"], "seconds": max(1.0, seconds), "camera": CAMERA_FOR.get(sec["name"], "static"), "seed": p["seed"] + 1009 * i,
                      "source": "procedural", "upload_id": None, "green_upload_id": None, "background_upload_id": None, "colour": _section_colour(sec["name"], sec["energy"]),
                      "region": None, "retries": 0})
    return {"blueprint": bp, "shots": shots}


def render_song(bp: dict, seed: int, workdir: str, backend) -> dict:
    mix = (backend or song.ProceduralMusic()).render(bp, seed, "", "", workdir)
    mastered, rep = M.master(mix["mix"], mix["fs"], M.MasterSettings(target_lufs=-14.0, true_peak_db=video.VIDEO_MASTER_PEAK))
    path = os.path.join(workdir, "studio-song.wav")
    M.export_wav(path, mastered, mix["fs"], comment=None, bits=24)
    return {"path": path, "fs": mix["fs"], "master": rep["after"], "reached_target": rep["reached_target"], "backend": mix.get("backend", "procedural-draft"),
            "seconds": round(mastered.shape[0] / mix["fs"], 3)}


def trim_song(path: str, film_s: float, workdir: str) -> tuple[str, dict]:
    x, fs = wavio.read_any(path)
    n = int(round(film_s * fs))
    x = x[:n] if x.shape[0] >= n else np.vstack([x, np.zeros((n - x.shape[0], x.shape[1]))])
    out = os.path.join(workdir, "studio-soundtrack.wav")
    M.export_wav(out, x, fs, comment=None, bits=24)
    return out, {"mode": "studio-song", "seconds": round(n / fs, 3)}


async def studio_runner(ctx, raw: dict) -> dict:
    p = {"prompt": need_str(raw, "prompt", 1000), "genre": one_of(raw, "genre", tuple(song.GENRES) + ("other",), "pop"),
         "duration_s": num(raw, "duration_s", 8, 120, 24), "tempo": raw.get("tempo"), "key": raw.get("key"), "seed": int(num(raw, "seed", 0, 2**31 - 1, 11) or 11)}
    vp = video.parse_params({"prompt": p["prompt"], "duration_s": 10, "resolution": raw.get("resolution", "720p"), "aspect": raw.get("aspect", "16:9"),
                             "fps": raw.get("fps", 24), "grade": raw.get("grade", "none"), "subtitles": raw.get("subtitles", True), "formats": raw.get("formats", ["mp4"]),
                             "seed": p["seed"]})
    ex = ctx.extras
    backend = ex.get("music") or song.ProceduralMusic()
    extras = {"resolve_upload": ex["resolve_upload"], "image_forge": ex.get("image_forge"), "workdir": ctx.workdir, "music": backend, "notes": []}
    ctx.emit("Understanding", 3, f'music video: {p["genre"]}, about {p["duration_s"]:.0f} s, {vp["resolution"]} {vp["aspect"]}')
    plan = await ctx.step("plan", lambda: plan_studio(p), blocking=True)
    bp = plan["blueprint"]
    ctx.emit("Planning", 12, f'{bp["tempo"]:.0f} BPM in {bp["key"]}, {len(bp["sections"])} sections')
    song_res = await ctx.step("song", lambda: render_song(bp, p["seed"], ctx.workdir, backend), blocking=True)
    ctx.emit("Generating", 30, f'song rendered: {song_res["seconds"]} s, master {song_res["master"]["lufs"]} LUFS')
    shots = plan["shots"]
    W, H = video.frame_size(vp["aspect"], vp["resolution"])
    timeline = video.build_timeline(vp, shots, p["prompt"])
    timeline["width"], timeline["height"] = W, H
    timeline["film_seconds"] = video.film_seconds(shots, vp["fps"])
    timeline["music"] = "studio-song"
    timeline["sections"] = [{"name": s["name"], "bars": s["bars"]} for s in bp["sections"]]

    def qa_all():
        for s in timeline["shots"]:
            s["qa"] = video.qa_shot(s, extras)
    await asyncio.to_thread(qa_all)
    ctx.emit("Checking", 45, "keyframe proxies checked: " + ", ".join(f"{s['text']} retries {s['retries']}" for s in timeline["shots"]))
    track, music = await ctx.step("soundtrack", lambda: trim_song(song_res["path"], timeline["film_seconds"], ctx.workdir), blocking=True)
    if isinstance(track, list):
        track = track[0]
    models = [extras["image_forge"].model_id] if extras["image_forge"] is not None and extras["image_forge"].model_id else []
    backend_name = extras["image_forge"].name if extras["image_forge"] is not None else "procedural-blockout"
    out = await asyncio.to_thread(video.finalize, ctx, timeline, ctx.workdir, extras, track, music, vp["formats"], models, backend_name, "studio")
    out["studio"] = {"sections": timeline["sections"], "song": {"tempo": bp["tempo"], "key": bp["key"], "master": song_res["master"], "backend": song_res["backend"],
                                                               "seconds": song_res["seconds"]}, "film_seconds": timeline["film_seconds"],
                     "note": "the film is the song's section map minus the dissolve overlaps; the soundtrack is trimmed to the film's length"}
    out["notes"] = ["stages: song, keyframes aligned to sections, video, final cut", "keyframes are procedural art unless an image command is configured and verified"]
    return out
