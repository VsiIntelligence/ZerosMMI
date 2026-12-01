"""3D Model mode (spec 4.4): understand, write a Modeling Brief, critique it once, generate candidates, repair, decimate, unwrap, bake PBR maps,
run the QA gate, and export GLB, OBJ (with MTL and textures), USDZ and, in print mode, STL and 3MF. Edits change part state and re-run the same pipeline.

What runs where, stated plainly:
  * The built-in engine ("procedural-blockout") builds blockouts for six object families (vase, bottle, cup, lamp, column, ring) and a placeholder
    sphere for anything else. It does not read pictures: a reference image is used only to score the silhouette of the candidates.
  * A command backend (ZEROS_WORKER_3D_CMD, see backends/command.py) can run a real image-to-3D model. It is refused in Commercial-safe mode unless
    its registry entry is verified permissive or the owner cleared it.
  * Repair, decimation, unwrapping, print checks and the QA metrics are measured. Normal maps and ambient occlusion are approximate and labelled so.
"""
from __future__ import annotations

import asyncio
import functools
import json
import math
import os
import re
import zipfile

import cv2
import numpy as np

from .. import provenance
from ..backends import command as C
from ..geometry import bake as B
from ..geometry import mesh as G
from ..geometry import repair as R
from ..geometry import uv as U
from ..geometry import voxel as V
from .base import BadParams, need_str, num

MATERIALS = {
    "glaze": {"albedo": (236, 230, 220), "roughness": 0.18, "metallic": 0.0},
    "matte": {"albedo": (200, 200, 205), "roughness": 0.70, "metallic": 0.0},
    "wood": {"albedo": (150, 100, 60), "roughness": 0.60, "metallic": 0.0},
    "metal": {"albedo": (200, 200, 210), "roughness": 0.30, "metallic": 1.0},
    "plastic": {"albedo": (220, 60, 60), "roughness": 0.45, "metallic": 0.0},
}
COLOR_WORDS = {"red": "#c0392b", "blue": "#2e5cb8", "green": "#2e8b57", "yellow": "#e0b100", "white": "#f2f2f2", "black": "#1b1b1b", "gold": "#c9a23a",
               "grey": "#8a8f98", "gray": "#8a8f98", "orange": "#e67e22", "purple": "#7d3c98", "brown": "#7b4a2a", "pink": "#e68fb1", "cream": "#f1e7d0"}
SUBJECTS = [(r"\b(vase|vessel|urn|jar)\b", "vase"), (r"\b(cup|mug|goblet)\b", "cup"), (r"\b(lamp|lantern|lighthouse)\b", "lamp"),
            (r"\b(bottle|flask|decanter)\b", "bottle"), (r"\b(column|pillar|pedestal)\b", "column"), (r"\b(ring|hoop|donut|torus)\b", "ring")]
DEFAULT_DIMS = {"vase": {"height": 0.30, "radius": 0.09}, "bottle": {"height": 0.26, "radius": 0.05}, "cup": {"height": 0.10, "radius": 0.04},
                "lamp": {"height": 0.50}, "column": {"height": 0.60, "radius": 0.06}, "ring": {"radius": 0.12, "thickness": 0.025}, "blob": {"size": 0.50}}
PART_NAMES = {"vase": ["body"], "bottle": ["body"], "cup": ["body", "handle"], "lamp": ["base", "pole", "shade"], "column": ["base", "shaft", "capital"], "ring": ["ring"], "blob": ["blob"]}
SYNONYMS = {"handle": ["handle", "grip", "ear"], "shade": ["shade", "lampshade"], "base": ["base", "foot", "bottom", "plinth"], "pole": ["pole", "stem", "rod", "stalk"],
            "body": ["body", "belly"], "shaft": ["shaft", "column"], "capital": ["capital", "cap"], "ring": ["ring", "band"], "blob": ["blob", "shape"]}
SYMMETRY = {"vase": "radial, about the vertical axis", "bottle": "radial, about the vertical axis", "cup": "radial body with a handle on one side",
            "lamp": "radial about the pole", "column": "square section, symmetric about the centre", "ring": "radial", "blob": "none (organic)", "upload": "as supplied"}
SILHOUETTE = {"vase": "a bulging body narrowing to a neck and a flared lip", "bottle": "a body, a shoulder and a narrow neck", "cup": "a straight-sided cylinder with a loop handle",
              "lamp": "a round base, a thin pole and a tapered shade", "column": "a square plinth, a round shaft and a square capital", "ring": "a flat torus",
              "blob": "a lumpy sphere (placeholder)", "upload": "as supplied"}
BUILD_MM = (220.0, 220.0, 250.0)
USE_BUDGET = {"game": 6000, "print": 60000, "arvr": 12000, "product": 20000, "art": 30000}
MAX_UPLOAD_PARTS = 16


# ------------------------------------------------------------------------------------------------------------ parameters
def subject_of(prompt: str) -> str:
    for rx, name in SUBJECTS:
        if re.search(rx, prompt or "", re.I):
            return name
    return "blob"


def colour_of(prompt: str) -> str | None:
    for w, hx in COLOR_WORDS.items():
        if re.search(r"\b" + w + r"\b", prompt or "", re.I):
            return hx
    m = re.search(r"#[0-9a-fA-F]{6}\b", prompt or "")
    return m.group(0).lower() if m else None


def parse_params(p: dict) -> dict:
    prompt = need_str(p, "prompt", 2000, required=False, default="")
    mesh_up = need_str(p, "mesh_upload_id", 32, required=False) or None
    image_up = need_str(p, "image_upload_id", 32, required=False) or None
    if not prompt and not mesh_up and not image_up:
        raise BadParams("give a prompt, an image_upload_id or a mesh_upload_id")
    use = str(p.get("use_case", "product")).lower()
    if use not in USE_BUDGET:
        raise BadParams("use_case must be one of " + ", ".join(USE_BUDGET))
    sub_in = p.get("subject")
    if sub_in is not None and str(sub_in).lower() not in DEFAULT_DIMS:
        raise BadParams("subject must be one of " + ", ".join(DEFAULT_DIMS))
    subject = "upload" if mesh_up else (str(sub_in).lower() if sub_in else subject_of(prompt))
    if subject == "upload":
        subject = "upload"
    material = str(p.get("material", "glaze" if subject in ("vase", "bottle") else "matte")).lower()
    if material not in MATERIALS:
        raise BadParams("material must be one of " + ", ".join(MATERIALS))
    budget = p.get("polygon_budget", USE_BUDGET[use])
    try:
        budget = int(budget)
    except (TypeError, ValueError):
        raise BadParams("polygon_budget must be a whole number") from None
    if not (500 <= budget <= 200000):
        raise BadParams("polygon_budget must be between 500 and 200000")
    tex = str(p.get("texture", "512"))
    if tex not in ("512", "1024", "2048"):
        raise BadParams("texture must be 512, 1024 or 2048")
    dims = {}
    for k, v in (p.get("dims") or {}).items():
        if k not in ("height", "radius", "size", "thickness"):
            raise BadParams(f"unknown dimension {k!r}")
        dims[k] = float(num({"v": v}, "v", 0.005, 10.0))
    seed_default = (sum(ord(c) * (i + 1) for i, c in enumerate(prompt + (mesh_up or "") + (image_up or ""))) % 99991) + 1
    return {"prompt": prompt, "subject": subject, "mesh_upload_id": mesh_up, "image_upload_id": image_up, "use_case": use,
            "print": bool(p.get("print")) or use == "print", "height_mm": num(p, "height_mm", 5, 400, None), "wall_mm": num(p, "wall_mm", 0.4, 10, 1.2),
            "material": material, "budget": budget, "texture": int(tex), "candidates": int(num(p, "candidates", 1, 4, 2) or 2),
            "seed": int(num(p, "seed", 0, 2**31 - 1, seed_default) or seed_default), "scale": float(num(p, "scale", 0.05, 20.0, 1.0) or 1.0),
            "dims": dims, "colour": colour_of(prompt)}


# ------------------------------------------------------------------------------------------------------------ geometry helpers
def _move(m: G.Mesh, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> G.Mesh:
    out = m.copy()
    out.v = m.v + np.array([dx, dy, dz])
    return out


def _rot_x90(m: G.Mesh) -> G.Mesh:
    out = m.copy()
    out.v = np.stack([m.v[:, 0], -m.v[:, 2], m.v[:, 1]], axis=1)
    return out


def _rgb(hx: str | None) -> tuple[int, int, int] | None:
    if not hx:
        return None
    h = hx.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


class Part:
    def __init__(self, name: str, mesh: G.Mesh):
        self.name, self.mesh = name, mesh


def procedural_parts(subject: str, dims: dict, seed: int) -> list[Part]:
    d = {**DEFAULT_DIMS[subject], **dims}
    seg = (32, 48, 64)[seed % 3]
    if subject == "vase":
        h, r = d["height"], d["radius"]
        return [Part("body", G.vase(h=h, r=r, segments=seg, name="body"))]
    if subject == "bottle":
        h, r = d["height"], d["radius"]
        prof = [(0, 0), (r, 0), (r, 0.7 * h), (0.4 * r, 0.85 * h), (0.4 * r, h), (0, h)]
        return [Part("body", G.lathe(prof, seg, "body"))]
    if subject == "cup":
        h, r = d["height"], d["radius"]
        body = _move(G.cylinder(r=r, h=h, segments=seg, name="body"), dz=h / 2)
        handle = _move(_rot_x90(G.torus(R=h * 0.3, r=h * 0.08, nu=seg // 2, nv=16, name="handle")), dx=r, dz=h * 0.5)
        return [Part("body", body), Part("handle", handle)]
    if subject == "lamp":
        H = d["height"]
        base = _move(G.cylinder(r=0.22 * H, h=0.04 * H, segments=seg, name="base"), dz=0.02 * H)
        pole = _move(G.cylinder(r=0.02 * H, h=0.62 * H, segments=max(16, seg // 2), name="pole"), dz=0.35 * H)
        shade = _move(G.lathe([(0, 0), (0.20 * H, 0), (0.30 * H, 0.25 * H), (0, 0.25 * H)], seg, "shade"), dz=0.60 * H)
        return [Part("base", base), Part("pole", pole), Part("shade", shade)]
    if subject == "column":
        H, r = d["height"], d["radius"]
        base = _move(G.box((0.22 * H, 0.22 * H, 0.04 * H), 1, "base"), dz=0.02 * H)
        shaft = _move(G.cylinder(r=r, h=0.8 * H, segments=seg, name="shaft"), dz=0.44 * H)
        cap = _move(G.box((0.18 * H, 0.18 * H, 0.05 * H), 1, "capital"), dz=0.865 * H)
        return [Part("base", base), Part("shaft", shaft), Part("capital", cap)]
    if subject == "ring":
        return [Part("ring", G.torus(R=d["radius"], r=d["thickness"], nu=seg, nv=16, name="ring"))]
    s = d["size"]
    blob = G.displace(G.uv_sphere(0.5 * s, 40, 20, "blob"), 0.06 * s, seed, 2.0)
    return [Part("blob", _move(blob, dz=0.5 * s))]


def model_height_m(subject: str, dims: dict) -> float:
    d = {**DEFAULT_DIMS[subject], **dims}
    if subject in ("vase", "bottle", "cup", "lamp", "column"):
        return float(d["height"])
    if subject == "ring":
        return 2 * (d["radius"] + d["thickness"])
    return float(d["size"])


def feature_m(subject: str, dims: dict) -> float:
    """The thinnest feature's diameter in metres: the number the print critique checks against twice the wall."""
    d = {**DEFAULT_DIMS[subject], **dims}
    return {"vase": 0.8 * d.get("radius", 0.09), "bottle": 0.8 * d.get("radius", 0.05), "cup": 0.16 * d.get("height", 0.10), "lamp": 0.04 * d.get("height", 0.5),
            "column": 0.04 * d.get("height", 0.6), "ring": 2 * d.get("thickness", 0.025), "blob": 0.5 * d.get("size", 0.5)}.get(subject, 0.05)


def effective(raw: G.Mesh, st: dict, default_rgb: tuple) -> G.Mesh:
    m = raw
    if st.get("smooth"):
        m = R.smooth(m, iterations=int(st["smooth"]))
    c = m.v.mean(axis=0)
    f = np.asarray(st.get("sxyz", [1, 1, 1]), float)
    v = (m.v - c) * f + c + np.asarray(st.get("offset", [0, 0, 0]), float)
    rgb = _rgb(st.get("color")) or default_rgb
    return G.Mesh(v, m.f.copy(), np.tile(np.array(rgb, np.uint8), (len(v), 1)), None, m.name)


def assemble(meshes: list[G.Mesh]) -> G.Mesh:
    V, F, C, off = [], [], [], 0
    for m in meshes:
        V.append(m.v)
        F.append(m.f + off)
        C.append(m.colors if m.colors is not None else np.full((len(m.v), 3), 200, np.uint8))
        off += len(m.v)
    return G.Mesh(np.vstack(V), np.vstack(F), np.vstack(C), None, "model")


def min_wall_mm(m: G.Mesh, samples: int = 300, seed: int = 0) -> float:
    """Sampled estimate of the thinnest wall: rays from random surface points, inward along the normal, to the first exit face.
    Not exhaustive: it samples the surface, so a thin feature that no sample sees is not reported."""
    if len(m.f) == 0:
        return float("inf")
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(m.v), size=min(samples, len(m.v)), replace=False)
    vn = m.vertex_normals()
    diag = float(np.linalg.norm(m.extent())) or 1.0
    eps = 1e-5 * diag
    o, d = m.v[idx] - vn[idx] * eps, -vn[idx]
    tri = m.v[m.f]
    v0, e1, e2 = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    fn = np.cross(e1, e2)
    fn = fn / (np.linalg.norm(fn, axis=1, keepdims=True) + 1e-300)
    best = np.full(len(idx), np.inf)
    for s in range(0, len(idx), 16):
        oo, dd = o[s:s + 16], d[s:s + 16]
        pvec = np.cross(dd[:, None, :], e2[None, :, :])
        det = np.einsum("fi,kfi->kf", e1, pvec)
        ok = np.abs(det) > 1e-14
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tvec = oo[:, None, :] - v0[None, :, :]
        uu = np.einsum("kfi,kfi->kf", tvec, pvec) * inv
        qvec = np.cross(tvec, e1[None, :, :])
        vv = np.einsum("kd,kfd->kf", dd, qvec) * inv
        t = np.einsum("fi,kfi->kf", e2, qvec) * inv
        facing = np.einsum("kd,fd->kf", dd, fn)                  # only exit faces count: the ray leaves the solid there
        hit = ok & (uu >= 0) & (vv >= 0) & (uu + vv <= 1) & (t > 0.5 * eps) & (facing > 0)
        best[s:s + 16] = np.minimum(best[s:s + 16], np.where(hit, t, np.inf).min(axis=1))
    finite = best[np.isfinite(best)]
    return float(finite.min()) if finite.size else float("inf")


def normalize_mask(mask: np.ndarray, size: int = 256, pad: float = 0.08) -> np.ndarray:
    """Crops to the silhouette's bounding box and centres it on a square canvas, so IoU does not depend on scale or position."""
    out = np.zeros((size, size), bool)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return out
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8) * 255
    h, w = crop.shape
    sc = size * (1 - 2 * pad) / max(h, w)
    nw, nh = max(1, round(w * sc)), max(1, round(h * sc))
    res = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA) > 127
    oy, ox = (size - nh) // 2, (size - nw) // 2
    out[oy:oy + nh, ox:ox + nw] = res
    return out


def reference_mask(path: str) -> np.ndarray:
    """The foreground of a picture: its alpha channel when it has one, else the pixels that differ from the border colour (largest blob)."""
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise BadParams("the reference picture could not be read")
    if img.ndim == 3 and img.shape[2] == 4 and (img[:, :, 3] < 250).any():
        mask = img[:, :, 3] > 127
    else:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        border = np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])
        bg = float(np.median(border))
        mask = (np.abs(gray.astype(float) - bg) > 25).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask)
        if n > 1:
            keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            mask = (lab == keep).astype(np.uint8)
        mask = mask > 0
    if not mask.any():
        raise BadParams("no foreground was found in the reference picture")
    return normalize_mask(mask, 256)


def segment_upload(path: str) -> list[Part]:
    m, _ = R.repair(G.load(path), passes=3)
    lab, _ = R.segment_parts(m, crease_deg=35, min_faces=12)
    parts = []
    for k in range(min(int(lab.max()) + 1, MAX_UPLOAD_PARTS)):
        sel = m.f[lab == k]
        used, inv = np.unique(sel.reshape(-1), return_inverse=True)
        parts.append(Part(f"part-{k}", G.Mesh(m.v[used], inv.reshape(-1, 3), None, None, f"part-{k}")))
    return parts


# ------------------------------------------------------------------------------------------------------------ brief and critique
def make_brief(p: dict, dims: dict, color: str | None) -> dict:
    subject = p["subject"]
    names = PART_NAMES.get(subject, ["part-0"])
    d = {**DEFAULT_DIMS.get(subject, {}), **dims}
    H = model_height_m(subject, dims) if subject in DEFAULT_DIMS else 0.5
    risks = []
    if subject == "blob":
        risks.append("placeholder geometry: the built-in engine has no model for this subject; set ZEROS_WORKER_3D_CMD for a real generator")
    if p["image_upload_id"]:
        risks.append("the built-in engine does not read pictures: the reference silhouette only scores the candidates")
    if subject in ("cup", "lamp", "column"):
        risks.append("parts are merged into one closed surface for print by a voxel union; the merge is resolution-limited and thin joins can be lost")
    if p["print"]:
        risks.append("print: thin features below twice the wall thickness may fail")
    brief = {"subject": subject, "parts": [{"name": n} for n in names], "dims": d, "symmetry": SYMMETRY.get(subject, "as supplied"),
             "silhouette": SILHOUETTE.get(subject, "as supplied"), "proportions": (f"height {H:.3f} m" + (f", height to diameter {H / max(1e-9, 2 * d.get('radius', H / 2)):.2f}" if 'radius' in d else "")),
             "materials": {"main": p["material"], "colour": color}, "units": "metres (converted to millimetres for print)",
             "topology_plan": {"polygon_budget": p["budget"], "method": "repair, quadric-error vertex clustering to the budget, repair again, UV unwrap, bake", "lods": [1.0, 0.25],
                               "texture": p["texture"]}, "risks": risks}
    issues, revised = critique_brief(brief, p)
    brief["critique"] = {"issues": issues, "revised_height_mm": revised}
    return brief


def critique_brief(brief: dict, p: dict) -> tuple[list[str], float | None]:
    """The plan check, run once before any geometry: a print must not carry features thinner than twice its wall, and the height is raised when it has to be."""
    issues, revised = [], None
    if not p["print"]:
        return issues, None
    subject, dims = brief["subject"], brief["dims"]
    if subject not in DEFAULT_DIMS:
        return issues, None
    H_m = model_height_m(subject, dims)
    f_m = feature_m(subject, dims)
    wall = p["wall_mm"]
    if p["height_mm"]:
        s = p["height_mm"] / (H_m * 1000.0)
        if s * f_m * 1000.0 < 2 * wall:
            need = 2 * wall / (f_m * 1000.0) * H_m * 1000.0
            revised = float(math.ceil(need))
            issues.append(f"the thinnest feature would be {s * f_m * 1000:.2f} mm at {p['height_mm']:.0f} mm tall, under twice the {wall} mm wall: height raised to {revised:.0f} mm")
        else:
            issues.append("plan checks passed")
    else:
        if f_m * 1000.0 < 2 * wall:
            issues.append(f"the thinnest feature is {f_m * 1000:.2f} mm at the default size, under twice the {wall} mm wall: printing at a larger height is advised")
        else:
            issues.append("plan checks passed")
    return issues, revised


# ------------------------------------------------------------------------------------------------------------ state and edits
def initial_state(names: list[str], color: str | None) -> list[dict]:
    return [{"name": n, "sxyz": [1.0, 1.0, 1.0], "offset": [0.0, 0.0, 0.0], "color": color if i == 0 else None, "smooth": 0} for i, n in enumerate(names)]


def parse_edit(text: str, names: list[str]) -> list[dict]:
    t = (text or "").lower().strip()
    if not t:
        raise BadParams("the instruction is empty")
    target = None
    for n in names:
        if re.search(r"\b" + re.escape(n) + r"s?\b", t):
            target = n
            break
    if target is None:
        for n in names:
            if any(re.search(r"\b" + w + r"s?\b", t) for w in SYNONYMS.get(n, [])):
                target = n
                break
    m = re.search(r"\bpart\s*(\d+)\b", t)
    if target is None and m and f"part-{m.group(1)}" in names:
        target = f"part-{m.group(1)}"
    ops = []
    hx = colour_of(t)
    if hx and re.search(r"\b(colou?r|paint|recolou?r|make|turn|red|blue|green|yellow|white|black|gold|grey|gray|orange|purple|brown|pink|cream)\b", t):
        if target is None:
            raise BadParams("say which part to recolour: " + ", ".join(names))
        ops.append({"op": "colour", "target": target, "hex": hx})
    if re.search(r"\b(smooth|smoother|softer|rounder)\b", t):
        ops.append({"op": "smooth", "target": target, "iterations": 6})
    rules = [(r"\b(bigger|larger|enlarge)\b", [1.25, 1.25, 1.25]), (r"\b(smaller|shrink)\b", [0.8, 0.8, 0.8]), (r"\b(taller|longer|higher)\b", [1, 1, 1.25]),
             (r"\b(shorter)\b", [1, 1, 0.8]), (r"\b(wider|thicker|fatter|broader)\b", [1.25, 1.25, 1]), (r"\b(narrower|thinner|slimmer|skinnier)\b", [0.8, 0.8, 1])]
    for rx, f in rules:
        if re.search(rx, t):
            ops.append({"op": "scale", "target": target, "f": f})
    mv = re.search(r"\b(up|down|left|right|forward|back)\b", t)
    if mv and re.search(r"\bmove|lift|lower|raise|shift|drop\b", t):
        pct = float(re.search(r"(\d+(?:\.\d+)?)\s*%", t).group(1)) if re.search(r"(\d+(?:\.\d+)?)\s*%", t) else 10.0
        ops.append({"op": "move", "target": target, "dir": mv.group(1), "pct": min(100.0, pct)})
    if not ops:
        raise BadParams("I could not map that to an edit. Try: bigger, smaller, taller, shorter, wider, thinner, smoother, move the <part> up 10%, make the <part> red. Parts: " + ", ".join(names))
    return ops


def apply_ops(state: list[dict], raw: dict[str, G.Mesh], ops: list[dict]) -> list[dict]:
    st = [dict(s, sxyz=list(s["sxyz"]), offset=list(s["offset"])) for s in state]
    names = [s["name"] for s in st]
    allv = np.vstack([raw[n].v for n in names])
    lo, hi = allv.min(axis=0), allv.max(axis=0)
    cglob = (lo + hi) / 2
    ext = hi - lo
    dirs = {"up": (0, 0, 1), "down": (0, 0, -1), "left": (-1, 0, 0), "right": (1, 0, 0), "forward": (0, 1, 0), "back": (0, -1, 0)}
    for op in ops:
        tgt = [s for s in st if op.get("target") in (None, s["name"])]
        if op["op"] == "colour":
            for s in tgt:
                s["color"] = op["hex"]
        elif op["op"] == "smooth":
            for s in tgt:
                s["smooth"] = min(30, int(s["smooth"]) + int(op.get("iterations", 6)))
        elif op["op"] == "scale":
            f = np.asarray(op["f"], float)
            for s in tgt:
                if op.get("target") is None:                        # whole model: scale about the global centre, keeping the parts' spacing
                    cp = raw[s["name"]].v.mean(axis=0)
                    s["offset"] = list(np.asarray(s["offset"]) + (cp - cglob) * (f - 1))
                s["sxyz"] = list(np.asarray(s["sxyz"]) * f)
        elif op["op"] == "move":
            dv = np.asarray(dirs[op["dir"]], float)
            span = ext[2] if op["dir"] in ("up", "down") else ext[0] if op["dir"] in ("left", "right") else ext[1]
            for s in tgt:
                s["offset"] = list(np.asarray(s["offset"]) + dv * (op["pct"] / 100.0) * span)
    return st


# ------------------------------------------------------------------------------------------------------------ realisation and QA
UNION_CELLS_MIN, UNION_CELLS_MAX = 160, 224


def union_cells(p: dict, raw: G.Mesh) -> int:
    """Grid cells along the largest extent so that a voxel is at most half the wall thickness (a thinner voxel than the wall
    keeps surface-net artefacts out of the measured walls). Clamped to a range that stays within the time budget."""
    z = float(raw.extent()[2]) or 1.0
    mm_per_unit = (p["height_mm"] / z) if p["height_mm"] else 1000.0
    extent_mm = float(raw.extent().max()) * mm_per_unit
    n = int(math.ceil(extent_mm / (p["wall_mm"] / 2.0)))
    return int(min(UNION_CELLS_MAX, max(UNION_CELLS_MIN, n)))


def realise(meshes: list[G.Mesh], p: dict, seed: int, budget: int | None = None, hole_edges: int = 64, union_ok: bool = False) -> dict:
    """Assembles, repairs, decimates and bakes. In print mode, closed parts that do not already form one piece are merged by a voxel union
    (union_ok says the parts are closed, which is true for the built-in engine and false for uploaded fragments)."""
    budget = budget or p["budget"]
    raw = assemble(meshes)
    high, rep_high = R.repair(raw, max_hole_edges=hole_edges, passes=4)
    rep_high["union"] = False
    if p["print"] and union_ok and len(meshes) > 1 and rep_high["after"]["components"] > 1:
        cells = union_cells(p, raw)
        for n_try in (cells, UNION_CELLS_MAX):
            unified = V.union(meshes, n=n_try, seed=seed)
            colours = V.transfer_colours(raw, unified)
            if colours is not None:
                unified.colors = colours
            merged, rep_merged = R.repair(unified, max_hole_edges=hole_edges, passes=4)
            if rep_merged["after"]["watertight"] and rep_merged["after"]["components"] < rep_high["after"]["components"]:
                high, rep_high = merged, rep_merged
                rep_high["union"] = True
                rep_high["union_cells"] = n_try
                break
    low0 = R.decimate(high, int(budget * 0.95)) if len(high.f) > budget else high       # aim under the budget: repair can add a few faces
    low, rep_low = R.repair(low0, max_hole_edges=hole_edges, passes=3)
    low_uv, uvm = U.unwrap(low, 50.0, p["texture"])
    maps, binfo = B.bake_maps(low_uv, high, p["texture"], MATERIALS[p["material"]], pad_px=4, seed=seed)
    return {"high": high, "low": low, "low_uv": low_uv, "maps": maps, "bake": binfo, "uv": uvm, "rep_high": rep_high, "rep_low": rep_low}


def evaluate(real: dict, p: dict, reference: np.ndarray | None) -> dict:
    low, high = real["low"], real["high"]
    lt, ht = real["rep_low"]["after"], real["rep_high"]["after"]
    uvm = real["uv"]
    checks = {}

    def add(name, value, passed, score, required=True):
        checks[name] = {"value": value, "pass": bool(passed), "score": round(float(max(0.0, min(1.0, score))), 4), "required": required}

    add("watertight", lt["watertight"], lt["watertight"], 1.0 if lt["watertight"] else 0.0)
    add("volume_positive", round(low.volume(), 6), low.volume() > 0, 1.0 if low.volume() > 0 else 0.0)
    add("budget", len(low.f), len(low.f) <= p["budget"], min(1.0, p["budget"] / max(1, len(low.f))))
    ok_uv = uvm["uv_in_unit_square"] and uvm["overlap_fraction"] <= 0.02
    add("uv_overlap", uvm["overlap_fraction"], ok_uv, 1 - uvm["overlap_fraction"] / 0.05)
    add("texel_density", uvm["texel_density_cv"], uvm["texel_density_cv"] <= 0.35, 1 - uvm["texel_density_cv"] / 0.5)
    cov = real["bake"]["coverage"]
    add("pbr_maps", sorted(real["maps"]), len(real["maps"]) == 5 and cov >= 0.05, min(1.0, cov / 0.3))
    if reference is not None:
        cand = normalize_mask(U.silhouette(U.to_y_up(low), "front", 256), 256)
        iou = U.iou(cand, reference)
        add("silhouette_iou", round(iou, 4), iou >= 0.80, iou)
        real["iou"] = iou
    else:
        checks["silhouette_iou"] = {"value": None, "pass": None, "score": None, "required": False, "note": "no reference picture: not measured"}
    if p["print"]:
        comps = ht["components"]
        add("print_single_piece", comps, comps == 1, 1.0 if comps == 1 else 1 / comps)
        mm = real.get("print_scale", 1000.0)
        wall = min_wall_mm(G.Mesh(high.v * mm, high.f, None, None, high.name), 300)
        add("print_wall_mm", round(wall, 3), wall >= p["wall_mm"], wall / max(1e-9, p["wall_mm"]))
        ext = high.extent() * mm
        fits = bool(np.all(ext <= np.array(BUILD_MM) + 1e-6))
        add("print_fits_build_volume", [round(float(x), 1) for x in ext], fits, 1.0 if fits else 0.0)
    required = [k for k, c in checks.items() if c["required"] and c["pass"] is not None]
    passes = all(checks[k]["pass"] for k in required)
    scores = [c["score"] for c in checks.values() if c["score"] is not None]
    return {"score": round(float(np.mean(scores)), 4), "checks": checks, "passes": passes, "failed": [k for k in required if not checks[k]["pass"]]}


def _pack(prefix: str, m: G.Mesh | None, out: dict) -> None:
    if m is None:
        return
    out[prefix + "v"] = m.v
    out[prefix + "f"] = m.f
    if m.colors is not None:
        out[prefix + "c"] = m.colors
    if m.uv is not None:
        out[prefix + "uv"] = m.uv


def _unpack(prefix: str, d) -> G.Mesh | None:
    if prefix + "v" not in d.files:
        return None
    c = d[prefix + "c"] if prefix + "c" in d.files else None
    uv = d[prefix + "uv"] if prefix + "uv" in d.files else None
    return G.Mesh(d[prefix + "v"], d[prefix + "f"], c, uv, "model")


def save_candidate(path: str, real: dict, ev: dict, extra: dict) -> None:
    out = {}
    _pack("h_", real["high"], out)
    _pack("l_", real["low"], out)
    _pack("u_", real["low_uv"], out)
    for k, v in real["maps"].items():
        out["m_" + k] = v
    out["meta"] = np.frombuffer(json.dumps({"ev": ev, "extra": extra, "bake": real["bake"], "uv": real["uv"], "rep_high": real["rep_high"], "rep_low": real["rep_low"]}, default=str).encode(), np.uint8)
    np.savez_compressed(path, **out)


def load_candidate(path: str) -> dict:
    d = np.load(path, allow_pickle=False)
    meta = json.loads(bytes(d["meta"]).decode())
    maps = {k: d["m_" + k] for k in ("albedo", "normal", "roughness", "metallic", "ao") if "m_" + k in d.files}
    return {"high": _unpack("h_", d), "low": _unpack("l_", d), "low_uv": _unpack("u_", d), "maps": maps, **meta}


# ------------------------------------------------------------------------------------------------------------ forges
class ProceduralForge:
    name = "procedural-blockout"
    model_id = None

    def parts(self, p: dict, dims: dict, seed: int, subject: str) -> list[Part]:
        return procedural_parts(subject, dims, seed)


class CommandForge:
    """Runs ZEROS_WORKER_3D_CMD with {prompt}, {image} (path or empty), {seed} and {out} (a .obj, .ply or .glb path). The output mesh is loaded and used as one part."""

    def __init__(self, template: str, model_id: str | None, registry, env: dict | None = None):
        C.ensure_allowed(model_id, registry, env)
        self.template, self.model_id = template, model_id
        self.name = f"command:{model_id or 'unlabelled'}"

    def mesh(self, prompt: str, image: str | None, seed: int, workdir: str) -> G.Mesh:
        out = os.path.join(workdir, f"command-{seed}.obj")
        C.run(self.template, {"prompt": prompt, "image": image or "", "seed": str(seed), "out": out}, 3600.0, workdir)
        if not os.path.exists(out) or os.path.getsize(out) < 20:
            raise C.BackendError("the command ran but wrote no mesh to the output path")
        return G.load(out)


# ------------------------------------------------------------------------------------------------------------ exports
def _mtl(path: str, tex: dict[str, str]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Zeros worker: PBR maps. map_Kd = albedo, map_Bump = tangent-space normal.\n")
        f.write("newmtl material0\nKa 1 1 1\nKd 1 1 1\nKs 0.04 0.04 0.04\n")
        f.write(f"map_Kd {tex['albedo']}\nmap_Bump {tex['normal']}\n")
        f.write(f"# roughness {tex['roughness']}\n# metallic {tex['metallic']}\n# ambient occlusion {tex['ao']}\n")


def export_all(ctx, workdir: str, real: dict, p: dict, brief: dict, ev: dict, models: list[str], backend: str, state: dict | None) -> dict:
    prov = provenance.manifest(ctx.id, "model3d", backend, models, {"prompt": p["prompt"], "subject": p["subject"], "seed": p.get("seed")})
    low = real["low"]
    low.name = "model"
    lu = real["low_uv"]
    lu.name = "model"
    glb = os.path.join(workdir, "model.glb")
    G.write_glb(glb, lu, real["maps"], prov)
    texnames = {"albedo": "albedo.png", "normal": "normal.png", "roughness": "roughness.png", "metallic": "metallic.png", "ao": "ao.png"}
    tdir = os.path.join(workdir, "obj")
    os.makedirs(tdir, exist_ok=True)
    for k, fn in texnames.items():
        cv2.imwrite(os.path.join(tdir, fn), cv2.cvtColor(real["maps"][k], cv2.COLOR_RGB2BGR) if real["maps"][k].ndim == 3 else real["maps"][k])
    _mtl(os.path.join(tdir, "model.mtl"), texnames)
    G.write_obj(os.path.join(tdir, "model.obj"), lu, mtl="model.mtl")
    objzip = os.path.join(workdir, "model-obj.zip")
    with zipfile.ZipFile(objzip, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in ["model.obj", "model.mtl", *texnames.values()]:
            z.write(os.path.join(tdir, fn), fn)
    usdz = os.path.join(workdir, "model.usdz")
    G.write_usdz(usdz, lu, real["maps"])
    meta = {"prompt": p["prompt"], "subject": p["subject"], "seed": p.get("seed"), "models": models, "backend": backend, "critic": ev, "bake": real["bake"], "uv": real["uv"]}
    assets = {}
    assets["glb"] = ctx.asset(glb, "model", "model/gltf-binary", meta)["id"]
    assets["obj"] = ctx.asset(objzip, "model", "application/zip", meta)["id"]
    assets["usdz"] = ctx.asset(usdz, "model", "model/vnd.usdz+zip", meta)["id"]
    mm = real.get("print_scale", 1000.0)
    if p["print"]:
        hm = G.Mesh(real["high"].v * mm, real["high"].f, None, None, "model")
        stl = os.path.join(workdir, "model-print.stl")
        G.write_stl(stl, hm)
        tmf = os.path.join(workdir, "model-print.3mf")
        G.write_3mf(tmf, hm, "millimeter", {"Title": p["subject"], "Description": "AI-generated by Zeros worker", "Designer": "Zeros"})
        assets["stl"] = ctx.asset(stl, "model", "model/stl", {**meta, "units": "mm"})["id"]
        assets["3mf"] = ctx.asset(tmf, "model", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", {**meta, "units": "mm"})["id"]
    yup = U.to_y_up(low)
    sheet = os.path.join(workdir, "qa-views.png")
    views = U.six_views(yup, 256)
    U.contact_sheet(views, sheet)
    assets["qa_views"] = ctx.asset(sheet, "qa", "image/png", meta)["id"]
    tt = os.path.join(workdir, "qa-turntable.mp4")
    U.turntable(yup, tt, frames=24, size=256, fps=12)
    assets["qa_turntable"] = ctx.asset(tt, "qa", "video/mp4", {**meta, "note": "AI-generated turntable"})["id"]
    report = {"status": "final" if ev["passes"] else "draft", "failed_checks": ev["failed"], "critic": ev, "brief": brief, "bake": real["bake"], "uv": real["uv"],
              "repair_high": real["rep_high"]["after"], "repair_low": real["rep_low"]["after"], "triangles": int(len(low.f)), "vertices": int(len(lu.v)),
              "bounds_units": {"min": low.bounds()[0].round(5).tolist(), "max": low.bounds()[1].round(5).tolist()}, "provenance": prov,
              "lods": [{"faces": int(len(low.f))}], "state": state}
    rp = os.path.join(workdir, "model-report.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    assets["report"] = ctx.asset(rp, "report", "application/json", meta)["id"]
    return {"assets": assets, "report": {k: v for k, v in report.items() if k != "state"}}


# ------------------------------------------------------------------------------------------------------------ runners
def _candidate(ctx, p: dict, brief: dict, forge, seed: int, reference, rnd: int, parts_src) -> dict:
    if isinstance(forge, CommandForge):
        img = ctx.extras["resolve_upload"](p["image_upload_id"]) if p["image_upload_id"] else None
        meshes = [forge.mesh(p["prompt"], img, seed, ctx.workdir)]
        names = ["model"]
        backend, models = forge.name, ([forge.model_id] if forge.model_id else [])
    else:
        meshes, names = parts_src(seed)
        backend, models = "procedural-blockout", []
    budget = max(500, int(p["budget"] * (0.85 ** rnd))) if rnd else p["budget"]
    hole = 64 if rnd == 0 else 128
    real = realise(meshes, p, seed, budget=budget, hole_edges=hole, union_ok=not isinstance(forge, CommandForge) and not p["mesh_upload_id"])
    if p["print"]:
        real["print_scale"] = _print_scale(real["high"], p)
    ev = evaluate(real, p, reference)
    path = os.path.join(ctx.workdir, f"cand-{seed}.npz")
    save_candidate(path, real, ev, {"seed": seed, "backend": backend, "models": models, "budget": budget})
    return {"path": path, "seed": seed, "score": ev["score"], "passes": ev["passes"], "failed": ev["failed"], "backend": backend, "models": models, "budget": budget, "names": names}


def _print_scale(high: G.Mesh, p: dict) -> float:
    """Millimetres per model unit: the height the user asked for, else the model's own height in millimetres (metres to millimetres)."""
    z = float(high.extent()[2]) or 1.0
    if p["height_mm"]:
        return p["height_mm"] / z
    return 1000.0


def _raw_parts(p: dict, dims: dict, seed: int, upload_path: str | None, subject: str, colour: str | None) -> tuple[list[Part], list[str]]:
    if upload_path:
        parts = segment_upload(upload_path)
        return parts, [pt.name for pt in parts]
    parts = ProceduralForge().parts(p, dims, seed, subject)
    return parts, [pt.name for pt in parts]


async def model3d_runner(ctx, raw: dict) -> dict:
    p = parse_params(raw)
    ex = ctx.extras
    env = ex.get("env", {})
    registry = ex.get("registry")
    upload_path = ex["resolve_upload"](p["mesh_upload_id"]) if p["mesh_upload_id"] else None
    dims = dict(p["dims"])
    if p["scale"] != 1.0:
        dims = {k: v * p["scale"] for k, v in dims.items()} if dims else {k: v * p["scale"] for k, v in DEFAULT_DIMS.get(p["subject"], {}).items()}
    colour = p["colour"]
    ctx.emit("Understanding", 3, f'{p["subject"]} for {p["use_case"]} ({p["budget"]} triangles, {p["texture"]} px maps)')
    brief = await ctx.step("brief", lambda: make_brief(p, dims, colour), blocking=True)
    for issue in brief["critique"]["issues"]:
        ctx.emit("Planning", 12, "plan check: " + issue)
    if brief["critique"]["revised_height_mm"]:
        p["height_mm"] = brief["critique"]["revised_height_mm"]
    ctx.emit("Planning", 15, f'modeling brief: {brief["silhouette"]}')
    reference = None
    if p["image_upload_id"]:
        reference = await asyncio.to_thread(reference_mask, ex["resolve_upload"](p["image_upload_id"]))
    use_cmd = bool(ex.get("forge3d") is not None)
    forge = ex.get("forge3d") or ProceduralForge()
    if isinstance(forge, ProceduralForge) and upload_path is None and p["subject"] == "upload":
        raise BadParams("no mesh upload was found")

    def parts_src(seed: int) -> tuple[list[G.Mesh], list[str]]:
        parts, names = _raw_parts(p, dims, seed, upload_path, p["subject"], colour)
        st = initial_state(names, colour)
        return [effective(pt.mesh, s, MATERIALS[p["material"]]["albedo"]) for pt, s in zip(parts, st)], names

    rounds = 3
    best = None
    history = []
    stop = False
    for r in range(rounds):
        n_cand = 1 if upload_path and not use_cmd else p["candidates"]
        for c in range(n_cand):
            seed = p["seed"] + 101 * r + 17 * c
            name = f"cand-{r}-{c}"
            ctx.emit("Generating", 20 + 40 * (r * n_cand + c) / max(1, rounds * n_cand), f"round {r + 1}, candidate {c + 1} (seed {seed})")
            res = await ctx.step(name, functools.partial(_candidate, ctx, p, brief, forge, seed, reference, r, parts_src), blocking=True)
            history.append({"round": r + 1, "seed": seed, "score": res["score"], "passes": res["passes"], "failed": res["failed"]})
            if best is None or (res["passes"], res["score"]) > (best["passes"], best["score"]):
                best = res
            if res["passes"]:
                stop = True
                break
        ctx.emit("Checking", 65 + 5 * r, f"round {r + 1}: best score {best['score']}" + ("" if best["passes"] else f" (not passing: {'; '.join(best['failed'])})"))
        if stop:
            break

    def finish() -> dict:
        real = load_candidate(best["path"])
        return real

    real_d = await asyncio.to_thread(finish)
    real = {"high": real_d["high"], "low": real_d["low"], "low_uv": real_d["low_uv"], "maps": real_d["maps"], "bake": real_d["bake"], "uv": real_d["uv"],
            "rep_high": real_d["rep_high"], "rep_low": real_d["rep_low"], "print_scale": _print_scale(real_d["high"], p) if p["print"] else 1000.0}
    ev = real_d["ev"]
    ctx.emit("Polishing", 85, "exporting " + ("GLB, OBJ, USDZ, STL and 3MF" if p["print"] else "GLB, OBJ and USDZ") + " with QA renders")
    names = best["names"]
    if upload_path:
        brief["parts"] = [{"name": n} for n in names]
    state = {"source": "upload" if upload_path else ("command" if use_cmd else "procedural"), "subject": p["subject"], "dims": dims, "seed": best["seed"], "material": p["material"],
             "budget": p["budget"], "texture": p["texture"], "print": p["print"], "height_mm": p["height_mm"], "wall_mm": p["wall_mm"], "upload_id": p["mesh_upload_id"],
             "colour": colour, "names": names, "parts_state": initial_state(names, colour)}
    models = best["models"]
    out = await ctx.step("export", lambda: export_all(ctx, ctx.workdir, real, p, brief, ev, models, best["backend"], state), blocking=True)
    return {"status": "final" if ev["passes"] else "draft", "failed_checks": ev["failed"], "assets": out["assets"], "critic": ev, "history": history, "chosen_seed": best["seed"],
            "backend": best["backend"], "brief": brief, "state": state, "triangles": out["report"]["triangles"], "notes": brief["risks"] + brief["critique"]["issues"]}


async def model3d_edit_runner(ctx, raw: dict) -> dict:
    st_in = raw.get("state")
    if not isinstance(st_in, dict):
        raise BadParams("state (from a 3D job result) is required")
    if st_in.get("source") == "command":
        raise BadParams("edits need the built-in engine or an uploaded mesh: a command backend does not expose parts")
    ex = ctx.extras
    p = {"prompt": "", "subject": st_in["subject"], "use_case": "product", "print": st_in["print"], "height_mm": st_in["height_mm"], "wall_mm": st_in["wall_mm"],
         "material": st_in["material"], "budget": st_in["budget"], "texture": st_in["texture"], "candidates": 1, "seed": st_in["seed"], "scale": 1.0, "dims": {},
         "colour": st_in.get("colour"), "mesh_upload_id": st_in.get("upload_id"), "image_upload_id": None}
    upload_path = ex["resolve_upload"](st_in["upload_id"]) if st_in.get("upload_id") else None
    parts, names = _raw_parts(p, st_in.get("dims", {}), st_in["seed"], upload_path, st_in["subject"], st_in.get("colour"))
    raw_by = {pt.name: pt.mesh for pt in parts}
    before_state = st_in["parts_state"]
    ops = parse_edit(raw.get("instruction", ""), [s["name"] for s in before_state])
    after_state = apply_ops(before_state, raw_by, ops)
    ctx.emit("Generating", 30, f"applying {len(ops)} edit(s) to {len(names)} part(s)")
    mat_rgb = MATERIALS[p["material"]]["albedo"]
    before_eff = {s["name"]: effective(raw_by[s["name"]], s, mat_rgb) for s in before_state}
    after_eff = {s["name"]: effective(raw_by[s["name"]], s, mat_rgb) for s in after_state}
    unchanged = [s["name"] for s, t in zip(before_state, after_state) if s == t]
    identical = all(np.array_equal(before_eff[n].v, after_eff[n].v) and np.array_equal(before_eff[n].colors, after_eff[n].colors) for n in unchanged)
    meshes = [after_eff[s["name"]] for s in after_state]
    real = realise(meshes, p, st_in["seed"], union_ok=st_in.get("source") == "procedural")
    if p["print"]:
        real["print_scale"] = _print_scale(real["high"], p)
    ev = evaluate(real, p, None)
    brief = {"subject": st_in["subject"], "edit": {"instruction": raw.get("instruction"), "ops": ops}, "parts": [{"name": s["name"]} for s in after_state], "risks": [],
             "critique": {"issues": [], "revised_height_mm": None}, "units": "metres"}
    state = {**st_in, "parts_state": after_state}
    out = await ctx.step("export", lambda: export_all(ctx, ctx.workdir, real, p, brief, ev, [], "procedural-blockout" if not upload_path else "upload", state), blocking=True)
    return {"status": "final" if ev["passes"] else "draft", "failed_checks": ev["failed"], "assets": out["assets"], "critic": ev,
            "edit": {"ops": ops, "unchanged_parts": unchanged, "unchanged_geometry_identical": identical}, "state": state, "triangles": out["report"]["triangles"]}
