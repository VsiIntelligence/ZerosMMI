"""Mesh repair, topology measurement, decimation and segmentation (spec 4.4 steps 5 and 6).

repair() makes a mesh watertight and manifold: it welds, drops degenerate and duplicate faces, resolves non-manifold fins, makes the winding consistent and outward,
removes floating islands and fills holes, repeating until the topology check passes. topology() is the measurement the acceptance target uses (watertight, manifold,
single orientation). Everything here is numpy and scipy; decimation is quadric-error vertex clustering.
"""
from __future__ import annotations

from collections import deque

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

from .mesh import Mesh


def _directed(f: np.ndarray) -> np.ndarray:
    return np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])


def _ukey(e: np.ndarray, n: int) -> np.ndarray:
    return np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * n + np.maximum(e[:, 0], e[:, 1]).astype(np.int64)


def topology(m: Mesh) -> dict:
    """Watertight means: every edge is shared by exactly two faces and the two faces traverse it in opposite directions."""
    f = m.f
    if len(f) == 0:
        return {"faces": 0, "vertices": 0, "watertight": False, "manifold": False, "boundary_edges": 0, "nonmanifold_edges": 0, "inconsistent_edges": 0, "components": 0, "euler": 0, "genus": None}
    n = len(m.v)
    e = _directed(f)
    uk = _ukey(e, n)
    _, counts = np.unique(uk, return_counts=True)
    dk = e[:, 0].astype(np.int64) * n + e[:, 1]
    _, dcounts = np.unique(dk, return_counts=True)
    boundary, nonman, inconsistent = int((counts == 1).sum()), int((counts > 2).sum()), int((dcounts > 1).sum())
    used = np.unique(f)
    g = sparse.coo_matrix((np.ones(len(f) * 2), (np.concatenate([f[:, 0], f[:, 1]]), np.concatenate([f[:, 1], f[:, 2]]))), shape=(n, n))
    ncomp = len(np.unique(csgraph.connected_components(g, directed=False)[1][used]))
    euler = len(used) - len(counts) + len(f)
    watertight = boundary == 0 and nonman == 0 and inconsistent == 0
    return {"faces": int(len(f)), "vertices": int(len(used)), "watertight": watertight, "manifold": nonman == 0, "boundary_edges": boundary, "nonmanifold_edges": nonman, "inconsistent_edges": inconsistent,
            "components": int(ncomp), "euler": int(euler), "genus": int((2 - euler * 1.0 / max(ncomp, 1)) // 2) if watertight else None}


def weld(m: Mesh, tol: float = 1e-7) -> Mesh:
    """Merge vertices closer than tol x the bounding-box diagonal. UV seams are kept: vertices with different UVs are never merged."""
    diag = float(np.linalg.norm(m.extent())) or 1.0
    r = tol * diag
    pts = m.v if m.uv is None else np.hstack([m.v, m.uv * diag])
    tree = cKDTree(pts)
    pairs = tree.query_pairs(r, output_type="ndarray")
    n = len(m.v)
    if len(pairs):
        g = sparse.coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
        _, lab = csgraph.connected_components(g, directed=False)
    else:
        lab = np.arange(n)
    _, first, inv = np.unique(lab, return_index=True, return_inverse=True)
    out = Mesh(m.v[first], inv[m.f], None if m.colors is None else m.colors[first], None if m.uv is None else m.uv[first], m.name, dict(m.meta))
    return remove_degenerate(out)


def remove_degenerate(m: Mesh, rel_area: float = 1e-14) -> Mesh:
    f = m.f
    if len(f) == 0:
        return m
    ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    out = Mesh(m.v, f[ok], m.colors, m.uv, m.name, dict(m.meta))
    if len(out.f):
        diag2 = float(np.sum(m.extent() ** 2)) or 1.0
        out.f = out.f[out.face_areas() > rel_area * diag2]
    return out.drop_unused()


def remove_duplicate_faces(m: Mesh) -> Mesh:
    if len(m.f) == 0:
        return m
    _, keep = np.unique(np.sort(m.f, axis=1), axis=0, return_index=True)
    return Mesh(m.v, m.f[np.sort(keep)], m.colors, m.uv, m.name, dict(m.meta)).drop_unused()


def fix_nonmanifold(m: Mesh, max_passes: int = 10) -> tuple[Mesh, int]:
    """Where three or more faces share an edge (fins, double sheets), keep the two faces best connected to the surface (a fin hangs on by one edge), ties by area."""
    removed = 0
    f = m.f.copy()
    n = len(m.v)
    for _ in range(max_passes):
        e = _directed(f)
        uk = _ukey(e, n)
        fid = np.tile(np.arange(len(f)), 3)
        uniq, inv, counts = np.unique(uk, return_inverse=True, return_counts=True)
        bad = np.where(counts > 2)[0]
        if len(bad) == 0:
            break
        good_edge = (counts[inv] == 2).astype(int)
        score = np.bincount(fid, weights=good_edge, minlength=len(f))          # how many of a face's three edges are properly shared
        areas = Mesh(m.v, f).face_areas()
        drop = set()
        order = np.argsort(inv, kind="stable")
        starts = np.searchsorted(inv[order], bad)
        for b, s0 in zip(bad, starts):
            faces = [int(x) for x in np.unique(fid[order[s0:s0 + counts[b]]]) if int(x) not in drop]
            if len(faces) > 2:
                keep = sorted(faces, key=lambda x: (-score[x], -areas[x]))[:2]
                drop.update(x for x in faces if x not in keep)
        if not drop:
            break
        removed += len(drop)
        keepmask = np.ones(len(f), bool)
        keepmask[list(drop)] = False
        f = f[keepmask]
    return Mesh(m.v, f, m.colors, m.uv, m.name, dict(m.meta)).drop_unused(), removed


def fix_winding(m: Mesh) -> tuple[Mesh, int]:
    """Make every face wind the same way as its neighbours (breadth-first over shared edges), then flip closed components that wind inward."""
    f = m.f.copy()
    nf, n = len(f), len(m.v)
    if nf == 0:
        return m, 0
    e = _directed(f)
    uk = _ukey(e, n)
    fid = np.tile(np.arange(nf), 3)
    sgn = np.where(e[:, 0] < e[:, 1], 1, -1)
    order = np.argsort(uk, kind="stable")
    uk_s, fid_s, sgn_s = uk[order], fid[order], sgn[order]
    adj: list[list[tuple[int, int]]] = [[] for _ in range(nf)]
    i = 0
    L = len(uk_s)
    while i < L:
        j = i
        while j < L and uk_s[j] == uk_s[i]:
            j += 1
        if j - i == 2 and fid_s[i] != fid_s[i + 1]:
            a, b = int(fid_s[i]), int(fid_s[i + 1])
            flip = 1 if sgn_s[i] == sgn_s[i + 1] else 0
            adj[a].append((b, flip)); adj[b].append((a, flip))
        i = j
    flipped = np.zeros(nf, bool)
    seen = np.zeros(nf, bool)
    comp = -np.ones(nf, np.int64)
    ncomp = 0
    for s in range(nf):
        if seen[s]:
            continue
        seen[s], comp[s] = True, ncomp
        dq = deque([s])
        while dq:
            a = dq.popleft()
            for b, need in adj[a]:
                if not seen[b]:
                    seen[b], comp[b] = True, ncomp
                    flipped[b] = flipped[a] ^ bool(need)
                    dq.append(b)
        ncomp += 1
    f[flipped] = f[flipped][:, ::-1]
    nflip = int(flipped.sum())
    tmp = Mesh(m.v, f)
    a, b, c = m.v[f[:, 0]], m.v[f[:, 1]], m.v[f[:, 2]]
    vol_f = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6.0
    closed = np.ones(ncomp, bool)
    cnt = np.zeros(len(np.unique(uk)), int)
    _, inv, counts = np.unique(uk, return_inverse=True, return_counts=True)
    open_faces = fid[counts[inv] != 2]
    closed[np.unique(comp[open_faces])] = False
    vol_c = np.bincount(comp, weights=vol_f, minlength=ncomp)
    for c_i in np.where(closed & (vol_c < 0))[0]:
        sel = comp == c_i
        f[sel] = f[sel][:, ::-1]
        nflip += int(sel.sum())
    return Mesh(m.v, f, m.colors, m.uv, m.name, dict(m.meta)), nflip


def remove_small_components(m: Mesh, area_frac: float = 0.02) -> tuple[Mesh, int]:
    """Drop floating islands: components whose surface area is under `area_frac` of the largest component's."""
    f, n = m.f, len(m.v)
    if len(f) == 0:
        return m, 0
    g = sparse.coo_matrix((np.ones(len(f) * 2), (np.concatenate([f[:, 0], f[:, 1]]), np.concatenate([f[:, 1], f[:, 2]]))), shape=(n, n))
    _, lab = csgraph.connected_components(g, directed=False)
    fl = lab[f[:, 0]]
    area = np.bincount(fl, weights=m.face_areas(), minlength=lab.max() + 1)
    keep_c = area >= area_frac * area.max()
    keep = keep_c[fl]
    removed = int(len(keep_c[area > 0]) - keep_c[area > 0].sum())
    return Mesh(m.v, f[keep], m.colors, m.uv, m.name, dict(m.meta)).drop_unused(), removed


def boundary_loops(m: Mesh) -> list[list[int]]:
    """Closed boundary loops as vertex lists. Where several boundary edges leave a vertex (two holes touching there), the walk takes the rightmost turn, which keeps it on
    the boundary of the SAME hole (the missing surface lies on the right of a boundary edge of an outward-wound face); a loop that touches itself is peeled off first."""
    f, n = m.f, len(m.v)
    e = _directed(f)
    uk = _ukey(e, n)
    _, inv, counts = np.unique(uk, return_inverse=True, return_counts=True)
    out: dict[int, list[int]] = {}
    for u, v in e[counts[inv] == 1]:
        out.setdefault(int(u), []).append(int(v))
    vn = m.vertex_normals() if any(len(x) > 1 for x in out.values()) else None

    def pick(cur: int, prev: int | None) -> int:
        cands = out[cur]
        if len(cands) == 1 or prev is None or vn is None:
            return cands.pop()
        nrm = vn[cur]
        d_in = m.v[cur] - m.v[prev]
        best_i, best_a = 0, None
        for i, c in enumerate(cands):
            d = m.v[c] - m.v[cur]
            a = float(np.arctan2(np.dot(nrm, np.cross(d_in, d)), np.dot(d_in, d)))
            if best_a is None or a < best_a:
                best_i, best_a = i, a
        return cands.pop(best_i)

    loops: list[list[int]] = []
    for start in list(out):
        while out.get(start):
            path, pos, cur = [start], {start: 0}, start
            while out.get(cur):
                nxt = pick(cur, path[-2] if len(path) > 1 else None)
                if nxt in pos:
                    i = pos[nxt]
                    loop = path[i:]
                    if len(loop) >= 3:
                        loops.append(loop)
                    for x in path[i + 1:]:
                        del pos[x]
                    path, cur = path[:i + 1], nxt
                else:
                    pos[nxt] = len(path)
                    path.append(nxt)
                    cur = nxt
    return loops


def _ear_clip(pts2: np.ndarray) -> list[tuple[int, int, int]] | None:
    n = len(pts2)
    idx = list(range(n))
    tris = []

    def cross(o, a, b) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    guard = 0
    while len(idx) > 3 and guard < 4 * n * n:
        guard += 1
        ear = False
        for k in range(len(idx)):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            if cross(pts2[a], pts2[b], pts2[c]) <= 1e-14:
                continue
            inside = False
            for q in idx:
                if q in (a, b, c):
                    continue
                if cross(pts2[a], pts2[b], pts2[q]) >= 0 and cross(pts2[b], pts2[c], pts2[q]) >= 0 and cross(pts2[c], pts2[a], pts2[q]) >= 0:
                    inside = True
                    break
            if not inside:
                tris.append((a, b, c))
                idx.pop(k)
                ear = True
                break
        if not ear:
            break
    if len(idx) == 3 and cross(pts2[idx[0]], pts2[idx[1]], pts2[idx[2]]) > 1e-14:
        tris.append((idx[0], idx[1], idx[2]))
    elif len(idx) >= 3:
        return None                                            # no valid ear (collinear or self-touching loop): the caller falls back to a centroid fan
    return tris


def triangulate_loop(v: np.ndarray, loop: list[int]) -> list[tuple[int, int, int]] | None:
    """Triangles (as indices into `loop` order) for a closed 3D polygon, wound the way the polygon is traversed (Newell normal, then 2D ear clipping)."""
    P = v[loop]
    nrm = np.zeros(3)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        nrm += [(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])]
    ln = np.linalg.norm(nrm)
    if ln < 1e-300:
        return None
    nrm /= ln
    ref = np.array([1.0, 0, 0]) if abs(nrm[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = np.cross(nrm, ref); e1 /= np.linalg.norm(e1)
    e2 = np.cross(nrm, e1)
    pts2 = np.stack([(P - P.mean(axis=0)) @ e1, (P - P.mean(axis=0)) @ e2], axis=1)
    return _ear_clip(pts2)


def fill_holes(m: Mesh, max_edges: int = 64) -> tuple[Mesh, dict]:
    """Close boundary loops of up to `max_edges` edges. A boundary edge u->v belongs to an existing face, so the filling face must run v->u: loops are traversed backwards.
    Each loop is ear-clipped, and the result is accepted only if it creates no edge shared by three faces, no edge wound the same way twice and no duplicate triangle
    (checked against the running edge table, so loops that touch at a vertex cannot corrupt each other); otherwise the loop gets a centroid vertex and a fan, which only
    uses the loop's own edges and new spokes."""
    loops = boundary_loops(m)
    N = len(m.v) + len(loops) + 1
    und, dirs, tris_seen = {}, set(), set()
    if len(m.f):
        e = _directed(m.f)
        uk = np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * N + np.maximum(e[:, 0], e[:, 1])
        uu, cc = np.unique(uk, return_counts=True)
        und = dict(zip(uu.tolist(), cc.tolist()))
        dirs = set((e[:, 0].astype(np.int64) * N + e[:, 1]).tolist())
        tris_seen = {tuple(sorted(t)) for t in m.f.tolist()}

    def ok(tris: list[tuple[int, int, int]]) -> bool:
        add_u, add_d, add_t = {}, set(), set()
        for a, b, c in tris:
            key = tuple(sorted((a, b, c)))
            if key in tris_seen or key in add_t or len({a, b, c}) < 3:
                return False
            add_t.add(key)
            for x, y in ((a, b), (b, c), (c, a)):
                d, u = x * N + y, min(x, y) * N + max(x, y)
                if d in dirs or d in add_d:
                    return False
                add_d.add(d)
                add_u[u] = add_u.get(u, 0) + 1
                if und.get(u, 0) + add_u[u] > 2:
                    return False
        return True

    def commit(tris: list[tuple[int, int, int]]) -> None:
        for a, b, c in tris:
            tris_seen.add(tuple(sorted((a, b, c))))
            for x, y in ((a, b), (b, c), (c, a)):
                dirs.add(x * N + y)
                u = min(x, y) * N + max(x, y)
                und[u] = und.get(u, 0) + 1

    verts, new_f, filled, skipped, fans, failed = [m.v], [], 0, 0, 0, 0
    nv = len(m.v)
    for loop in loops:
        if len(loop) > max_edges or len(loop) < 3:
            skipped += 1
            continue
        rev = loop[::-1]
        tris = triangulate_loop(m.v, rev)
        cand = None if tris is None else [(rev[a], rev[b], rev[c]) for a, b, c in tris]
        if cand is not None and ok(cand):
            commit(cand)
            new_f += [list(t) for t in cand]
            filled += 1
            continue
        c = m.v[rev].mean(axis=0)
        fan = [(rev[k], rev[(k + 1) % len(rev)], nv) for k in range(len(rev))]
        if ok(fan):
            verts.append(c[None, :])
            commit(fan)
            new_f += [list(t) for t in fan]
            nv += 1
            fans += 1
            filled += 1
        else:
            failed += 1
    v = np.vstack(verts)
    f = np.vstack([m.f, np.array(new_f)]) if new_f else m.f
    colors = m.colors if m.colors is None or len(v) == len(m.v) else np.vstack([m.colors, np.tile([180, 180, 180], (len(v) - len(m.v), 1)).astype(np.uint8)])
    uv = m.uv if m.uv is None or len(v) == len(m.v) else np.vstack([m.uv, np.zeros((len(v) - len(m.v), 2))])
    return Mesh(v, f, colors, uv, m.name, dict(m.meta)), {"holes_filled": filled, "holes_skipped_too_large": skipped, "centroid_fans": fans, "holes_unfillable": failed}


def repair(m: Mesh, max_hole_edges: int = 64, island_area_frac: float = 0.02, passes: int = 4) -> tuple[Mesh, dict]:
    """The repair pipeline. The report lists each action and the topology before and after, so a result that is still not watertight says exactly why."""
    rep: dict = {"before": topology(m), "actions": []}
    m = weld(m)
    rep["actions"].append({"weld_and_drop_degenerate": {"vertices": len(m.v), "faces": len(m.f)}})
    for p in range(passes):
        m = remove_duplicate_faces(remove_degenerate(m))
        m, removed_nm = fix_nonmanifold(m)
        m, flipped = fix_winding(m)
        m, islands = remove_small_components(m, island_area_frac)
        m, holes = fill_holes(m, max_hole_edges)
        m, flipped2 = fix_winding(m)
        step = {"pass": p + 1, "nonmanifold_faces_removed": removed_nm, "faces_flipped": flipped + flipped2, "islands_removed": islands, **holes}
        rep["actions"].append(step)
        t = topology(m)
        if t["watertight"]:
            break
        if not (removed_nm or flipped or flipped2 or islands or holes["holes_filled"]):
            break
    rep["after"] = topology(m)
    rep["watertight"] = rep["after"]["watertight"]
    rep["volume"] = round(m.volume(), 6)
    if not rep["watertight"]:
        t = rep["after"]
        rep["why_not_watertight"] = [x for x in (f'{t["boundary_edges"]} boundary edge(s) remain' if t["boundary_edges"] else "", f'{t["nonmanifold_edges"]} non-manifold edge(s)' if t["nonmanifold_edges"] else "", f'{t["inconsistent_edges"]} inconsistently wound edge(s)' if t["inconsistent_edges"] else "") if x]
    return m, rep


# ---------------------------------------------------------------------------------------------------------- decimation
def _cluster(m: Mesh, cell: float, quad: bool = True) -> Mesh:
    lo = m.v.min(axis=0)
    key = np.floor((m.v - lo) / cell).astype(np.int64)
    K = int(key.max()) + 2
    lin = key[:, 0] + K * (key[:, 1] + K * key[:, 2])
    _, cid = np.unique(lin, return_inverse=True)
    nc = cid.max() + 1
    cnt = np.bincount(cid, minlength=nc).astype(np.float64)
    mean = np.stack([np.bincount(cid, weights=m.v[:, k], minlength=nc) for k in range(3)], axis=1) / cnt[:, None]
    pos = mean
    if quad and len(m.f):
        fn = m.face_normals()
        w = m.face_areas()
        d = -np.einsum("ij,ij->i", fn, m.v[m.f[:, 0]])
        P = np.hstack([fn, d[:, None]])
        Qf = np.einsum("i,ij,ik->ijk", w, P, P)
        Q = np.zeros((nc, 4, 4))
        for k in range(3):
            np.add.at(Q, cid[m.f[:, k]], Qf)
        A, b = Q[:, :3, :3], -Q[:, :3, 3]
        lam = 1e-3 * np.trace(A, axis1=1, axis2=2) / 3 + 1e-12
        A = A + lam[:, None, None] * np.eye(3)
        b = b + lam[:, None] * mean
        try:
            sol = np.linalg.solve(A, b[..., None])[..., 0]
            ok = np.all(np.linalg.norm(sol - mean, axis=1) < 2.0 * cell * np.sqrt(3))
            pos = np.where(np.linalg.norm(sol - mean, axis=1, keepdims=True) < 2.0 * cell * np.sqrt(3), sol, mean)
        except np.linalg.LinAlgError:
            pos = mean
    f = cid[m.f]
    ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    f = f[ok]
    if len(f):
        _, keep = np.unique(np.sort(f, axis=1), axis=0, return_index=True)
        f = f[np.sort(keep)]
    colors = None
    if m.colors is not None:
        colors = np.stack([np.bincount(cid, weights=m.colors[:, k].astype(float), minlength=nc) for k in range(3)], axis=1) / cnt[:, None]
        colors = colors.astype(np.uint8)
    return Mesh(pos, f, colors, None, m.name, dict(m.meta)).drop_unused()


def decimate(m: Mesh, target_faces: int, tol: float = 0.08) -> Mesh:
    """Reduce to about `target_faces` triangles by quadric-error vertex clustering (a bisection on the cell size). The result may need repair() afterwards."""
    if len(m.f) <= target_faces:
        return m
    diag = float(np.linalg.norm(m.extent()))
    lo, hi = diag / 4096, diag / 2
    best = None
    for _ in range(18):
        mid = (lo * hi) ** 0.5
        c = _cluster(m, mid)
        nf = len(c.f)
        if best is None or abs(nf - target_faces) < abs(len(best.f) - target_faces):
            best = c
        if abs(nf - target_faces) <= tol * target_faces:
            break
        if nf > target_faces:
            lo = mid
        else:
            hi = mid
    return best


def lods(m: Mesh, ratios=(1.0, 0.5, 0.25, 0.1), floor: int = 64) -> list[Mesh]:
    out = []
    for r in ratios:
        target = max(floor, int(len(m.f) * r))
        d = m if r >= 1.0 else decimate(m, target)
        d, _ = repair(d, passes=2) if r < 1.0 else (d, None)
        d.name = f"{m.name}_lod{len(out)}"
        out.append(d)
    return out


# ---------------------------------------------------------------------------------------------------------- segmentation and smoothing
def face_adjacency(m: Mesh) -> tuple[np.ndarray, np.ndarray]:
    """Pairs of faces sharing a manifold edge, and the dihedral angle (degrees) between them."""
    n = len(m.v)
    e = _directed(m.f)
    uk = _ukey(e, n)
    fid = np.tile(np.arange(len(m.f)), 3)
    order = np.argsort(uk, kind="stable")
    uk_s, f_s = uk[order], fid[order]
    same = (uk_s[:-1] == uk_s[1:]) & (f_s[:-1] != f_s[1:])
    pair = np.stack([f_s[:-1][same], f_s[1:][same]], axis=1)
    fn = m.face_normals()
    cosang = np.clip(np.einsum("ij,ij->i", fn[pair[:, 0]], fn[pair[:, 1]]), -1, 1)
    return pair, np.degrees(np.arccos(cosang))


def segment_parts(m: Mesh, crease_deg: float = 35.0, min_faces: int = 12) -> tuple[np.ndarray, list[dict]]:
    """Parts = connected regions of faces whose neighbours meet at less than the crease angle; tiny regions merge into the neighbour they share the most edges with."""
    pair, ang = face_adjacency(m)
    keep = pair[ang < crease_deg]
    nf = len(m.f)
    g = sparse.coo_matrix((np.ones(len(keep)), (keep[:, 0], keep[:, 1])), shape=(nf, nf))
    _, lab = csgraph.connected_components(g, directed=False)
    for _ in range(3):
        sizes = np.bincount(lab)
        small = set(np.where(sizes < min_faces)[0].tolist())
        if not small:
            break
        votes: dict[int, dict[int, int]] = {}
        for a, b in pair:
            la, lb = lab[a], lab[b]
            if la != lb:
                if la in small:
                    votes.setdefault(int(la), {}).setdefault(int(lb), 0)
                    votes[int(la)][int(lb)] += 1
                if lb in small:
                    votes.setdefault(int(lb), {}).setdefault(int(la), 0)
                    votes[int(lb)][int(la)] += 1
        remap = {s: max(v, key=v.get) for s, v in votes.items() if s in small}
        lab = np.array([remap.get(int(x), int(x)) for x in lab])
    _, lab = np.unique(lab, return_inverse=True)
    areas = np.bincount(lab, weights=m.face_areas())
    parts = []
    for p in range(lab.max() + 1):
        sel = m.f[lab == p]
        pts = m.v[np.unique(sel)]
        parts.append({"part": p, "faces": int((lab == p).sum()), "area": round(float(areas[p]), 6), "bbox_min": pts.min(axis=0).round(5).tolist(), "bbox_max": pts.max(axis=0).round(5).tolist()})
    return lab, parts


def smooth(m: Mesh, iterations: int = 10, lam: float = 0.5, mu: float = -0.53) -> Mesh:
    """Taubin smoothing (shrink then inflate): removes noise without the shrinkage of plain Laplacian smoothing."""
    n = len(m.v)
    e = np.vstack([m.f[:, [0, 1]], m.f[:, [1, 2]], m.f[:, [2, 0]]])
    A = sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)).tocsr()
    A = ((A + A.T) > 0).astype(float)
    deg = np.asarray(A.sum(axis=1)).ravel()
    W = sparse.diags(1.0 / np.maximum(deg, 1)) @ A
    v = m.v.copy()
    for _ in range(iterations):
        v = v + lam * (W @ v - v)
        v = v + mu * (W @ v - v)
    out = m.copy()
    out.v = v
    return out
