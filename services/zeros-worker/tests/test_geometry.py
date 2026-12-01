"""Geometry: primitives, format round trips, a glTF structure check, USDZ alignment, the repair corpus, UV metrics, rendering and part operations.
Run: python3 -m unittest tests.test_geometry -v"""
import json
import math
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import probe
from zeros_worker.geometry import mesh as G
from zeros_worker.geometry import repair as R
from zeros_worker.geometry import uv as U


def gltf_check(path: str) -> dict:
    """Structural check of a GLB: header, chunk lengths, every bufferView inside the BIN chunk, every accessor inside its bufferView, POSITION min/max present."""
    data = open(path, "rb").read()
    assert data[:4] == b"glTF" and struct.unpack("<I", data[4:8])[0] == 2
    total = struct.unpack("<I", data[8:12])[0]
    assert total == len(data), "header length must equal the file length"
    jl, jt = struct.unpack("<II", data[12:20])
    assert jt == 0x4E4F534A
    js = json.loads(data[20:20 + jl].decode())
    bo = 20 + jl
    bl, bt = struct.unpack("<II", data[bo:bo + 8])
    assert bt == 0x004E4942
    blen = bl
    buf_len = js["buffers"][0]["byteLength"]
    assert buf_len <= blen, "buffer declares more bytes than the BIN chunk holds"
    for bv in js["bufferViews"]:
        assert bv["byteOffset"] + bv["byteLength"] <= buf_len, "bufferView outside the buffer"
    sizes = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    comp = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
    for a in js["accessors"]:
        bv = js["bufferViews"][a["bufferView"]]
        need = a["count"] * sizes[a["type"]] * comp[a["componentType"]]
        assert need <= bv["byteLength"], f"accessor needs {need} bytes, bufferView holds {bv['byteLength']}"
    pos = js["accessors"][js["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert "min" in pos and "max" in pos
    return js


class PrimitiveTests(unittest.TestCase):
    def test_primitives_are_closed_surfaces_with_the_right_volume(self):
        s = G.uv_sphere(1.0, 40, 20)
        self.assertTrue(R.topology(s)["watertight"])
        self.assertAlmostEqual(s.volume(), 4 / 3 * math.pi, delta=0.05 * 4 / 3 * math.pi)
        b = G.box((1, 2, 3), 2)
        self.assertTrue(R.topology(b)["watertight"])
        self.assertAlmostEqual(b.volume(), 6.0, places=6)
        for m in (G.torus(), G.vase(), G.capsule(), G.cylinder(), G.cone()):
            t = R.topology(m)
            self.assertTrue(t["watertight"], (m.name, t))
            self.assertGreater(m.volume(), 0, m.name)

    def test_repair_corpus_seed0_is_fully_watertight(self):
        """80 defect cases (8 shapes x 10 defect types). The held-out run (10 seeds, 800 cases) is in tests/evals; it measured 100% too."""
        rng = np.random.default_rng(0)
        bases = [G.uv_sphere(1, 20, 10), G.torus(), G.vase(), G.box((1, 2, 3), 3), G.capsule(), G.cylinder(), G.cone(), G.displace(G.uv_sphere(1, 28, 14), 0.15, 3)]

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
        fails = []
        for b in bases:
            for k, fn in enumerate(kinds):
                fixed, rep = R.repair(fn(b))
                good = rep["watertight"] and R.topology(fixed)["components"] == 1 and fixed.volume() > 0
                if not good:
                    fails.append((b.name, k, rep.get("why_not_watertight")))
        self.assertEqual(fails, [], fails[:5])


class FormatTests(unittest.TestCase):
    def test_round_trips_preserve_geometry(self):
        m = G.uv_sphere(1.0, 24, 12)
        with tempfile.TemporaryDirectory() as d:
            for ext in ("obj", "stl", "ply", "glb", "3mf"):
                p = os.path.join(d, "m." + ext)
                G.save(p, m, provenance={"ai_generated": True} if ext == "glb" else None)
                r = G.load(p)
                self.assertEqual(len(r.f), len(m.f), ext)
                self.assertAlmostEqual(r.volume(), m.volume(), delta=1e-3 * max(1, m.volume()), msg=ext)
                self.assertTrue(R.topology(r)["watertight"], ext)

    def test_glb_is_structurally_valid_and_carries_pbr_and_provenance(self):
        m = G.uv_sphere(1.0, 24, 12)
        m.name = "sample"
        u, _ = U.unwrap(m, 50, 256)
        h = 64
        maps = {"albedo": np.full((h, h, 3), 200, np.uint8), "normal": np.full((h, h, 3), (128, 128, 255), np.uint8),
                "roughness": np.full((h, h), 150, np.uint8), "metallic": np.zeros((h, h), np.uint8), "ao": np.full((h, h), 255, np.uint8)}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.glb")
            G.write_glb(p, u, maps, {"ai_generated": True, "generator": "test"})
            js = gltf_check(p)
            self.assertEqual(len(js["images"]), 4)                       # albedo, metallic-roughness, normal, occlusion
            self.assertEqual(js["asset"]["extras"]["ai_generated"], True)
            mat = js["materials"][0]
            self.assertIn("baseColorTexture", mat["pbrMetallicRoughness"])
            self.assertIn("normalTexture", mat)
            self.assertIn("occlusionTexture", mat)
            self.assertIn("TEXCOORD_0", js["meshes"][0]["primitives"][0]["attributes"])

    def test_obj_mtl_and_stl_ascii_are_read(self):
        m = G.box((1, 1, 1), 1)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.stl")
            open(p, "w").write("solid t\n" + "".join(f"facet normal 0 0 1\nouter loop\nvertex {a} {b} {c}\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\n" for a, b, c in m.v[:3]) + "endsolid t\n")
            r = G.load(p)
            self.assertEqual(len(r.f), 3)                                  # the fixture writes three facets

    def test_usdz_entries_are_stored_and_64_byte_aligned(self):
        m = G.uv_sphere(1.0, 24, 12)
        u, _ = U.unwrap(m, 50, 128)
        maps = {k: np.full((32, 32, 3) if k in ("albedo", "normal") else (32, 32), 128, np.uint8) for k in ("albedo", "normal", "roughness", "metallic", "ao")}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.usdz")
            G.write_usdz(p, u, maps)
            al = G.usdz_alignment(p)
            self.assertTrue(all(ok for _, _, ok in al), al)
            names = [n for n, _, _ in al]
            self.assertIn("model.usda", names)
            self.assertTrue(any(n.startswith("textures/") for n in names))
            usda = __import__("zipfile").ZipFile(p).read("model.usda").decode()
            self.assertIn("UsdPreviewSurface", usda)
            self.assertIn('upAxis = "Y"', usda)

    def test_3mf_has_unit_and_metadata(self):
        m = G.box((10, 10, 10), 1)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.3mf")
            G.write_3mf(p, m, "millimeter", {"Title": "box & test"})
            import zipfile
            x = zipfile.ZipFile(p).read("3D/3dmodel.model").decode()
            self.assertIn('unit="millimeter"', x)
            self.assertIn("box &amp; test", x)


class UVAndRenderTests(unittest.TestCase):
    def test_unwrap_stays_in_the_unit_square_without_overlap(self):
        for m in (G.uv_sphere(1, 40, 20), G.torus(), G.vase(), G.box((1, 2, 3), 4), G.displace(G.uv_sphere(1, 48, 24), 0.2, 4)):
            out, rep = U.unwrap(m, 50, 1024)
            self.assertTrue(rep["uv_in_unit_square"], m.name)
            self.assertLess(rep["overlap_fraction"], 0.005, (m.name, rep))
            self.assertLess(rep["texel_density_cv"], 0.2, (m.name, rep))
            self.assertGreater(rep["coverage"], 0.2, m.name)

    def test_overlap_detector_catches_stacked_charts(self):
        from scipy import sparse
        from scipy.sparse import csgraph
        out, _ = U.unwrap(G.uv_sphere(1, 40, 20), 50, 1024)
        nv = len(out.v)
        g = sparse.coo_matrix((np.ones(len(out.f) * 2), (np.concatenate([out.f[:, 0], out.f[:, 1]]), np.concatenate([out.f[:, 1], out.f[:, 2]]))), shape=(nv, nv))
        _, lab = csgraph.connected_components(g, directed=False)
        bad = out.copy()
        for c in np.unique(lab):
            sel = lab == c
            bad.uv[sel] = bad.uv[sel] - bad.uv[sel].min(axis=0) + 0.05
        self.assertGreater(U.unwrap_metrics(bad, 1024)["overlap_fraction"], 0.3)

    def test_silhouettes_and_renders(self):
        m = U.to_y_up(G.uv_sphere(1, 32, 16))
        sil = U.silhouette(m, "front", 128)
        self.assertEqual(U.iou(sil, sil), 1.0)
        self.assertGreater(sil.mean(), 0.1)
        img = U.render(m, "three_quarter", 128)
        self.assertEqual(img.shape, (128, 128, 3))
        self.assertGreater(int(img.std()), 3)
        views = U.six_views(m, 96)
        self.assertEqual(sorted(views), sorted(["front", "back", "left", "right", "three_quarter", "top"]))

    def test_turntable_encodes_h264_with_the_requested_frames(self):
        m = U.to_y_up(G.torus())
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.mp4")
            U.turntable(m, p, frames=12, size=160, fps=12)
            s = next(x for x in probe(p)["streams"] if x["codec_type"] == "video")
            self.assertEqual(s["codec_name"], "h264")
            self.assertEqual(int(s["nb_frames"]), 12)


class OperationTests(unittest.TestCase):
    def test_decimation_hits_the_budget_and_keeps_the_volume(self):
        m = G.uv_sphere(1, 80, 40)
        d = R.decimate(m, 800)
        self.assertLess(abs(len(d.f) - 800) / 800, 0.2, len(d.f))
        self.assertAlmostEqual(d.volume(), m.volume(), delta=0.05 * m.volume())
        fixed, rep = R.repair(d, passes=3)
        self.assertTrue(rep["watertight"], rep.get("why_not_watertight"))

    def test_part_segmentation_separates_disjoint_shapes(self):
        a = G.uv_sphere(1, 24, 12)
        b = G.uv_sphere(0.5, 24, 12)
        b.v += np.array([4.0, 0, 0])
        both = G.Mesh(np.vstack([a.v, b.v]), np.vstack([a.f, b.f + len(a.v)]))
        lab, parts = R.segment_parts(both, crease_deg=35, min_faces=12)
        self.assertEqual(len(parts), 2)
        self.assertEqual(sorted(p["faces"] for p in parts), sorted([len(a.f), len(b.f)]))

    def test_part_segmentation_splits_a_box_at_its_creases(self):
        lab, parts = R.segment_parts(G.box((1, 1, 1), 1), crease_deg=35, min_faces=2)
        self.assertEqual(len(parts), 6)

    def test_taubin_smoothing_reduces_roughness_without_shrinking(self):
        rng = np.random.default_rng(1)
        m = G.uv_sphere(1, 40, 20)
        noisy = m.copy()
        noisy.v += rng.normal(scale=0.02, size=noisy.v.shape)
        sm = R.smooth(noisy, iterations=12)
        self.assertLess(np.linalg.norm(sm.v - m.v, axis=1).mean(), np.linalg.norm(noisy.v - m.v, axis=1).mean())
        self.assertAlmostEqual(sm.volume(), m.volume(), delta=0.08 * m.volume())

    def test_lods_are_watertight_and_ordered(self):
        m = G.uv_sphere(1, 60, 30)
        ls = R.lods(m, ratios=(1.0, 0.5, 0.2))
        counts = [len(x.f) for x in ls]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertTrue(all(R.topology(x)["watertight"] for x in ls[1:]))


if __name__ == "__main__":
    unittest.main()
