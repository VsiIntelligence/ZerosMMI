"""Voxel union for print (spec 4.4, print mode): overlapping closed parts become one closed surface.

Classical method, no GPU, no learned model:
  1. Each closed part is sampled on its surface (area-weighted, about four samples per voxel face).
  2. Every voxel centre is tested against the parts: the sign of (centre - nearest sample) . (sample normal)
     decides inside or outside. A KD-tree makes the nearest-sample query cheap.
  3. The inside sets are OR-ed: that is the union.
  4. Naive surface nets turn the boolean grid into a closed quad surface: one vertex per cell (the mean of its
     edge crossings), two triangles per sign change. The result is then repaired by the usual pipeline.

Limits, stated because they matter for print: the union is a resolution-limited approximation (features thinner
than about two voxels are lost), and parts that do not touch stay separate pieces, which the print gate reports.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .mesh import Mesh


def sample_surface(m: Mesh, h: float, cap: int = 1_500_000, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Random points on the surface with their unit normals; about four points per voxel face of size h."""
    tri = m.v[m.f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    twice_area = np.linalg.norm(n, axis=1)
    total = float(twice_area.sum())
    if total <= 0:
        raise ValueError("a part has no area, so it cannot be unioned")
    count = int(min(cap, max(4000, 4 * (total / 2.0) / (h * h))))
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(m.f), size=count, p=twice_area / total)
    r1, r2 = rng.random(count), rng.random(count)
    s = np.sqrt(r1)
    bary = np.stack([1.0 - s, s * (1.0 - r2), s * r2], axis=1)
    pts = np.einsum("nk,nkj->nj", bary, tri[idx])
    normals = n[idx] / np.maximum(twice_area[idx], 1e-300)[:, None]
    return pts, normals


def part_inside(m: Mesh, lo: np.ndarray, h: float, shape: tuple, seed: int = 0) -> np.ndarray:
    """Boolean grid of the voxels inside the closed part m.

    Only voxels in a thick band around the surface are tested against the nearest surface sample. Everything
    else lies in pockets of empty space bounded by that band, and a pocket is entirely inside or entirely
    outside, so one test per pocket decides it. Exact up to the sampling density, and about ten times faster.
    """
    samples, normals = sample_surface(m, h, seed=seed)
    tree = cKDTree(samples)

    def sign_at(points: np.ndarray) -> np.ndarray:
        _, idx = tree.query(points, workers=-1)
        return np.einsum("ij,ij->i", points - samples[idx], normals[idx]) < 0.0

    vox = np.clip(np.floor((samples - lo) / h + 0.5).astype(int), 0, np.array(shape) - 1)
    surf = np.zeros(shape, bool)
    surf[vox[:, 0], vox[:, 1], vox[:, 2]] = True
    band = ndimage.binary_dilation(surf, structure=np.ones((3, 3, 3), bool))
    out = np.zeros(shape, bool)
    bi = np.argwhere(band)
    out[tuple(bi.T)] = sign_at(lo + bi * h)
    pockets, n_pockets = ndimage.label(~band)                 # 6-connected empty space; band voxels are 0
    flat = pockets.ravel()
    labels, first = np.unique(flat, return_index=True)
    keep = labels >= 1
    rep_labels, rep_index = labels[keep], first[keep]
    rep_points = lo + np.array(np.unravel_index(rep_index, shape)).T * h
    pocket_in = np.zeros(n_pockets + 1, bool)
    if rep_labels.size:
        pocket_in[rep_labels] = sign_at(rep_points)
    pocket_in[pockets[0, 0, 0]] = False                       # the pocket at the grid corner is outside by construction
    empty = ~band
    out[empty] = pocket_in[pockets[empty]]
    return out


def surface_nets(grid: np.ndarray, origin: np.ndarray, h: float) -> Mesh:
    """A closed quad surface around the True cells of a boolean grid (naive surface nets, triangulated)."""
    g = np.pad(grid, 1, constant_values=False)                 # every surface is closed inside the array
    shape = np.array(g.shape)
    cshape = tuple(int(x) for x in shape - 1)                    # one cell per lower corner
    csum = np.zeros(cshape + (3,))
    ccnt = np.zeros(cshape)
    edges = []
    for a in range(3):
        s0 = [slice(None)] * 3
        s1 = [slice(None)] * 3
        s0[a] = slice(0, -1)
        s1[a] = slice(1, None)
        start, end = g[tuple(s0)], g[tuple(s1)]
        idx = np.argwhere(start != end)
        if idx.size == 0:
            continue
        inside_at_start = start[tuple(idx.T)]
        mid = idx.astype(float)
        mid[:, a] += 0.5                                          # crossing taken at the edge midpoint
        world = origin + (mid - 1.0) * h                          # padded index q is grid index q - 1
        b, c = (a + 1) % 3, (a + 2) % 3
        cells = []
        for ob, oc in ((-1, -1), (0, -1), (0, 0), (-1, 0)):      # counter-clockwise around +axis a
            ci = idx.copy()
            ci[:, b] += ob
            ci[:, c] += oc
            cells.append(ci)
        for ci in cells:
            np.add.at(csum, tuple(ci.T), world)
            np.add.at(ccnt, tuple(ci.T), 1.0)
        edges.append((cells, inside_at_start))
    has = ccnt > 0
    vid = -np.ones(cshape, np.int64)
    vid[has] = np.arange(int(has.sum()))
    verts = csum[has] / ccnt[has][:, None]
    tris = []
    for cells, inside_at_start in edges:
        q = np.stack([vid[tuple(ci.T)] for ci in cells], axis=1)
        q[~inside_at_start] = q[~inside_at_start][:, ::-1]        # outward normals whichever way the edge runs
        tris.append(np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]))
    faces = np.vstack(tris) if tris else np.zeros((0, 3), np.int64)
    out = Mesh(verts, faces, name="union")
    if out.volume() < 0:
        out.f = out.f[:, ::-1].copy()
    return out


def union(meshes: list[Mesh], n: int = 112, seed: int = 0) -> Mesh:
    """The union of closed parts on an n-cell grid along the largest extent. Use repair() afterwards."""
    if not meshes:
        raise ValueError("nothing to union")
    lo = np.min([m.v.min(axis=0) for m in meshes], axis=0)
    hi = np.max([m.v.max(axis=0) for m in meshes], axis=0)
    h = float((hi - lo).max()) / max(8, int(n))
    lo, hi = lo - 3 * h, hi + 3 * h
    shape = np.ceil((hi - lo) / h).astype(int) + 1
    inside = np.zeros(tuple(int(x) for x in shape), bool)
    for m in meshes:
        inside |= part_inside(m, lo, h, tuple(int(x) for x in shape), seed)
    return surface_nets(inside, lo, h)


def transfer_colours(source: Mesh, target: Mesh) -> np.ndarray | None:
    """Colour of each target vertex from the nearest source vertex (None when the source has no colours)."""
    if source.colors is None or len(source.v) == 0:
        return None
    _, idx = cKDTree(source.v).query(target.v)
    return source.colors[idx]
