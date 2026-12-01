"""The repair defect corpus used by the evaluation: shapes times defect kinds, generated from a seed. Returns (repaired_and_watertight, total)."""
from __future__ import annotations

import os
import sys

import numpy as np

WORKER = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "services", "zeros-worker"))
sys.path.insert(0, WORKER)

from zeros_worker.geometry import mesh as G  # noqa: E402
from zeros_worker.geometry import repair as R  # noqa: E402


def run_corpus(seed: int) -> tuple[int, int]:
    rng = np.random.default_rng(seed)
    bases = [G.uv_sphere(1, 20, 10), G.torus(), G.vase(), G.box((1, 2, 3), 3), G.capsule(), G.cylinder(), G.cone(), G.displace(G.uv_sphere(1, 28, 14), 0.15, seed)]

    def holes(m, k):
        f = m.f.copy()
        return G.Mesh(m.v, np.delete(f, rng.choice(len(f), size=k, replace=False), axis=0))

    def flips(m, frac):
        f = m.f.copy()
        s = rng.random(len(f)) < frac
        f[s] = f[s][:, ::-1]
        return G.Mesh(m.v, f)

    def soup(m):
        return G.Mesh(m.v[m.f].reshape(-1, 3), np.arange(len(m.f) * 3).reshape(-1, 3))

    def islands(m):
        s = G.uv_sphere(0.05, 8, 5)
        s.v += np.array([3.0, 0, 0])
        return G.Mesh(np.vstack([m.v, s.v]), np.vstack([m.f, s.f + len(m.v)]))

    def fins(m):
        e = m.f[rng.integers(len(m.f), size=3)]
        nv = len(m.v)
        v = np.vstack([m.v, m.v[e[:, 0]] + 0.3])
        f = np.vstack([m.f, [[e[0][0], e[0][1], nv], [e[1][0], e[1][1], nv + 1], [e[2][0], e[2][1], nv + 2]]])
        return G.Mesh(v, f)

    def degen(m):
        return G.Mesh(m.v, np.vstack([m.f, [[0, 0, 1], [1, 2, 2]]]))

    def dup(m):
        return G.Mesh(m.v, np.vstack([m.f, m.f[:20]]))

    kinds = [lambda m: holes(m, 3), lambda m: holes(m, 12), lambda m: flips(m, 0.3), soup, islands, fins, degen, dup,
             lambda m: holes(flips(soup(m), 0.2), 3), lambda m: islands(dup(degen(holes(flips(m, 0.25), 2))))]
    ok = tot = 0
    for b in bases:
        for fn in kinds:
            fixed, rep = R.repair(fn(b))
            tot += 1
            ok += bool(rep["watertight"] and R.topology(fixed)["components"] == 1 and fixed.volume() > 0)
    return ok, tot
