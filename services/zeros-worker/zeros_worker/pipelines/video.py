"""Video mode (spec 4.7): shots, keyframes, camera moves, dissolves, grade, subtitles, mastered audio, QA and exports. Timeline edits re-render the film.

What runs where, stated plainly:
  * Keyframes are procedural art (deterministic per seed), the pictures you upload, a green-screen composite of your own footage, or an image model
    behind a command backend (ZEROS_WORKER_IMAGE_CMD, refused in Commercial-safe mode unless verified). The built-in engine does NOT generate video
    from text: it moves a still through camera moves, which is a slideshow with motion, not Seedance-class generation.
  * Everything after the keyframes is measured: loudness, true peak, A/V offset, duration, frame jitter and optical-flow motion. Identity drift, prompt
    adherence and lip-sync need a face model, a vision-language model and a speech model: they are reported as NOT measured, never estimated.
  * Frame interpolation uses ffmpeg's minterpolate only when asked; it is not RIFE.
"""
from __future__ import annotations

import asyncio
import colorsys
import hashlib
import json
import math
import os
import re
import subprocess

import cv2
import numpy as np

from .. import provenance
from ..backends import command as C
from ..backends.procedural_music import default_sections
from ..dsp import master as M
from ..dsp import wavio
from .base import BadParams, need_str, num, one_of

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}
RESOLUTIONS = {"360p": 360, "720p": 720, "1080p": 1080}
CAMERAS = ("static", "push", "pull", "pan_left", "pan_right", "zoom")
GRADES = ("none", "warm", "cool", "mono", "cinematic")
TRANSITION_S = 0.5
KEY_MARGIN = 1.25
PROXY_W, PROXY_H = 320, 180
JITTER_LIMIT = 3.0          # mean |second difference of frame luminance| on a 0-255 scale
FLOW_LIMIT_FRAC = 0.08      # 99th percentile optical-flow magnitude per frame, as a fraction of the frame width
LOUDNESS_TARGET = -14.0
TRUE_PEAK_LIMIT = -1.0
# The WAV is mastered 2 dB below the delivered limit. AAC overshoot was measured at 0.5 dB on one film and 1.2 dB on another (-2 dBTP mastered,
# -0.8 dBTP encoded), so a fixed margin has to be generous. The encoded file is what gets measured, never the WAV.
VIDEO_MASTER_PEAK = -3.0
AV_OFFSET_LIMIT_MS = 80.0
SHOT_RETRIES = 3


def frame_size(aspect: str, res: str) -> tuple[int, int]:
    short = RESOLUTIONS[res]
    aw, ah = ASPECTS[aspect]
    if aw >= ah:
        w, h = round(short * aw / ah), short
    else:
        w, h = short, round(short * ah / aw)
    return w - w % 2, h - h % 2


def _enhance_params(p: dict) -> dict:
    """Post-processing options. Each is a real ffmpeg filter (motion-compensated interpolation, Lanczos scaling, deflicker, stabilisation):
    none of them is a learned model, and the film checks measure what they produce."""
    interp = p.get("interpolate_fps")
    if interp not in (None, 48, 60):
        raise BadParams("interpolate_fps must be 48 or 60")
    up = p.get("upscale_height")
    if up not in (None, 720, 1080):
        raise BadParams("upscale_height must be 720 or 1080")
    return {"interpolate_fps": interp, "upscale_height": up, "deflicker": bool(p.get("deflicker", False)), "stabilise": bool(p.get("stabilise", False))}


# ------------------------------------------------------------------------------------------------------------ parameters and shots
def parse_params(p: dict) -> dict:
    shots_in = p.get("shots")
    if shots_in is not None and (not isinstance(shots_in, list) or not (1 <= len(shots_in) <= 24)):
        raise BadParams("shots must be a list of 1 to 24 shots")
    prompt = need_str(p, "prompt", 2000, required=False, default="")
    if not prompt and not shots_in:
        raise BadParams("give a prompt or a list of shots")
    for i, sh in enumerate(shots_in or []):
        _shot_from_dict(i, sh, 0)                       # validates camera, length and text now, not when the job is planned
    dur = num(p, "duration_s", 2, 120, 12)
    fps = int(num(p, "fps", 24, 30, 24) or 24)
    if fps not in (24, 30):
        raise BadParams("fps must be 24 or 30")
    music = one_of(p, "music", ("none", "procedural", "upload"), "procedural")
    if music == "upload" and not p.get("music_upload_id"):
        raise BadParams("music 'upload' needs music_upload_id")
    formats = p.get("formats", ["mp4"])
    if not isinstance(formats, list) or not set(formats) <= {"mp4", "webm", "gif"} or not formats:
        raise BadParams("formats must be a non-empty list of mp4, webm, gif")
    if "mp4" not in formats:
        formats = ["mp4"] + formats
    return {"prompt": prompt, "shots": shots_in, "duration_s": float(dur), "fps": fps, "aspect": one_of(p, "aspect", tuple(ASPECTS), "16:9"),
            "resolution": one_of(p, "resolution", tuple(RESOLUTIONS), "720p"), "music": music, "music_upload_id": p.get("music_upload_id"),
            "grade": one_of(p, "grade", GRADES, "none"), "subtitles": bool(p.get("subtitles", True)), "formats": list(dict.fromkeys(formats)),
            "seed": int(num(p, "seed", 0, 2**31 - 1, 7) or 7), "tempo": num(p, "tempo", 40, 220, 100.0), **_enhance_params(p)}


def _shot_from_dict(i: int, s: dict, seed: int) -> dict:
    if not isinstance(s, dict):
        raise BadParams("each shot must be an object")
    cam = str(s.get("camera", "push")).lower()
    if cam not in CAMERAS:
        raise BadParams("camera must be one of " + ", ".join(CAMERAS))
    sec = float(num(s, "seconds", 1.0, 30.0, 4.0))
    text = str(s.get("text", ""))[:200]
    return {"idx": i, "text": text, "seconds": sec, "camera": cam, "seed": seed, "source": "procedural", "upload_id": s.get("image_upload_id"),
            "green_upload_id": s.get("green_upload_id"), "background_upload_id": s.get("background_upload_id"), "colour": s.get("colour"),
            "region": s.get("region"), "retries": 0}


def plan_shots(p: dict, fps: int) -> list[dict]:
    if p["shots"]:
        return [_shot_from_dict(i, s, p["seed"] + 1009 * i) for i, s in enumerate(p["shots"])]
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", p["prompt"]) if x.strip()] or [p["prompt"] or "shot"]
    n = max(2, min(8, round(p["duration_s"] / 4)))
    t_s = TRANSITION_S
    per = (p["duration_s"] + (n - 1) * t_s) / n
    cams = ["push", "pan_left", "pull", "pan_right", "zoom", "static"]
    out = []
    for i in range(n):
        out.append({"idx": i, "text": sentences[i % len(sentences)][:200], "seconds": round(per, 3), "camera": cams[i % len(cams)], "seed": p["seed"] + 1009 * i,
                    "source": "procedural", "upload_id": None, "green_upload_id": None, "background_upload_id": None, "colour": None, "region": None, "retries": 0})
    return out


def frames_for(sec: float, fps: int) -> int:
    return max(2 * int(round(TRANSITION_S * fps)), int(round(sec * fps)))


def film_seconds(shots: list[dict], fps: int) -> float:
    """The length the file will have: whole frames per shot, minus the frames each dissolve shares."""
    T = int(round(TRANSITION_S * fps))
    frames = sum(frames_for(s["seconds"], fps) for s in shots) - T * (len(shots) - 1)
    return round(frames / fps, 3)


# ------------------------------------------------------------------------------------------------------------ keyframes
def _cover(img: np.ndarray, w: int, h: int) -> np.ndarray:
    ih, iw = img.shape[:2]
    sc = max(w / iw, h / ih)
    r = cv2.resize(img, (max(w, round(iw * sc)), max(h, round(ih * sc))), interpolation=cv2.INTER_AREA)
    y0, x0 = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2
    return r[y0:y0 + h, x0:x0 + w]


def procedural_key(kw: int, kh: int, seed: int, colour: str | None = None) -> np.ndarray:
    rng = np.random.default_rng(seed)
    hue = (seed * 47) % 180
    if colour and re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
        hue = int(colorsys.rgb_to_hls(r, g, b)[0] * 180)
    top = cv2.cvtColor(np.uint8([[[hue % 180, 150, 60]]]), cv2.COLOR_HSV2BGR)[0, 0].astype(np.float32)
    bot = cv2.cvtColor(np.uint8([[[(hue + 40) % 180, 120, 210]]]), cv2.COLOR_HSV2BGR)[0, 0].astype(np.float32)
    yy = np.linspace(0, 1, kh, dtype=np.float32)[:, None, None]
    img = top * (1 - yy) + bot * yy
    img = np.broadcast_to(img, (kh, kw, 3)).copy()
    for _ in range(7):
        cx, cy = rng.random() * kw, rng.random() * kh
        rad = (0.05 + 0.25 * rng.random()) * min(kw, kh)
        col = cv2.cvtColor(np.uint8([[[(hue + int(rng.integers(-25, 26))) % 180, 170, 230]]]), cv2.COLOR_HSV2BGR)[0, 0].astype(np.float32)
        layer = np.zeros((kh, kw), np.float32)
        cv2.circle(layer, (int(cx), int(cy)), int(rad), 1.0, -1)
        layer = cv2.GaussianBlur(layer, (0, 0), max(2.0, rad * 0.25))
        img += layer[:, :, None] * (col - img) * 0.45
    for _ in range(4):
        p0 = (int(rng.random() * kw), int(rng.random() * kh))
        p1 = (int(rng.random() * kw), int(rng.random() * kh))
        cv2.line(img, p0, p1, (235, 240, 245), max(1, int(min(kw, kh) / 160)), cv2.LINE_AA)
    return np.clip(img, 0, 255).astype(np.uint8)


def chroma_composite(fg: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """Replaces green-screen pixels of `fg` with `bg` (same size). Green is found in HSV, the matte is feathered, edges are despilled."""
    hsv = cv2.cvtColor(fg, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, (35, 70, 40), (88, 255, 255)).astype(np.float32) / 255.0
    alpha = cv2.GaussianBlur(1.0 - green, (0, 0), 1.2)[:, :, None]
    spill = fg.astype(np.float32).copy()
    gmax = np.maximum(spill[:, :, 0], spill[:, :, 2])
    spill[:, :, 1] = np.minimum(spill[:, :, 1], gmax)
    out = spill * alpha + bg.astype(np.float32) * (1 - alpha)
    return np.clip(out, 0, 255).astype(np.uint8)


def load_image(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise BadParams("the picture could not be read")
    return img


def keyframe(shot: dict, W: int, H: int, extras: dict) -> tuple[np.ndarray, str]:
    kw, kh = int(W * KEY_MARGIN), int(H * KEY_MARGIN)
    kw, kh = kw - kw % 2, kh - kh % 2
    resolve = extras["resolve_upload"]
    source = "procedural"
    if shot.get("green_upload_id") and shot.get("background_upload_id"):
        fg = _cover(load_image(resolve(shot["green_upload_id"])), kw, kh)
        bg = _cover(load_image(resolve(shot["background_upload_id"])), kw, kh)
        img = chroma_composite(fg, bg)
        source = "green-screen composite"
    elif shot.get("upload_id"):
        img = _cover(load_image(resolve(shot["upload_id"])), kw, kh)
        source = "upload"
    else:
        img = None
        forge = extras.get("image_forge")
        if forge is not None:
            try:
                img = forge.picture(shot.get("text", ""), shot["seed"], kw, kh, extras.get("workdir", "."))
                source = f"command:{forge.model_id or 'unlabelled'}"
            except C.BackendError as e:
                extras.setdefault("notes", []).append(f"shot {shot['idx']}: image command failed ({e}); used procedural art")
                img = None
        if img is None:
            img = procedural_key(kw, kh, shot["seed"], shot.get("colour"))
    reg = shot.get("region")
    if reg:
        x, y, w, h = reg["box"] if isinstance(reg, dict) else reg
        mask = np.zeros((kh, kw), np.uint8)
        x0, y0 = int(x * kw), int(y * kh)
        mask[y0:y0 + max(1, int(h * kh)), x0:x0 + max(1, int(w * kw))] = 255
        img = cv2.inpaint(img, mask, 4, cv2.INPAINT_TELEA)
        source += " + region removed"
    return img, source


class CommandImage:
    """Keyframes from an image model behind ZEROS_WORKER_IMAGE_CMD with {prompt}, {seed}, {w}, {h} and {out} (a PNG path)."""

    def __init__(self, template: str, model_id: str | None, registry, env: dict | None = None):
        C.ensure_allowed(model_id, registry, env)
        self.template, self.model_id = template, model_id
        self.name = f"command:{model_id or 'unlabelled'}"

    def picture(self, prompt: str, seed: int, w: int, h: int, workdir: str) -> np.ndarray:
        out = os.path.join(workdir, f"keyframe-{seed}-{w}x{h}.png")
        C.run(self.template, {"prompt": prompt or "abstract scene", "seed": str(seed), "w": str(w), "h": str(h), "out": out}, 1800.0, workdir)
        img = cv2.imread(out, cv2.IMREAD_COLOR)
        if img is None:
            raise C.BackendError("the image command wrote no readable picture")
        return _cover(img, w, h)


# ------------------------------------------------------------------------------------------------------------ camera
def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def camera_window(camera: str, t: float) -> tuple[float, float, float]:
    """(scale, fx, fy): the visible window as a fraction of the keyframe, and its position within the margin (0..1)."""
    e = _ease(t)
    if camera == "push":
        return 1.0 - 0.2 * e, 0.5, 0.5
    if camera == "pull":
        return 0.8 + 0.2 * e, 0.5, 0.5
    if camera == "zoom":
        return 1.0 - 0.3 * e, 0.5, 0.5
    if camera == "pan_left":
        return 0.82, 1.0 - e, 0.5
    if camera == "pan_right":
        return 0.82, e, 0.5
    return 0.9, 0.5, 0.5


def render_frames(key: np.ndarray, camera: str, n: int, W: int, H: int):
    kh, kw = key.shape[:2]
    for i in range(n):
        t = i / max(1, n - 1)
        s, fx, fy = camera_window(camera, t)
        cw, ch = max(2, int(kw * s)), max(2, int(kh * s))
        x0 = int(round(fx * (kw - cw)))
        y0 = int(round(fy * (kh - ch)))
        crop = key[y0:y0 + ch, x0:x0 + cw]
        yield cv2.resize(crop, (W, H), interpolation=cv2.INTER_AREA if cw > W else cv2.INTER_LINEAR)


def dissolve(a: np.ndarray, b: np.ndarray, k: int, total: int) -> np.ndarray:
    alpha = (k + 1) / (total + 1)
    return cv2.addWeighted(a, 1 - alpha, b, alpha, 0)


# ------------------------------------------------------------------------------------------------------------ QA on proxies
def luminance_jitter(frames: list[np.ndarray]) -> float:
    if len(frames) < 3:
        return 0.0
    L_ = np.array([float(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).mean()) for f in frames])
    return float(np.mean(np.abs(L_[2:] - 2 * L_[1:-1] + L_[:-2])))


def motion_p99_frac(frames: list[np.ndarray]) -> float:
    if len(frames) < 2:
        return 0.0
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    mags = []
    for a, b in zip(grays[:-1], grays[1:]):
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 2, 13, 2, 5, 1.1, 0)
        mags.append(np.hypot(flow[..., 0], flow[..., 1]).ravel())
    m = np.concatenate(mags)
    return float(np.percentile(m, 99) / PROXY_W)


def proxy_qa(shot: dict, extras: dict) -> dict:
    key, _ = keyframe(shot, PROXY_W, PROXY_H, extras)
    n = frames_for(shot["seconds"], 24)
    frames = list(render_frames(key, shot["camera"], min(n, 96), PROXY_W, PROXY_H))
    jit = luminance_jitter(frames)
    flow = motion_p99_frac(frames)
    return {"jitter": round(jit, 4), "motion_p99_frac": round(flow, 5), "pass": jit <= JITTER_LIMIT and flow <= FLOW_LIMIT_FRAC}


def qa_shot(shot: dict, extras: dict) -> dict:
    """Checks the shot on a small proxy; a failing shot gets a new seed (at most SHOT_RETRIES retries). The retry count is part of the record."""
    tries = []
    for r in range(SHOT_RETRIES + 1):
        res = proxy_qa(shot, extras)
        tries.append({"seed": shot["seed"], **res})
        if res["pass"]:
            break
        shot["seed"] = shot["seed"] + 7919
    shot["retries"] = len(tries) - 1
    return {"tries": tries, "passed": tries[-1]["pass"], "retries": shot["retries"]}


# ------------------------------------------------------------------------------------------------------------ music
def make_music(p: dict, film_s: float, workdir: str, extras: dict) -> tuple[str | None, dict]:
    if p["music"] == "none":
        return None, {"mode": "none"}
    out = os.path.join(workdir, "music.wav")
    if p["music"] == "upload":
        x, fs = wavio.read_any(extras["resolve_upload"](p["music_upload_id"]))
        src = "upload"
    else:
        from .song import ProceduralMusic
        bar_s = 240.0 / p["tempo"]
        bars = max(1, int(math.ceil(film_s / bar_s)))
        bp = {"tempo": p["tempo"], "key": "C major", "sections": default_sections(bars)}
        mix = (extras.get("music") or ProceduralMusic()).render(bp, p["seed"], "", "", workdir)
        x, fs = mix["mix"], mix["fs"]
        src = mix.get("backend", "procedural-draft")
    n = int(round(film_s * fs))
    x = x[:n] if x.shape[0] >= n else np.vstack([x, np.zeros((n - x.shape[0], x.shape[1]))])
    mastered, rep = M.master(x, fs, M.MasterSettings(target_lufs=LOUDNESS_TARGET, true_peak_db=VIDEO_MASTER_PEAK))
    M.export_wav(out, mastered, fs, comment=None, bits=24)
    return out, {"mode": p["music"], "source": src, "master": rep["after"], "reached_target": rep["reached_target"], "seconds": round(n / fs, 3)}


# ------------------------------------------------------------------------------------------------------------ grade and subtitles
def write_lut(path: str, grade: str, size: int = 17) -> None:
    if grade == "none":
        return
    rows = []
    for b in range(size):
        for g in range(size):
            for r in range(size):
                x = np.array([r, g, b], float) / (size - 1)
                if grade == "warm":
                    x = np.clip(x * [1.06, 1.0, 0.92], 0, 1)
                elif grade == "cool":
                    x = np.clip(x * [0.94, 1.0, 1.07], 0, 1)
                elif grade == "mono":
                    y = 0.2126 * x[0] + 0.7152 * x[1] + 0.0722 * x[2]
                    x = np.array([y, y, y])
                elif grade == "cinematic":
                    s = x - 0.5
                    x = np.clip(0.5 + s * 1.1 + np.array([-0.02, 0.0, 0.04]) * (1 - np.abs(s)), 0, 1)
                rows.append(" ".join(f"{v:.6f}" for v in x))
    with open(path, "w") as f:
        f.write(f'TITLE "zeros-{grade}"\nLUT_3D_SIZE {size}\n')
        f.write("\n".join(rows) + "\n")


def write_srt(path: str, shots: list[dict], fps: int) -> None:
    t, lines = 0.0, []
    for i, s in enumerate(shots):
        end = t + s["seconds"] - (TRANSITION_S if i < len(shots) - 1 else 0.0)
        if s["text"]:
            lines.append(f"{i + 1}\n{_ts(t)} --> {_ts(end)}\n{s['text']}\n")
        t = end
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) if lines else "1\n00:00:00,000 --> 00:00:00,500\n \n")


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ------------------------------------------------------------------------------------------------------------ rendering
def render_film(ctx, timeline: dict, workdir: str, extras: dict, music_path: str | None, formats: list[str], comment: str) -> dict:
    W, H, fps = timeline["width"], timeline["height"], timeline["fps"]
    shots = timeline["shots"]
    T = int(round(TRANSITION_S * fps))
    srt = os.path.join(workdir, "subs.srt")
    write_srt(srt, shots, fps)
    lut = os.path.join(workdir, "grade.cube")
    write_lut(lut, timeline["grade"])
    out_mp4 = os.path.join(workdir, "film.mp4")
    vf = _filters(timeline, W, H, fps, shots)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    if music_path:
        cmd += ["-i", music_path, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-map", "0:v"]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-metadata", f"comment={comment}", out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=workdir)
    written = 0
    held = None
    shot_sources = []
    per_shot_frames = []
    try:
        for k, s in enumerate(shots):
            ctx.check()
            key, source = keyframe(s, W, H, extras)
            shot_sources.append({"idx": k, "source": source, "key_sha256_16": hashlib.sha256(key.tobytes()).hexdigest()[:16]})
            n = frames_for(s["seconds"], fps)
            hold = []
            count = 0
            for i, fr in enumerate(render_frames(key, s["camera"], n, W, H)):
                if k > 0 and i < T and held is not None:
                    proc.stdin.write(dissolve(held[i], fr, i, T).tobytes())
                    written += 1
                elif k < len(shots) - 1 and i >= n - T:
                    hold.append(fr)
                else:
                    proc.stdin.write(fr.tobytes())
                    written += 1
                count += 1
            per_shot_frames.append(count)
            held = hold if k < len(shots) - 1 else None
            ctx.emit("Generating", 40 + 40 * (k + 1) / len(shots), f"shot {k + 1} of {len(shots)} rendered")
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise C.BackendError(f"ffmpeg failed with exit code {rc}")
    expected = sum(per_shot_frames) - T * (len(shots) - 1)
    res = {"mp4": out_mp4, "frames_written": written, "frames_expected": expected, "shot_sources": shot_sources, "srt": srt}
    if "webm" in formats:
        wp = os.path.join(workdir, "film.webm")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", out_mp4, "-c:v", "libvpx-vp9", "-crf", "34", "-b:v", "0", "-deadline", "realtime", "-cpu-used", "6",
                        "-c:a", "libopus", "-b:a", "128k", "-metadata", f"comment={comment}", wp], check=True, cwd=workdir)
        res["webm"] = wp
    if "gif" in formats:
        gp = os.path.join(workdir, "preview.gif")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-t", "6", "-i", out_mp4, "-filter_complex", "fps=10,scale=320:-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                        gp], check=True, cwd=workdir)
        res["gif"] = gp
    return res


def measure_output(path: str) -> dict:
    pr = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], capture_output=True, text=True, check=True)
    info = json.loads(pr.stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    vfps = v["r_frame_rate"].split("/")
    fps = float(vfps[0]) / float(vfps[1]) if len(vfps) == 2 else float(vfps[0])
    out = {"codec": v["codec_name"], "width": int(v["width"]), "height": int(v["height"]), "fps": round(fps, 3), "duration_s": round(float(info["format"]["duration"]), 3),
           "video_start_s": float(v.get("start_time", 0) or 0), "audio": a is not None}
    if a is not None:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
        tail = r.stderr[r.stderr.rfind("Summary:"):]
        m_i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
        m_p = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
        out["loudness_lufs"] = float(m_i.group(1)) if m_i else None
        out["true_peak_dbtp"] = float(m_p.group(1)) if m_p else None
        out["audio_start_s"] = float(a.get("start_time", 0) or 0)
        out["av_offset_ms"] = round((out["audio_start_s"] - out["video_start_s"]) * 1000, 2)
    return out


def film_checks(meas: dict, timeline: dict, music: dict) -> dict:
    checks = {}

    def add(name, value, passed, required=True, note=None):
        checks[name] = {"value": value, "pass": None if passed is None else bool(passed), "required": required, **({"note": note} if note else {})}
    out_w, out_h = timeline.get("output_size", [timeline["width"], timeline["height"]])
    add("resolution", f'{meas["width"]}x{meas["height"]}', (meas["width"], meas["height"]) == (out_w, out_h))
    add("frame_rate", meas["fps"], abs(meas["fps"] - timeline.get("output_fps", timeline["fps"])) < 0.05)
    expect = timeline["film_seconds"]
    add("duration", meas["duration_s"], abs(meas["duration_s"] - expect) <= 0.1)
    if meas.get("audio"):
        add("loudness_lufs", meas.get("loudness_lufs"), meas.get("loudness_lufs") is not None and abs(meas["loudness_lufs"] - LOUDNESS_TARGET) <= 1.0)
        add("true_peak_dbtp", meas.get("true_peak_dbtp"), meas.get("true_peak_dbtp") is not None and meas["true_peak_dbtp"] <= TRUE_PEAK_LIMIT + 0.1)
        add("av_offset_ms", meas.get("av_offset_ms"), meas.get("av_offset_ms") is not None and abs(meas["av_offset_ms"]) < AV_OFFSET_LIMIT_MS)
    add("shot_motion_and_flicker", max((s["qa"]["tries"][-1]["motion_p99_frac"] for s in timeline["shots"]), default=0), all(s["qa"]["passed"] for s in timeline["shots"]))
    add("prompt_adherence", None, None, required=False, note="needs a vision-language model: not measured")
    add("identity_drift", None, None, required=False, note="needs a face-embedding model: not measured")
    add("lip_sync", None, None, required=False, note="no dialogue or speech model: not measured")
    return checks


def finalize(ctx, timeline: dict, workdir: str, extras: dict, music_path: str | None, music: dict, formats: list[str], models: list[str], backend: str, job_kind: str) -> dict:
    prov = provenance.manifest(ctx.id, job_kind, backend, models, {"shots": len(timeline["shots"]), "seed": timeline["seed"]})
    comment = provenance.comment(prov)
    rendered = render_film(ctx, timeline, workdir, extras, music_path, formats, comment)
    meas = measure_output(rendered["mp4"])
    checks = film_checks(meas, timeline, music)
    required = [k for k, c in checks.items() if c["required"] and c["pass"] is not None]
    passes = all(checks[k]["pass"] for k in required) and rendered["frames_written"] == rendered["frames_expected"]
    failed = [k for k in required if not checks[k]["pass"]] + ([] if rendered["frames_written"] == rendered["frames_expected"] else ["frame_count"])
    qa = {"status": "final" if passes else "draft", "failed_checks": failed, "checks": checks, "measured": meas, "music": music,
          "frames": {"written": rendered["frames_written"], "expected": rendered["frames_expected"]}, "shot_sources": rendered["shot_sources"],
          "retry_rate": round(sum(s["retries"] for s in timeline["shots"]) / max(1, len(timeline["shots"])), 3), "provenance": prov}
    assets = {}
    meta = {"prompt": timeline.get("prompt"), "timeline": {k: v for k, v in timeline.items() if k != "shots"}, "models": models, "backend": backend, "qa": qa}
    assets["mp4"] = ctx.asset(rendered["mp4"], "video", "video/mp4", meta)["id"]
    if "webm" in rendered:
        assets["webm"] = ctx.asset(rendered["webm"], "video", "video/webm", meta)["id"]
    if "gif" in rendered:
        assets["gif"] = ctx.asset(rendered["gif"], "preview", "image/gif", meta)["id"]
    assets["srt"] = ctx.asset(rendered["srt"], "subtitles", "application/x-subrip", meta)["id"]
    if music_path:
        assets["music"] = ctx.asset(music_path, "audio", "audio/wav", meta)["id"]
    rp = os.path.join(workdir, "video-report.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump({**qa, "timeline": timeline}, f, indent=2, default=str)
    assets["report"] = ctx.asset(rp, "report", "application/json", meta)["id"]
    return {"status": qa["status"], "failed_checks": failed, "assets": assets, "qa": qa, "timeline": timeline}


def _build_timeline_base(p: dict, shots: list[dict], prompt: str) -> dict:
    W, H = frame_size(p["aspect"], p["resolution"])
    return {"prompt": prompt, "width": W, "height": H, "fps": p["fps"], "aspect": p["aspect"], "resolution": p["resolution"], "grade": p["grade"],
            "subtitles": p["subtitles"], "shots": shots, "film_seconds": film_seconds(shots, p["fps"]), "seed": p["seed"], "music": p["music"], "edits": []}


async def video_runner(ctx, raw: dict) -> dict:
    p = parse_params(raw)
    ex = ctx.extras
    extras = {"resolve_upload": ex["resolve_upload"], "image_forge": ex.get("image_forge"), "workdir": ctx.workdir, "music": ex.get("music"), "notes": []}
    ctx.emit("Understanding", 3, f'{p["aspect"]} {p["resolution"]} at {p["fps"]} fps, grade {p["grade"]}')
    shots = await ctx.step("plan", lambda: plan_shots(p, p["fps"]), blocking=True)
    timeline = build_timeline(p, shots, p["prompt"])
    ctx.emit("Planning", 10, f'{len(shots)} shot(s), {timeline["film_seconds"]} s film')

    def qa_all():
        out = []
        for s in timeline["shots"]:
            s["qa"] = qa_shot(s, extras)
            out.append(s["qa"])
        return out
    await asyncio.to_thread(qa_all)
    ctx.emit("Checking", 25, "shot proxies checked: " + ", ".join(f"shot {s['idx'] + 1} retries {s['retries']}" for s in timeline["shots"]))
    music_path, music = await ctx.step("music", lambda: make_music(p, timeline["film_seconds"], ctx.workdir, extras), blocking=True) if p["music"] != "none" else (None, {"mode": "none"})
    if isinstance(music_path, list):
        music_path = music_path[0]
    backend = "procedural-blockout" if extras["image_forge"] is None else extras["image_forge"].name
    models = [extras["image_forge"].model_id] if extras["image_forge"] is not None and extras["image_forge"].model_id else []
    out = await asyncio.to_thread(finalize, ctx, timeline, ctx.workdir, extras, music_path, music, p["formats"], models, backend, "video")
    out["notes"] = extras["notes"] + ["the built-in engine animates keyframes; it does not generate video from text", "identity drift, prompt adherence and lip-sync are not measured"]
    out["timeline"] = {k: v for k, v in timeline.items()}
    return out


def apply_edit(timeline: dict, op: dict) -> dict:
    shots = timeline["shots"]
    if op.get("op") not in ("trim", "slow", "extend", "camera", "background", "region", "grade", "subtitles"):
        raise BadParams("unknown edit: " + str(op.get("op")))
    if op["op"] in ("grade",):
        if op.get("grade") not in GRADES:
            raise BadParams("grade must be one of " + ", ".join(GRADES))
        timeline["grade"] = op["grade"]
        return {"changed": []}
    if op["op"] == "subtitles":
        timeline["subtitles"] = bool(op.get("on", True))
        return {"changed": []}
    i = int(op.get("shot", -1))
    if not (0 <= i < len(shots)):
        raise BadParams(f"shot must be between 0 and {len(shots) - 1}")
    s = shots[i]
    if op["op"] == "trim":
        s["seconds"] = float(num({"v": op.get("seconds", 0)}, "v", 1.0, 30.0))
    elif op["op"] == "slow":
        s["seconds"] = round(min(30.0, s["seconds"] * float(num({"v": op.get("factor", 1.5)}, "v", 0.5, 3.0))), 3)
    elif op["op"] == "extend":
        s["seconds"] = round(min(30.0, s["seconds"] + float(num({"v": op.get("seconds", 1)}, "v", 0.1, 10.0))), 3)
    elif op["op"] == "camera":
        if op.get("camera") not in CAMERAS:
            raise BadParams("camera must be one of " + ", ".join(CAMERAS))
        s["camera"] = op["camera"]
    elif op["op"] == "background":
        if not (op.get("green_upload_id") and op.get("background_upload_id")):
            raise BadParams("background needs green_upload_id and background_upload_id")
        s["green_upload_id"], s["background_upload_id"] = op["green_upload_id"], op["background_upload_id"]
    elif op["op"] == "region":
        box = op.get("box")
        if not (isinstance(box, list) and len(box) == 4 and all(0 <= float(v) <= 1 for v in box)):
            raise BadParams("region box must be [x, y, w, h] as fractions of the frame")
        s["region"] = {"box": [float(v) for v in box]}
    timeline["film_seconds"] = film_seconds(shots, timeline["fps"])
    timeline["edits"].append(op)
    return {"changed": [i]}


def build_timeline(p: dict, shots: list[dict], prompt: str) -> dict:
    tl = _build_timeline_base(p, shots, prompt)
    enh = {k: p.get(k) for k in ("interpolate_fps", "upscale_height", "deflicker", "stabilise")}
    enh = {"interpolate_fps": enh["interpolate_fps"], "upscale_height": enh["upscale_height"], "deflicker": bool(enh["deflicker"]), "stabilise": bool(enh["stabilise"])}
    out_w, out_h = tl["width"], tl["height"]
    if enh["upscale_height"] and enh["upscale_height"] > out_h:
        out_h = enh["upscale_height"]
        out_w = round(tl["width"] * out_h / tl["height"])
        out_w -= out_w % 2
    tl["enhance"] = enh
    tl["output_size"] = [out_w, out_h]
    tl["output_fps"] = enh["interpolate_fps"] or tl["fps"]
    return tl


def _filters(timeline: dict, W: int, H: int, fps: int, shots: list[dict]) -> list[str]:
    """The ffmpeg filter chain, in the order that keeps each step's input sensible: stabilise, deflicker, grade, scale, interpolate, subtitles last
    so the subtitles are drawn at the output resolution."""
    vf = []
    enh = timeline.get("enhance", {})
    if enh.get("stabilise"):
        vf.append("deshake")
    if enh.get("deflicker"):
        vf.append("deflicker=size=5:mode=pm")
    if timeline["grade"] != "none":
        vf.append("lut3d=file=grade.cube")
    out_w, out_h = timeline.get("output_size", [W, H])
    if (out_w, out_h) != (W, H):
        vf.append(f"scale={out_w}:{out_h}:flags=lanczos,unsharp=5:5:0.6:5:5:0.0")
    out_fps = timeline.get("output_fps", fps)
    if out_fps != fps:
        vf.append(f"minterpolate=fps={out_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
    if timeline["subtitles"] and any(s["text"] for s in shots):
        vf.append("subtitles=filename=subs.srt:force_style='FontName=DejaVu Sans,FontSize=22,Outline=2,Alignment=2,MarginV=28'")
    return vf


def _key_hash(shot: dict, tl: dict, extras: dict) -> str:
    key, _ = keyframe(shot, tl["width"], tl["height"], extras)
    return hashlib.sha256(key.tobytes()).hexdigest()[:16]


async def video_edit_runner(ctx, raw: dict) -> dict:
    tl = raw.get("timeline")
    if not isinstance(tl, dict) or "shots" not in tl:
        raise BadParams("timeline (from a video job result) is required")
    ops = raw.get("ops")
    if not isinstance(ops, list) or not ops or len(ops) > 20:
        raise BadParams("ops must be a list of 1 to 20 edits")
    ex = ctx.extras
    extras = {"resolve_upload": ex["resolve_upload"], "image_forge": ex.get("image_forge"), "workdir": ctx.workdir, "music": ex.get("music"), "notes": []}
    before = json.loads(json.dumps(tl))
    before_hash = {s["idx"]: _key_hash(s, before, extras) for s in before["shots"]}
    changed = set()
    for op in ops:
        changed |= set(apply_edit(tl, op)["changed"])
    after_hash = {s["idx"]: _key_hash(s, tl, extras) for s in tl["shots"]}
    unchanged = [s["idx"] for s in tl["shots"] if s["idx"] not in changed]
    identical = all(before_hash[i] == after_hash[i] for i in unchanged)
    for s in tl["shots"]:
        s.pop("qa", None)
    await asyncio.to_thread(lambda: [s.__setitem__("qa", qa_shot(s, extras)) for s in tl["shots"]])
    formats = raw.get("formats", ["mp4"])
    music_upload = raw.get("music_upload_id")
    p = {"music": "upload" if music_upload else (tl.get("music") or "procedural"), "music_upload_id": music_upload, "tempo": 100.0, "seed": tl.get("seed", 7)}
    if p["music"] != "none":
        music_path, music = await ctx.step("music", lambda: make_music(p, tl["film_seconds"], ctx.workdir, extras), blocking=True)
    else:
        music_path, music = None, {"mode": "none"}
    backend = "procedural-blockout" if extras["image_forge"] is None else extras["image_forge"].name
    out = await asyncio.to_thread(finalize, ctx, tl, ctx.workdir, extras, music_path, music, formats, [], backend, "video_edit")
    out["edit"] = {"ops": ops, "changed_shots": sorted(changed), "unchanged_shots": unchanged, "unchanged_keyframes_identical": identical}
    return out
