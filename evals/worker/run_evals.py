"""Zeros worker evaluation (spec part 8). Fixed prompt sets, automated rubrics, and a scoreboard that states what was measured and what was not.

    python3 evals/worker/run_evals.py            (about two minutes on a laptop CPU; no network, no keys, no GPU)

Writes evals/worker/results/<timestamp>.json, evals/worker/scoreboard.json and evals/worker/SCOREBOARD.md. A target that needs a model this environment
does not have is reported as NOT MEASURED, never estimated. Nothing here compares against a proprietary product: no parity claim is made.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WORKER = os.path.join(ROOT, "services", "zeros-worker")
sys.path.insert(0, WORKER)
sys.path.insert(0, os.path.join(WORKER, "tests"))

import numpy as np  # noqa: E402

from helpers import ebur128  # noqa: E402
from zeros_worker.dsp import analysis as A  # noqa: E402
from zeros_worker.dsp import wavio  # noqa: E402
from zeros_worker.geometry import mesh as G  # noqa: E402
from zeros_worker.geometry import repair as R  # noqa: E402
from zeros_worker.pipelines.threed import PART_NAMES, subject_of  # noqa: E402
from zeros_worker.service import Service  # noqa: E402

NOT = "not measured"
FS = 48000  # sample rate of the synthetic signals used by the image and stem rows

SONGS = [  # fixed prompt set: genre, tempo, key (instrumental draft engine)
    {"prompt": "a calm piano ballad", "genre": "ballad", "tempo": 70, "key": "C major", "duration_s": 24, "seed": 1},
    {"prompt": "driving synth night drive", "genre": "synthwave", "tempo": 100, "key": "A minor", "duration_s": 24, "seed": 2},
    {"prompt": "bright indie summer", "genre": "indie", "tempo": 116, "key": "G major", "duration_s": 24, "seed": 3},
    {"prompt": "dark trap bounce", "genre": "trap", "tempo": 140, "key": "D minor", "duration_s": 24, "seed": 4},
    {"prompt": "warm lo-fi study", "genre": "lo-fi", "tempo": 78, "key": "F# minor", "duration_s": 24, "seed": 5},
    {"prompt": "uplifting gospel", "genre": "gospel", "tempo": 84, "key": "A# major", "duration_s": 24, "seed": 6},
]
MODELS3D = [  # fixed prompt set: subject, use case, material
    ("a blue ceramic vase", "product"), ("a glass bottle", "product"), ("a coffee mug", "product"), ("a table lamp", "product"),
    ("a stone column", "art"), ("a golden ring", "product"), ("a sculpted creature", "art"), ("a small vase", "print"),
    ("a bottle for a shelf", "game"), ("a ring for an AR preview", "arvr"), ("a vase in matte grey", "product"), ("a cup", "print"),
]
FILMS = [  # fixed prompt set: aspect ratios and camera plans
    {"prompt": "Dawn over a calm lake. Mist lifts from the water.", "aspect": "16:9", "duration_s": 6, "seed": 11},
    {"prompt": "A street at night. Neon signs flicker.", "aspect": "9:16", "duration_s": 6, "seed": 12},
    {"prompt": "A market in the morning. Bread, fruit and bright cloth.", "aspect": "1:1", "duration_s": 6, "seed": 13},
]


def check(rows, name, target, value, passed, note=""):
    passed = None if passed is None else bool(passed)              # NumPy booleans are not Python's True/False: coerce before comparing
    rows.append({"metric": name, "target": target, "measured": value, "status": "pass" if passed is True else "fail" if passed is False else NOT, "note": note})


async def run_job(svc, kind, params, timeout=300):
    j = svc.scheduler.submit(kind, params, use_cache=False)
    return await svc.scheduler.wait(j["id"], timeout)


async def main() -> dict:
    rows, detail = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        svc = Service(os.path.join(tmp, "w"), env={})
        t0 = time.time()
        # ------------------------------------------------------------------ song
        loud, tp, clip, tempo_ok, key_ok, glitch, lyric_note = [], [], [], [], [], [], []
        song_rows = []
        for s in SONGS:
            done = await run_job(svc, "song", {"prompt": s["prompt"], "genre": s["genre"], "tempo": s["tempo"], "key": s["key"], "duration_s": s["duration_s"],
                                               "takes": 2, "seed": s["seed"], "vocal": "none"})
            if done["state"] != "done":
                song_rows.append({"prompt": s["prompt"], "error": done.get("error")})
                continue
            r = done["result"]
            wav = svc.store.get_asset(r["assets"]["wav"])["path"]
            lufs, peak = ebur128(wav)                                  # ffmpeg's own meter judges the delivered file
            x, fs = wavio.read_wav(wav)
            clips = A.clipping(x)["runs"]
            bpm = A.tempo_bpm(x, fs)["bpm"]
            kadh = A.key_adherence(x, fs, s["key"])
            gl = A.glitches(x, fs)["count"]
            loud.append(abs(lufs - (-14.0)) <= 0.3)
            tp.append(peak <= -1.0)
            clip.append(clips == 0)
            tempo_ok.append(bpm is not None and abs(bpm - s["tempo"]) / s["tempo"] <= 0.02)
            key_ok.append(kadh >= 0.7)
            glitch.append(gl == 0)
            song_rows.append({"prompt": s["prompt"], "tempo": s["tempo"], "bpm": bpm, "key": s["key"], "key_adherence": kadh, "lufs": lufs, "true_peak_dbtp": peak,
                              "clipped_runs": clips, "glitches": gl, "status": r["status"]})
        n = len(SONGS)
        check(rows, "song: integrated loudness within 0.3 LU of -14 LUFS (ffmpeg ebur128)", "-14 +/- 0.3", f"{sum(loud)}/{n}", all(loud) and len(loud) == n)
        check(rows, "song: true peak at or below -1 dBTP (ffmpeg ebur128)", "<= -1 dBTP", f"{sum(tp)}/{n}", all(tp) and len(tp) == n)
        check(rows, "song: zero clipped runs", "0", f"{sum(clip)}/{n} clean", all(clip) and len(clip) == n)
        check(rows, "song: tempo within 2% of the plan", "2%", f"{sum(tempo_ok)}/{n}", all(tempo_ok) and len(tempo_ok) == n)
        check(rows, "song: key adherence of at least 0.7", ">= 0.7", f"{sum(key_ok)}/{n}", all(key_ok) and len(key_ok) == n)
        check(rows, "song: no clicks or drop-outs", "0", f"{sum(glitch)}/{n} clean", all(glitch) and len(glitch) == n)
        check(rows, "song: lyric match with ASR", ">= 90%", NOT, None, "needs an ASR command (ZEROS_WORKER_ASR_CMD); none configured here")
        check(rows, "song: text-audio alignment (CLAP-class)", "reported", NOT, None, "needs a CLAP-class model; none installed")
        detail["songs"] = song_rows
        # ------------------------------------------------------------------ 3D
        manifold, pbr, walls, prints_ok = [], [], [], []
        mesh_rows = []
        for prompt, use in MODELS3D:
            params = {"prompt": prompt, "use_case": use, "texture": 512, "seed": 7, "candidates": 1}
            if use == "print":
                params["height_mm"] = 100
            done = await run_job(svc, "model3d", params, timeout=280)
            if done["state"] != "done":
                mesh_rows.append({"prompt": prompt, "error": done.get("error")})
                manifold.append(False)
                pbr.append(False)
                continue
            r = done["result"]
            c = r["critic"]["checks"]
            manifold.append(bool(c["watertight"]["pass"]))
            pbr.append(len(c["pbr_maps"]["value"]) == 5)
            if use == "print":
                pieces = c.get("print_single_piece", {}).get("value")
                wall = c.get("print_wall_mm", {}).get("value") or 0.0
                if r["status"] == "final":                             # a final print must really be one piece with enough wall
                    prints_ok.append(pieces == 1 and wall >= 1.2)
                else:                                                  # a draft must say why
                    prints_ok.append(len(r["failed_checks"]) > 0)
            mesh_rows.append({"prompt": prompt, "use_case": use, "status": r["status"], "triangles": r["triangles"], "watertight": c["watertight"]["pass"],
                              "pbr_complete": len(c["pbr_maps"]["value"]) == 5, "failed": r["failed_checks"]})
        m = len(MODELS3D)
        check(rows, "3D: watertight and manifold on delivered meshes", ">= 95%", f"{sum(manifold)}/{m}", sum(manifold) / m >= 0.95)
        check(rows, "3D: complete PBR set (albedo, normal, roughness, metallic, AO)", "100%", f"{sum(pbr)}/{m}", all(pbr))
        # repair corpus, seed 0 and held-out seeds 1 to 4 (the held-out run in the test suite used 10 seeds)
        ok = tot = 0
        import repair_corpus as RC
        for seed in range(0, 5):
            res = RC.run_corpus(seed)
            ok += res[0]
            tot += res[1]
        check(rows, "3D: repair corpus (defect cases made watertight, one component)", "reported", f"{ok}/{tot} ({100 * ok / tot:.1f}%)", ok == tot, "synthetic defects: holes, flips, soups, islands, fins, duplicates")
        check(rows, "3D: silhouette IoU against reference pictures", ">= 0.80", NOT, None, "needs real concept pictures; the self-consistency check is in the test suite")
        check(rows, "3D: print outputs are final only when one piece with enough wall; drafts name their failures", "all consistent", f"{sum(prints_ok)}/{len(prints_ok)} consistent", all(prints_ok) if prints_ok else None)
        check(rows, "3D: measured gap to commercial models", "published", NOT, None, "no access to proprietary systems; no parity is claimed")
        detail["models3d"] = mesh_rows
        # ------------------------------------------------------------------ video
        av, dur, loud_v, tp_v, retries, shots = [], [], [], [], [], []
        film_rows = []
        for f in FILMS:
            done = await run_job(svc, "video", {"prompt": f["prompt"], "duration_s": f["duration_s"], "aspect": f["aspect"], "resolution": "360p", "seed": f["seed"],
                                                "formats": ["mp4"]}, timeout=280)
            if done["state"] != "done":
                film_rows.append({"prompt": f["prompt"], "error": done.get("error")})
                continue
            r = done["result"]
            mm = r["qa"]["measured"]
            av.append(abs(mm["av_offset_ms"]) < 80)
            dur.append(abs(mm["duration_s"] - r["timeline"]["film_seconds"]) <= 0.1)
            loud_v.append(abs(mm["loudness_lufs"] - (-14.0)) <= 1.0)
            tp_v.append(mm["true_peak_dbtp"] <= -1.0)
            retries.append(r["qa"]["retry_rate"])
            shots.append(len(r["timeline"]["shots"]))
            film_rows.append({"aspect": f["aspect"], "size": f"{mm['width']}x{mm['height']}", "duration_s": mm["duration_s"], "av_offset_ms": mm["av_offset_ms"],
                              "lufs": mm["loudness_lufs"], "true_peak_dbtp": mm["true_peak_dbtp"], "retry_rate": r["qa"]["retry_rate"], "status": r["status"]})
        k = len(FILMS)
        check(rows, "video: audio-video offset under 80 ms (ffprobe)", "< 80 ms", f"{sum(av)}/{k}", all(av) and len(av) == k)
        check(rows, "video: duration matches the timeline within 0.1 s", "0.1 s", f"{sum(dur)}/{k}", all(dur) and len(dur) == k)
        check(rows, "video: loudness within 1 LU of -14 LUFS, true peak at or below -1 dBTP", "reported", f"{sum(loud_v)}/{k} loud, {sum(tp_v)}/{k} peak-safe", all(loud_v) and all(tp_v) and len(loud_v) == k)
        check(rows, "video: shot-retry rate reported", "reported", f"{np.mean(retries) if retries else 0:.3f} retries per shot", bool(retries))
        check(rows, "video: identity drift across shots", "reported", NOT, None, "needs a face-embedding model")
        check(rows, "video: prompt adherence on sampled frames", "reported", NOT, None, "needs a vision-language model")
        check(rows, "video: lip-sync", "reported", NOT, None, "no dialogue or speech model")
        detail["films"] = film_rows
        # ------------------------------------------------------------------ image and stems (classical, measured against ground truth)
        yy, xx = np.mgrid[0:96, 0:96].astype(float)
        base = 128 + 60 * np.sin(2 * np.pi * xx / 12) * np.cos(2 * np.pi * yy / 12)
        truth = np.clip(np.stack([base, base * 0.8 + 20, 255 - base], -1), 0, 255).astype(np.uint8)
        hole = np.zeros((96, 96), np.uint8)
        hole[30:50, 30:50] = 255
        broken = truth.copy()
        broken[hole > 0] = 0
        import cv2 as _cv2
        up = svc.save_upload(_cv2.imencode(".png", broken)[1].tobytes(), "texture.png")
        mu = svc.save_upload(_cv2.imencode(".png", hole)[1].tobytes(), "hole.png")
        ij = await run_job(svc, "image_edit", {"upload_id": up["upload_id"], "mask_upload_id": mu["upload_id"], "operation": "inpaint", "method": "exemplar"}, timeout=200)
        psnr_val = None
        if ij["state"] == "done":
            out = _cv2.imread(svc.store.get_asset(ij["result"]["assets"]["png"])["path"], _cv2.IMREAD_COLOR)
            mse = float(np.mean((out[hole > 0].astype(float) - truth[hole > 0].astype(float)) ** 2))
            psnr_val = 99.0 if mse == 0 else 10 * np.log10(255.0 ** 2 / mse)
        check(rows, "image: exemplar inpaint of a textured hole, against ground truth (PSNR)", ">= 30 dB", f"{psnr_val:.1f} dB" if psnr_val is not None else "job failed",
              psnr_val is not None and psnr_val >= 30.0, "classical method on a periodic texture: not a benchmark for photographs")
        from zeros_worker.dsp import wavio as _wav
        t_ = np.arange(FS * 2) / FS
        clicks = np.zeros_like(t_)
        for k in range(8):
            clicks[int(k * 0.25 * FS): int(k * 0.25 * FS) + 60] = 0.8
        tone = 0.3 * np.sin(2 * np.pi * 440 * t_)
        mix = np.stack([tone + clicks + 0.2 * np.sin(2 * np.pi * 660 * t_), tone + clicks], 1)
        wpath = os.path.join(tmp, "mix.wav")
        _wav.write_wav(wpath, mix, FS, 24)
        us = svc.save_upload(open(wpath, "rb").read(), "mix.wav")
        sj = await run_job(svc, "stems", {"upload_id": us["upload_id"]}, timeout=120)
        err = None
        if sj["state"] == "done":
            err = max(sj["result"]["report"]["reconstruction_error"].values())
        check(rows, "song: stem separation reconstructs the mix exactly (harmonic + percussive, centre + side)", "< 1e-6", f"{err:.1e}" if err is not None else "job failed",
              err is not None and err < 1e-6, "classical separation: the separation quality itself is not a trained model's")
        # ------------------------------------------------------------------ web (existing suites, run as they are)
        code = {"status": "not run", "note": "node/tsx not found"}
        try:
            out = subprocess.run(["npx", "tsx", "tests/art-direction.mts"], cwd=ROOT, capture_output=True, text=True, timeout=240,
                                 env={**os.environ, "NODE_PATH": os.environ.get("NODE_PATH", "/opt/npm-tools/node_modules")})
            last = [l for l in out.stdout.splitlines() if "passed" in l][-1:] or ["no summary line"]
            code = {"status": "pass" if out.returncode == 0 else "fail", "summary": last[0]}
        except (OSError, subprocess.SubprocessError, IndexError) as e:
            code = {"status": "not run", "note": str(e)[:120]}
        check(rows, "web: art-direction suite (13 directions, palettes, guard, pipeline)", "all pass", code.get("summary", code.get("note", "")), code["status"] == "pass" if code["status"] in ("pass", "fail") else None)
        check(rows, "web: rendered-page check in Chromium (26 sites, four viewports, AA on pixels)", "all pass", NOT, None, "run `npm run test:browser:art` (about four minutes)")
        check(rows, "web: Lighthouse performance >= 90 and accessibility >= 95", ">= 90 / >= 95", NOT, None, "Lighthouse is not installed in this environment")
        detail["timing_s"] = round(time.time() - t0, 1)
        svc.store.close()
    return {"rows": rows, "detail": detail, "environment": {"python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
                                                             "cpus": os.cpu_count(), "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0][:60]},
            "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def write(result: dict) -> None:
    res_dir = os.path.join(HERE, "results")
    os.makedirs(res_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    with open(os.path.join(res_dir, f"worker-{stamp}.json"), "w") as f:
        json.dump(result, f, indent=2, default=str)
    with open(os.path.join(HERE, "scoreboard.json"), "w") as f:
        json.dump({"rows": result["rows"], "generated": result["generated"]}, f, indent=2)
    passed = sum(1 for r in result["rows"] if r["status"] == "pass")
    failed = sum(1 for r in result["rows"] if r["status"] == "fail")
    nm = sum(1 for r in result["rows"] if r["status"] == NOT)
    lines = ["# Worker scoreboard", "", f"Generated {result['generated']} on {result['environment']['machine']} ({result['environment']['cpus']} CPUs), {result['environment']['ffmpeg']}.",
             "", f"**{passed} measured and passing, {failed} measured and failing, {nm} not measured** (not measured means the test needs a model or a service this environment does not have).",
             "", "| Target | Measured | Status | Note |", "|---|---|---|---|"]
    for r in result["rows"]:
        lines.append(f"| {r['metric']} (target {r['target']}) | {r['measured']} | {r['status']} | {r['note']} |")
    lines += ["", "No row compares Zeros with a proprietary product: the spec's capability targets were not measured against any commercial system."]
    with open(os.path.join(HERE, "SCOREBOARD.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    result = asyncio.run(main())
    write(result)
    fails = [r for r in result["rows"] if r["status"] == "fail"]
    print(f"{sum(r['status'] == 'pass' for r in result['rows'])} pass, {len(fails)} fail, {sum(r['status'] == NOT for r in result['rows'])} not measured")
    for r in fails:
        print("  FAIL", r["metric"], "->", r["measured"])
    sys.exit(1 if fails else 0)
