"""UV unwrapping and software rendering (spec 4.4 steps 7 and 8).

unwrap(): charts are grown over faces whose normals stay within a cone, each chart is projected on its best-fit plane and the charts are shelf-packed with one shared
scale, so texel density is uniform up to projection stretch. The metrics (texel-density spread, stretch, overlap, coverage) are returned with every unwrap and are
what the quality gate checks. render(): an orthographic painter's-algorithm renderer with OpenCV drawing, used for the six fixed QA views, silhouettes and turntables.
"""
from __future__ import annotations

import math
import subprocess

import cv2
import numpy as np

from .mesh import Mesh
from .repair import face_adjacency


# ---------------------------------------------------------------------------------------------------------- unwrap
def _charts(m: Mesh, angle_deg: float, max_faces: int | None) -> np.ndarray:
    nf = len(m.f)
    fn, areas = m.face_normals(), m.face_areas()
    pair, _ = face_adjacency(m)
    adj: list[list[int]] = [[] for _ in range(nf)]
    for a, b in pair:
        adj[a].append(int(b)); adj[b].append(int(a))
    cos_t = math.cos(math.radians(angle_deg))
    chart = -np.ones(nf, np.int64)
    cid = 0
    for seed in np.argsort(-areas):
        if chart[seed] >= 0:
            continue
        chart[seed] = cid
        nsum, count, stack = fn[seed] * areas[seed], 1, [int(seed)]
        while stack:
            f = stack.pop()
            for g in adj[f]:
                if chart[g] >= 0 or (max_faces and count >= max_faces):
                    continue
                mean = nsum / (np.linalg.norm(nsum) + 1e-300)
                if float(fn[g] @ mean) >= cos_t:
                    chart[g] = cid
                    nsum = nsum + fn[g] * areas[g]
                    count += 1
                    stack.append(g)
        cid += 1
    return chart


def _shelf(sizes: np.ndarray, pad: float) -> tuple[np.ndarray, float, float]:
    """Shelf packing of (w, h) boxes (already scaled); returns lower-left positions, total height and max width used."""
    order = np.argsort(-sizes[:, 1])
    pos = np.zeros((len(sizes), 2))
    x = y = shelf_h = 0.0
    width_cap = 1.0
    for i in order:
        w, h = sizes[i] + 2 * pad
        if x + w > width_cap and x > 0:
            x, y, shelf_h = 0.0, y + shelf_h, 0.0
        pos[i] = (x + pad, y + pad)
        x += w
        shelf_h = max(shelf_h, h)
    return pos, y + shelf_h, width_cap


def unwrap(m: Mesh, angle_deg: float = 50.0, res: int = 1024, padding_px: int = 6, max_chart_faces: int | None = None) -> tuple[Mesh, dict]:
    """Returns a mesh whose vertices are split along chart seams and carry UVs in [0, 1], plus the unwrap report."""
    nf = len(m.f)
    chart = _charts(m, angle_deg, max_chart_faces)
    nch = int(chart.max()) + 1
    fn, areas = m.face_normals(), m.face_areas()
    new_v, new_f, new_c, loc2d, boxes = [], np.zeros((nf, 3), np.int64), [], [], []
    base = 0
    for c in range(nch):
        faces = np.where(chart == c)[0]
        n = (fn[faces] * areas[faces, None]).sum(axis=0)
        n = n / (np.linalg.norm(n) + 1e-300)
        ref = np.array([0, 1.0, 0]) if abs(n[1]) < 0.9 else np.array([1.0, 0, 0])
        e1 = np.cross(n, ref); e1 /= np.linalg.norm(e1)
        e2 = np.cross(n, e1)
        used, inv = np.unique(m.f[faces].reshape(-1), return_inverse=True)
        P = m.v[used]
        Q = np.stack([P @ e1, P @ e2], axis=1)
        if len(Q) >= 3:                                         # rotate the chart to its principal axes so its bounding box is tight
            ctr = Q.mean(axis=0)
            _, _, vt = np.linalg.svd(Q - ctr, full_matrices=False)
            Q = (Q - ctr) @ vt.T
        Q = Q - Q.min(axis=0)
        boxes.append(Q.max(axis=0) + 1e-12)
        loc2d.append(Q)
        new_v.append(P)
        new_f[faces] = inv.reshape(-1, 3) + base
        new_c.append(None if m.colors is None else m.colors[used])
        base += len(used)
    sizes = np.array(boxes)
    pad = padding_px / res
    lo, hi = 1e-9, 1e3
    for _ in range(60):                                         # largest shared scale that still fits the unit square
        s = (lo * hi) ** 0.5
        pos, h, _w = _shelf(sizes * s, pad)
        fits = h <= 1.0 and float(np.max(pos[:, 0] + sizes[:, 0] * s + pad)) <= 1.0 + 1e-9
        lo, hi = (s, hi) if fits else (lo, s)
    s = lo
    pos, h, _ = _shelf(sizes * s, pad)
    uv = np.vstack([Q * s + pos[i] for i, Q in enumerate(loc2d)])
    out = Mesh(np.vstack(new_v), new_f, None if m.colors is None else np.vstack(new_c), uv, m.name, dict(m.meta))
    return out, unwrap_metrics(out, res, chart, padding_px)


def unwrap_metrics(m: Mesh, res: int, chart: np.ndarray | None = None, padding_px: int = 0) -> dict:
    a3 = m.face_areas()
    t = m.uv[m.f]
    a2 = 0.5 * np.abs((t[:, 1, 0] - t[:, 0, 0]) * (t[:, 2, 1] - t[:, 0, 1]) - (t[:, 2, 0] - t[:, 0, 0]) * (t[:, 1, 1] - t[:, 0, 1]))
    ok = a3 > 1e-18
    density = np.sqrt(a2[ok] * res * res / a3[ok])               # texels per world unit
    med = float(np.median(density)) or 1.0
    # overlap between CHARTS: charts are the vertex-connected face groups; each chart is rasterised as one mask and a texel claimed by two charts is an overlap
    # (triangles of one chart share edges, so counting per triangle would flag every shared edge)
    from scipy import sparse
    from scipy.sparse import csgraph
    nv = len(m.v)
    g = sparse.coo_matrix((np.ones(len(m.f) * 2), (np.concatenate([m.f[:, 0], m.f[:, 1]]), np.concatenate([m.f[:, 1], m.f[:, 2]]))), shape=(nv, nv))
    _, vlab = csgraph.connected_components(g, directed=False)
    flab = vlab[m.f[:, 0]]
    size = 512
    acc = np.zeros((size, size), np.int16)
    for c in np.unique(flab):
        mask = np.zeros((size, size), np.uint8)
        for tri in t[flab == c]:
            cv2.fillConvexPoly(mask, np.round(tri * (size - 1) * 16).astype(np.int32), 1, shift=4)
        acc += mask
    covered = int((acc > 0).sum())
    over = int((acc > 1).sum())
    return {"charts": int(len(np.unique(flab))), "faces": int(len(m.f)), "uv_in_unit_square": bool(m.uv.min() >= -1e-9 and m.uv.max() <= 1 + 1e-9),
            "texel_density_mean": round(float(density.mean()), 2), "texel_density_cv": round(float(density.std() / (density.mean() + 1e-12)), 4), "stretch_p95": round(float(np.percentile(density / med, 95)), 3),
            "stretch_p05": round(float(np.percentile(density / med, 5)), 3), "coverage": round(covered / (size * size), 4), "overlap_fraction": round(over / max(1, covered), 5), "padding_px": padding_px}


# ---------------------------------------------------------------------------------------------------------- rendering
VIEWS = {"front": ((0, 0, 1), (0, 1, 0)), "back": ((0, 0, -1), (0, 1, 0)), "left": ((-1, 0, 0), (0, 1, 0)), "right": ((1, 0, 0), (0, 1, 0)), "top": ((0, 1, 0), (0, 0, -1)),
         "bottom": ((0, -1, 0), (0, 0, 1)), "three_quarter": ((1, 0.55, 1), (0, 1, 0))}


def to_y_up(m: Mesh) -> Mesh:
    """Z-up to Y-up (the glTF and render convention): (x, y, z) -> (x, z, -y)."""
    out = m.copy()
    out.v = np.stack([m.v[:, 0], m.v[:, 2], -m.v[:, 1]], axis=1)
    return out


def _basis(eye_dir, up):
    e = np.asarray(eye_dir, float); e /= np.linalg.norm(e)
    fwd = -e
    right = np.cross(fwd, np.asarray(up, float)); right /= np.linalg.norm(right)
    tu = np.cross(right, fwd)
    return e, right, tu


def project(m: Mesh, view: str | tuple, size: int = 256, margin: float = 0.9, center=None, radius=None):
    eye, up = VIEWS[view] if isinstance(view, str) else view
    e, r, u = _basis(eye, up)
    c = m.v.mean(axis=0) if center is None else center
    rad = float(np.max(np.linalg.norm(m.v - c, axis=1))) if radius is None else radius
    s = size * 0.5 * margin / max(rad, 1e-12)
    p = m.v - c
    xy = np.stack([size / 2 + (p @ r) * s, size / 2 - (p @ u) * s], axis=1)
    return xy, p @ e, e


def silhouette(m: Mesh, view: str | tuple, size: int = 256, **kw) -> np.ndarray:
    xy, _, _ = project(m, view, size, **kw)
    pts = np.round(xy[m.f] * 16).astype(np.int32)
    img = np.zeros((size, size), np.uint8)
    cv2.fillPoly(img, list(pts), 255, shift=4)
    return img > 0


def iou(a: np.ndarray, b: np.ndarray) -> float:
    u = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / u) if u else 1.0


def render(m: Mesh, view: str | tuple, size: int = 256, light=(0.45, 0.7, 0.55), bg=(24, 24, 28), max_faces: int = 40000, **kw) -> np.ndarray:
    """Flat-shaded orthographic render (RGB uint8) by the painter's algorithm: far triangles first, back faces skipped."""
    if len(m.f) > max_faces:
        from .repair import decimate
        m = decimate(m, max_faces)
    xy, depth, e = project(m, view, size, **kw)
    fn = m.face_normals()
    L = np.asarray(light, float); L /= np.linalg.norm(L)
    lam = np.clip(fn @ L, 0, 1) * 0.75 + 0.25
    front = (fn @ e) > -0.02
    d = depth[m.f].mean(axis=1)
    order = np.argsort(d)                                       # smaller depth = farther from the camera
    base = np.array([190, 190, 200], float)
    if m.colors is not None:
        base = m.colors[m.f].mean(axis=1)
    img = np.empty((size, size, 3), np.uint8)
    img[:] = bg
    pts = np.round(xy[m.f] * 16).astype(np.int32)
    col = np.clip((base if base.ndim == 2 else np.tile(base, (len(m.f), 1))) * lam[:, None], 0, 255).astype(np.uint8)
    for i in order:
        if front[i]:
            cv2.fillConvexPoly(img, pts[i], tuple(int(x) for x in col[i]), lineType=cv2.LINE_8, shift=4)
    return img


def turntable(m: Mesh, path: str, frames: int = 36, size: int = 320, fps: int = 24) -> None:
    """An MP4 turntable (H.264) of the mesh rotating about the vertical axis; the mesh is Y-up."""
    c = m.v.mean(axis=0)
    rad = float(np.max(np.linalg.norm(m.v - c, axis=1)))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size}x{size}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(frames):
        a = 2 * math.pi * k / frames
        eye = (math.sin(a), 0.35, math.cos(a))
        proc.stdin.write(render(m, (eye, (0, 1, 0)), size, center=c, radius=rad).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed to encode the turntable")


def six_views(m: Mesh, size: int = 256) -> dict[str, np.ndarray]:
    c = m.v.mean(axis=0)
    rad = float(np.max(np.linalg.norm(m.v - c, axis=1)))
    return {v: render(m, v, size, center=c, radius=rad) for v in ("front", "back", "left", "right", "top", "three_quarter")}


def contact_sheet(imgs: dict[str, np.ndarray], path: str) -> None:
    names = list(imgs)
    cols = 3
    rows = (len(names) + cols - 1) // cols
    h, w = next(iter(imgs.values())).shape[:2]
    sheet = np.full((rows * (h + 18), cols * w, 3), 24, np.uint8)
    for k, n in enumerate(names):
        r, c = divmod(k, cols)
        sheet[r * (h + 18) + 18:(r + 1) * (h + 18), c * w:(c + 1) * w] = imgs[n]
        cv2.putText(sheet, n, (c * w + 6, r * (h + 18) + 13), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 230), 1, cv2.LINE_AA)
    cv2.imwrite(path, cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR))
