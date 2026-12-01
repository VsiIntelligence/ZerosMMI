"""3D Model pipeline: parameters, plan critique, realisation, bake, reference IoU, edits, uploads, print gate, exports, command backend.
Run: python3 -m unittest tests.test_threed -v"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
import zipfile

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import probe
from test_geometry import gltf_check
from zeros_worker.geometry import bake as B
from zeros_worker.geometry import mesh as G
from zeros_worker.geometry import uv as U
from zeros_worker.pipelines import threed as T
from zeros_worker.pipelines.base import BadParams
from zeros_worker.service import Service


def run(coro):
    return asyncio.run(coro)


class ParamTests(unittest.TestCase):
    def test_subjects_are_detected_from_the_prompt(self):
        cases = {"a blue ceramic vase": "vase", "a coffee mug": "cup", "a table lamp": "lamp", "a glass bottle": "bottle", "a stone column": "column",
                 "a golden ring": "ring", "a sculpted creature": "blob", "": "blob"}
        for prompt, want in cases.items():
            self.assertEqual(T.subject_of(prompt), want, prompt)
        self.assertEqual(T.colour_of("a red vase with #1a2b3c trim"), "#c0392b")

    def test_validation_rejects_bad_input_with_a_reason(self):
        for bad in ({}, {"prompt": "x", "use_case": "cinema"}, {"prompt": "x", "subject": "dragon"}, {"prompt": "x", "polygon_budget": 10},
                    {"prompt": "x", "material": "gold leaf"}, {"prompt": "x", "texture": "4096"}, {"prompt": "x", "dims": {"wings": 1}}):
            with self.assertRaises(BadParams, msg=str(bad)):
                T.parse_params(bad)
        ok = T.parse_params({"prompt": "a vase", "use_case": "print"})
        self.assertTrue(ok["print"])
        self.assertEqual(ok["budget"], T.USE_BUDGET["print"])
        self.assertEqual(T.parse_params({"prompt": "a vase"})["material"], "glaze")


class BriefTests(unittest.TestCase):
    def test_print_critique_raises_the_height_when_features_are_too_thin(self):
        p = T.parse_params({"prompt": "a golden ring", "use_case": "print", "height_mm": 5, "wall_mm": 1.2})
        brief = T.make_brief(p, {}, None)
        issues, revised = T.critique_brief(brief, p)
        self.assertIsNotNone(revised)
        self.assertGreater(revised, 5)
        self.assertTrue(any("height raised" in i for i in issues))

    def test_plan_passes_when_features_are_thick_enough(self):
        p = T.parse_params({"prompt": "a small vase", "use_case": "print", "height_mm": 100, "wall_mm": 1.2})
        issues, revised = T.critique_brief(T.make_brief(p, {}, None), p)
        self.assertIsNone(revised)
        self.assertEqual(issues, ["plan checks passed"])

    def test_brief_lists_risks_honestly(self):
        p = T.parse_params({"prompt": "a sculpted creature"})
        b = T.make_brief(p, {}, None)
        self.assertTrue(any("placeholder" in r for r in b["risks"]))
        self.assertIn("topology_plan", b)


class RealiseTests(unittest.TestCase):
    def test_vase_is_watertight_within_budget_with_a_full_pbr_set(self):
        p = T.parse_params({"prompt": "a vase", "texture": "512"})
        parts = T.procedural_parts("vase", {}, p["seed"] % 3)
        st = T.initial_state([x.name for x in parts], None)
        meshes = [T.effective(x.mesh, s, T.MATERIALS["glaze"]["albedo"]) for x, s in zip(parts, st)]
        real = T.realise(meshes, p, p["seed"])
        self.assertTrue(real["rep_low"]["after"]["watertight"])
        self.assertLessEqual(len(real["low"].f), p["budget"] * 1.05)
        self.assertEqual(sorted(real["maps"]), ["albedo", "ao", "metallic", "normal", "roughness"])
        self.assertLess(real["uv"]["overlap_fraction"], 0.01)
        ev = T.evaluate(real, p, None)
        self.assertTrue(ev["passes"], ev["failed"])
        self.assertIsNone(ev["checks"]["silhouette_iou"]["pass"])                 # not measured without a reference

    def test_decimation_path_meets_a_small_budget(self):
        p = T.parse_params({"prompt": "a sculpted creature", "polygon_budget": 500, "texture": "512"})
        meshes = [T.effective(T.procedural_parts("blob", {}, 1)[0].mesh, T.initial_state(["blob"], None)[0], (200, 200, 200))]
        real = T.realise(meshes, p, 1)
        self.assertLessEqual(len(real["low"].f), 500)
        self.assertTrue(real["rep_low"]["after"]["watertight"])

    def test_flat_faces_bake_to_the_neutral_normal(self):
        box = G.box((1, 1, 1), 1)
        low, _ = U.unwrap(box, 50, 256)
        maps, info = B.bake_maps(low, box, 256, T.MATERIALS["matte"], pad_px=2)
        n = maps["normal"].reshape(-1, 3).astype(int)
        neutral = np.all(np.abs(n - np.array([128, 128, 255])) <= 3, axis=1)
        self.assertGreater(float(neutral.mean()), 0.85)                          # the rest is the documented edge effect of nearest-face transfer
        self.assertIn("approximate", info["normal_method"])

    def test_silhouette_comparison_ignores_scale_and_position(self):
        a = np.zeros((256, 256), bool)
        cv2.ellipse(a.view(np.uint8), (128, 128), (60, 110), 0, 0, 360, 1, -1)
        big = np.zeros((520, 320), np.uint8)                                  # large enough that the ellipse is not clipped
        cv2.ellipse(big, (160, 260), (120, 220), 0, 0, 360, 1, -1)
        na, nb = T.normalize_mask(a), T.normalize_mask(big.astype(bool))
        self.assertGreater(U.iou(na, nb), 0.9)


class JobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.svc = Service(self.tmp.name, env={})
        self.addCleanup(self.svc.store.close)

    def job(self, kind, params, timeout=200):
        async def go():
            j = self.svc.scheduler.submit(kind, params, use_cache=False)
            return await self.svc.scheduler.wait(j["id"], timeout)
        return run(go())

    def test_product_vase_delivers_every_format_and_metadata(self):
        done = self.job("model3d", {"prompt": "a blue ceramic vase", "use_case": "product", "seed": 3, "texture": 512, "candidates": 1})
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        self.assertEqual(set(r["assets"]), {"glb", "obj", "usdz", "qa_views", "qa_turntable", "report"})
        glb = self.svc.store.get_asset(r["assets"]["glb"])["path"]
        js = gltf_check(glb)
        self.assertEqual(len(js["images"]), 4)
        self.assertTrue(js["asset"]["extras"]["ai_generated"])
        self.assertIn("unsigned", js["asset"]["extras"]["c2pa"])
        obj = self.svc.store.get_asset(r["assets"]["obj"])["path"]
        names = zipfile.ZipFile(obj).namelist()
        self.assertEqual(sorted(names), sorted(["model.obj", "model.mtl", "albedo.png", "normal.png", "roughness.png", "metallic.png", "ao.png"]))
        usdz = self.svc.store.get_asset(r["assets"]["usdz"])["path"]
        self.assertTrue(all(ok for _, _, ok in G.usdz_alignment(usdz)))
        tt = self.svc.store.get_asset(r["assets"]["qa_turntable"])["path"]
        self.assertEqual(next(s for s in probe(tt)["streams"] if s["codec_type"] == "video")["codec_name"], "h264")
        rep = json.load(open(self.svc.store.get_asset(r["assets"]["report"])["path"]))
        self.assertEqual(rep["status"], "final")
        self.assertIn("brief", rep)
        self.assertGreater(rep["triangles"], 100)
        meta = self.svc.store.get_asset(r["assets"]["glb"])["meta"]
        self.assertEqual(meta["subject"], "vase")

    def test_print_vase_exports_stl_and_3mf_in_millimetres(self):
        done = self.job("model3d", {"prompt": "a small vase", "use_case": "print", "height_mm": 100, "seed": 4, "texture": 512, "candidates": 1})
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        self.assertIn("stl", r["assets"])
        self.assertIn("3mf", r["assets"])
        self.assertTrue(r["critic"]["checks"]["print_wall_mm"]["pass"], r["critic"]["checks"]["print_wall_mm"])
        ext = r["critic"]["checks"]["print_fits_build_volume"]["value"]
        self.assertAlmostEqual(ext[2], 100.0, delta=0.5)                       # the height the user asked for
        x = zipfile.ZipFile(self.svc.store.get_asset(r["assets"]["3mf"])["path"]).read("3D/3dmodel.model").decode()
        self.assertIn('unit="millimeter"', x)
        stl = open(self.svc.store.get_asset(r["assets"]["stl"])["path"], "rb").read()
        self.assertEqual(len(stl), 84 + 50 * int.from_bytes(stl[80:84], "little"))

    def test_print_union_merges_a_handle_into_one_piece(self):
        done = self.job("model3d", {"prompt": "a coffee mug", "use_case": "print", "height_mm": 100, "seed": 2, "texture": 512, "candidates": 1})
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertTrue(r["critic"]["checks"]["print_single_piece"]["pass"], r["critic"]["checks"]["print_single_piece"])
        self.assertIn("print_wall_mm", r["critic"]["checks"])
        rep = json.load(open(self.svc.store.get_asset(r["assets"]["report"])["path"]))

    def test_disjoint_parts_are_refused_even_after_the_union(self):
        a = G.uv_sphere(0.05, 24, 12, "a")
        b = G.uv_sphere(0.05, 24, 12, "b")
        b.v += np.array([0.5, 0, 0])
        p = T.parse_params({"prompt": "two beads", "use_case": "print", "height_mm": 40, "texture": "512"})
        real = T.realise([a, b], p, 1, union_ok=True)
        real["print_scale"] = T._print_scale(real["high"], p)
        ev = T.evaluate(real, p, None)
        self.assertFalse(ev["checks"]["print_single_piece"]["pass"])
        self.assertEqual(ev["checks"]["print_single_piece"]["value"], 2)

    def test_reference_picture_is_scored_by_silhouette(self):
        seed = 3
        parts = T.procedural_parts("vase", {}, seed % 3)
        st = T.initial_state([x.name for x in parts], None)
        meshes = [T.effective(x.mesh, s, T.MATERIALS["glaze"]["albedo"]) for x, s in zip(parts, st)]
        p = T.parse_params({"prompt": "a vase", "texture": "512"})
        real = T.realise(meshes, p, seed)
        sil = U.silhouette(U.to_y_up(real["low"]), "front", 256)
        rgba = np.dstack([np.full(sil.shape, 40, np.uint8)] * 3 + [(sil * 255).astype(np.uint8)])
        ok, buf = cv2.imencode(".png", rgba)
        up = self.svc.save_upload(buf.tobytes(), "reference.png")
        done = self.job("model3d", {"prompt": "a vase", "image_upload_id": up["upload_id"], "seed": seed, "texture": 512, "candidates": 1})
        self.assertEqual(done["state"], "done", done.get("error"))
        c = done["result"]["critic"]["checks"]["silhouette_iou"]
        self.assertTrue(c["pass"])
        self.assertGreater(c["value"], 0.9)

    def test_edits_change_only_the_named_part_and_keep_its_geometry(self):
        base = self.job("model3d", {"prompt": "a coffee mug", "use_case": "product", "seed": 2, "texture": 512, "candidates": 1})
        self.assertEqual(base["state"], "done", base.get("error"))
        state = base["result"]["state"]
        async def go():
            j = self.svc.scheduler.submit("model3d_edit", {"state": state, "instruction": "make the handle red"}, use_cache=False)
            return await self.svc.scheduler.wait(j["id"], 200)
        edit = run(go())
        self.assertEqual(edit["state"], "done", edit.get("error"))
        e = edit["result"]["edit"]
        self.assertIn("body", e["unchanged_parts"])
        self.assertNotIn("handle", e["unchanged_parts"])
        self.assertTrue(e["unchanged_geometry_identical"])
        self.assertEqual(edit["result"]["state"]["parts_state"][1]["color"], "#c0392b")

    def test_taller_moves_the_top_of_the_vase(self):
        base = self.job("model3d", {"prompt": "a vase", "use_case": "product", "seed": 1, "texture": 512, "candidates": 1})
        before = base["result"]["critic"]
        async def go(instr):
            j = self.svc.scheduler.submit("model3d_edit", {"state": base["result"]["state"], "instruction": instr}, use_cache=False)
            return await self.svc.scheduler.wait(j["id"], 200)
        taller = run(go("make it taller"))
        self.assertEqual(taller["state"], "done", taller.get("error"))
        bounds = json.load(open(self.svc.store.get_asset(taller["result"]["assets"]["report"])["path"]))["bounds_units"]
        bounds0 = json.load(open(self.svc.store.get_asset(base["result"]["assets"]["report"])["path"]))["bounds_units"]
        self.assertAlmostEqual((bounds["max"][2] - bounds["min"][2]) / (bounds0["max"][2] - bounds0["min"][2]), 1.25, delta=0.02)
        bad = run(go("make it sparkly"))
        self.assertEqual(bad["state"], "failed")
        self.assertIn("could not map", bad["error"])

    def test_uploaded_mesh_is_repaired_segmented_and_budgeted(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "big.obj")
            G.write_obj(p, G.uv_sphere(1, 80, 40, "big"))
            up = self.svc.save_upload(open(p, "rb").read(), "big.obj")
            self.assertEqual(up["kind"], "obj")
            done = self.job("model3d", {"mesh_upload_id": up["upload_id"], "polygon_budget": 2000, "texture": 512})
            self.assertEqual(done["state"], "done", done.get("error"))
            r = done["result"]
            self.assertLessEqual(r["triangles"], 2000)
            self.assertEqual(r["status"], "final", r["failed_checks"])
            self.assertTrue(all(n.startswith("part-") for n in r["state"]["names"]))

    def test_command_backend_runs_when_configured_and_is_refused_when_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "gen.py")
            open(script, "w").write("import sys\nsys.path.insert(0, %r)\nfrom zeros_worker.geometry import mesh as G\nG.save(sys.argv[-1], G.box((1, 2, 3), 2))\n" % os.path.join(os.path.dirname(__file__), ".."))
            cmd = f"{sys.executable} {script} --prompt {{prompt}} --out {{out}}"
            ok_env = {"ZEROS_WORKER_3D_CMD": cmd.replace("{out}", "{out}"), "ZEROS_WORKER_3D_MODEL": "trellis-2-4b", "ZEROS_COMMERCIAL_SAFE": "1"}
            svc = Service(os.path.join(d, "a"), env=ok_env)
            self.addCleanup(svc.store.close)
            self.assertEqual(svc.forge3d.name, "command:trellis-2-4b")

            async def go():
                j = svc.scheduler.submit("model3d", {"prompt": "a box", "texture": 512, "candidates": 1}, use_cache=False)
                return await svc.scheduler.wait(j["id"], 200)
            done = run(go())
            self.assertEqual(done["state"], "done", done.get("error"))
            self.assertEqual(done["result"]["backend"], "command:trellis-2-4b")
            self.assertEqual(svc.store.get_asset(done["result"]["assets"]["glb"])["meta"]["models"], ["trellis-2-4b"])
            blocked_env = {"ZEROS_WORKER_3D_CMD": cmd, "ZEROS_WORKER_3D_MODEL": "hunyuan3d-2.1", "ZEROS_COMMERCIAL_SAFE": "1"}
            svc2 = Service(os.path.join(d, "b"), env=blocked_env)
            self.addCleanup(svc2.store.close)
            self.assertIsNone(svc2.forge3d)
            self.assertTrue(any("blocked by Commercial-safe mode" in x for x in svc2.degraded))


if __name__ == "__main__":
    unittest.main()
