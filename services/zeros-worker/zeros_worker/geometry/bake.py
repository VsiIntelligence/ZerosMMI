"""Texture baking for the 3D pipeline (spec 4.4 step 7): albedo, tangent-space normal, roughness, metallic and ambient occlusion in UV space, with seam padding.

How each map is made, stated plainly because the spec asks for honesty about what is measured:
  normal      nearest-face normal transfer: for every texel the surface point on the low-poly mesh is matched to the nearest face centroid of the
              high-poly mesh, and that face's normal is written in the low-poly tangent frame (derived from the UV derivatives). This is an APPROXIMATE
              bake (no ray casting), exact on flat regions and close on smooth ones.
  albedo      per-vertex colours when the mesh has them, else the material colour with a low-frequency procedural variation.
  rough/metal constant per material (a real per-texel map would need a painted or reference source).
  ao          approximate: a per-vertex occlusion estimate from neighbours that rise above the surface, interpolated over the texels.
  padding     each chart is dilated into the gutter so mip-mapping does not show seams.
"""
from __future__ import annotations

import cv2
import numpy as np
from scipy.spatial import cKDTree

from .mesh import Mesh


def raster_ids(uv: np.ndarray, faces: np.ndarray, size: int) -> np.ndarray:
    """Face index + 1 for every texel covered by a UV triangle (0 = empty). Pixel x = u * (size - 1), pixel y = (1 - v) * (size - 1)."""
    ids = np.zeros((size, size), np.int32)
    s = size - 1
    for i, tri in enumerate(uv[faces]):
        pts = np.round(np.stack([tri[:, 0] * s, (1.0 - tri[:, 1]) * s], axis=1)).astype(np.int32)
        cv2.fillConvexPoly(ids, pts, i + 1)
    return ids


def tangent_frames(m: Mesh) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-face tangent T, bitangent B and normal N (unit), from the UV derivatives. Degenerate UVs fall back to an arbitrary orthonormal frame."""
    P0, P1, P2 = m.v[m.f[:, 0]], m.v[m.f[:, 1]], m.v[m.f[:, 2]]
    U0, U1, U2 = m.uv[m.f[:, 0]], m.uv[m.f[:, 1]], m.uv[m.f[:, 2]]
    e1, e2 = P1 - P0, P2 - P0
    d1, d2 = U1 - U0, U2 - U0
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    bad = np.abs(det) < 1e-12
    det = np.where(bad, 1.0, det)
    T = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / det[:, None]
    Braw = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / det[:, None]
    N = m.face_normals()
    T = T - N * np.sum(N * T, axis=1, keepdims=True)
    tn = np.linalg.norm(T, axis=1, keepdims=True)
    fallback = np.cross(N, np.array([0.0, 0.0, 1.0]) + 0.1 * np.array([1.0, 0.0, 0.0]))
    T = np.where(tn > 1e-9, T / np.maximum(tn, 1e-300), fallback / np.maximum(np.linalg.norm(fallback, axis=1, keepdims=True), 1e-300))
    Bc = np.cross(N, T)
    sign = np.sign(np.sum(Braw * Bc, axis=1, keepdims=True))
    sign = np.where(sign == 0, 1.0, sign)
    Bt = Bc * sign
    return T, Bt, N


def vertex_ao(m: Mesh, radius: float) -> np.ndarray:
    """Approximate ambient occlusion per vertex (1 = open, lower = occluded): neighbours within `radius` that rise above the surface reduce it."""
    tree = cKDTree(m.v)
    vn = m.vertex_normals()
    nbrs = tree.query_ball_point(m.v, radius)
    ao = np.ones(len(m.v))
    for i, nb in enumerate(nbrs):
        if len(nb) <= 1:
            continue
        idx = np.asarray(nb)
        idx = idx[idx != i]
        d = m.v[idx] - m.v[i]
        dist = np.linalg.norm(d, axis=1)
        keep = dist > 1e-12
        if not keep.any():
            continue
        cos = (d[keep] @ vn[i]) / dist[keep]
        occ = min(1.0, 2.0 * float(np.mean(np.clip(cos, 0.0, 1.0))) * (len(idx[keep]) / max(1, len(idx))) * 1.5)
        ao[i] = 1.0 - 0.7 * occ
    return ao


def pad_seams(img: np.ndarray, mask: np.ndarray, px: int) -> np.ndarray:
    """Extends covered texels into the empty gutter by `px` texels (max filter), so seams do not show under filtering."""
    out = img.copy()
    cur = mask.astype(np.uint8)
    k = np.ones((3, 3), np.uint8)
    for _ in range(px):
        dil_img = cv2.dilate(out, k)
        dil_m = cv2.dilate(cur, k)
        new = (dil_m > 0) & (cur == 0)
        if not new.any():
            break
        if out.ndim == 3:
            out[new] = dil_img[new]
        else:
            out[new] = dil_img[new]
        cur = np.where(new, 1, cur).astype(np.uint8)
    return out


def _noise(size: int, seed: int, cells: int = 8) -> np.ndarray:
    rng = np.random.default_rng(seed)
    g = rng.random((cells, cells)).astype(np.float32)
    return cv2.resize(g, (size, size), interpolation=cv2.INTER_CUBIC)


def bake_maps(low: Mesh, high: Mesh, size: int, material: dict, pad_px: int = 4, seed: int = 0, ao_radius_frac: float = 0.06) -> tuple[dict, dict]:
    """Returns (maps, info). `low` must carry UVs (see geometry.uv.unwrap); `high` is the repaired high-poly mesh the low was derived from."""
    if low.uv is None:
        raise ValueError("baking needs a UV layout")
    ids = raster_ids(low.uv, low.f, size)
    mask = ids > 0
    ys, xs = np.nonzero(mask)
    fid = ids[ys, xs] - 1
    s = size - 1
    u = xs / s
    v = 1.0 - ys / s
    A, Bq, C = low.uv[low.f[fid, 0]], low.uv[low.f[fid, 1]], low.uv[low.f[fid, 2]]
    P = np.stack([u, v], axis=1)
    v0, v1, v2 = Bq - A, C - A, P - A
    d00, d01, d11 = np.sum(v0 * v0, 1), np.sum(v0 * v1, 1), np.sum(v1 * v1, 1)
    d20, d21 = np.sum(v2 * v0, 1), np.sum(v2 * v1, 1)
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) < 1e-30, 1e-30, den)
    w1 = (d11 * d20 - d01 * d21) / den
    w2 = (d00 * d21 - d01 * d20) / den
    w0 = 1.0 - w1 - w2
    W = np.clip(np.stack([w0, w1, w2], 1), -0.02, 1.02)
    W = W / np.maximum(W.sum(axis=1, keepdims=True), 1e-12)
    corners = low.f[fid]
    pos = np.einsum("nk,nkj->nj", W, low.v[corners])

    # normal transfer from the high-poly mesh (nearest face centroid)
    hc = high.v[high.f].mean(axis=1)
    hn = high.face_normals()
    _, hidx = cKDTree(hc).query(pos)
    nh = hn[hidx]
    T, Bt, N = tangent_frames(low)
    Tt, Bb, Nn = T[fid], Bt[fid], N[fid]
    ts = np.stack([np.sum(nh * Tt, 1), np.sum(nh * Bb, 1), np.sum(nh * Nn, 1)], axis=1)
    ts = ts / np.maximum(np.linalg.norm(ts, axis=1, keepdims=True), 1e-12)
    enc = np.clip((ts * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)

    # albedo
    if low.colors is not None:
        col = np.einsum("nk,nkj->nj", W, low.colors[corners].astype(np.float64))
        albedo_src = "vertex colours"
        alb = np.clip(col, 0, 255).astype(np.uint8)
    else:
        base = np.array(material["albedo"], np.float64)
        var = 0.94 + 0.12 * _noise(size, seed)[ys, xs]
        alb = np.clip(base[None, :] * var[:, None], 0, 255).astype(np.uint8)
        albedo_src = "material colour with procedural variation"

    ao_v = vertex_ao(low, radius=ao_radius_frac * float(np.linalg.norm(low.extent())) or 1e-3)
    ao_t = np.einsum("nk,nk->n", W, ao_v[corners])
    ao_u8 = np.clip(ao_t * 255.0, 0, 255).astype(np.uint8)

    rough_v = int(round(material["roughness"] * 255))
    metal_v = int(round(material["metallic"] * 255))

    alb_map = np.full((size, size, 3), 200, np.uint8)
    nrm_map = np.full((size, size, 3), (128, 128, 255), np.uint8)
    rough_map = np.full((size, size), rough_v, np.uint8)
    metal_map = np.full((size, size), metal_v, np.uint8)
    ao_map = np.full((size, size), 255, np.uint8)
    alb_map[ys, xs] = alb
    nrm_map[ys, xs] = enc
    ao_map[ys, xs] = ao_u8
    rough_map[ys, xs] = rough_v
    metal_map[ys, xs] = metal_v

    alb_map = pad_seams(alb_map, mask, pad_px)
    nrm_map = pad_seams(nrm_map, mask, pad_px)
    ao_map = pad_seams(ao_map, mask, pad_px)
    rough_map = pad_seams(rough_map, mask, pad_px)
    metal_map = pad_seams(metal_map, mask, pad_px)

    cover = float(mask.mean())
    maps = {"albedo": alb_map, "normal": nrm_map, "roughness": rough_map, "metallic": metal_map, "ao": ao_map}
    info = {"size": size, "coverage": round(cover, 4), "albedo_source": albedo_src, "normal_method": "nearest-face normal transfer (approximate)",
            "ao_method": "approximate vertex occlusion (not ray traced)", "roughness": material["roughness"], "metallic": material["metallic"], "padding_px": pad_px}
    return maps, info
