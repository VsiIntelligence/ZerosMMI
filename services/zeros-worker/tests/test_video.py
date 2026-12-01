"""Video and studio pipelines. Run: python3 -m unittest tests.test_video -v"""
import asyncio
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import probe
from zeros_worker.pipelines import video as V
from zeros_worker.pipelines.base import BadParams
from zeros_worker.service import Service


def run(coro):
    return asyncio.run(coro)


class ParamTests(unittest.TestCase):
    def test_validation(self):
        for bad in ({}, {"prompt": "x", "aspect": "4:3"}, {"prompt": "x", "fps": 25}, {"prompt": "x", "formats": ["avi"]}, {"prompt": "x", "music": "upload"},
                    {"prompt": "x", "shots": []}, {"prompt": "x", "shots": [{"camera": "dolly"}]}, {"prompt": "x", "resolution": "4k"}):
            with self.assertRaises(BadParams, msg=str(bad)):
                V.parse_params(bad)
        p = V.parse_params({"prompt": "x", "formats": ["gif"]})
        self.assertEqual(p["formats"], ["mp4", "gif"])

    def test_frame_sizes_are_even_and_match_the_aspect(self):
        self.assertEqual(V.frame_size("16:9", "360p"), (640, 360))
        self.assertEqual(V.frame_size("9:16", "360p"), (360, 640))
        self.assertEqual(V.frame_size("1:1", "720p"), (720, 720))
        for a in V.ASPECTS:
            for r in V.RESOLUTIONS:
                w, h = V.frame_size(a, r)
                self.assertEqual((w % 2, h % 2), (0, 0))

    def test_planned_film_length_matches_the_request(self):
        p = V.parse_params({"prompt": "Sunrise over hills. A river runs. Birds return.", "duration_s": 20, "fps": 24})
        shots = V.plan_shots(p, 24)
        self.assertGreaterEqual(len(shots), 2)
        self.assertLess(abs(V.film_seconds(shots, 24) - 20), 0.1)

    def test_dissolve_arithmetic(self):
        sh = [{"seconds": 2.0}, {"seconds": 2.0}, {"seconds": 2.0}]
        self.assertAlmostEqual(V.film_seconds(sh, 24), 6.0 - 2 * V.TRANSITION_S, places=3)
        self.assertEqual(V.frames_for(1.0, 24), 24)
        self.assertGreaterEqual(V.frames_for(0.1, 24), 2 * 12)                    # a shot is never shorter than its two dissolves


class RenderTests(unittest.TestCase):
    def test_camera_moves_are_smooth_and_directional(self):
        s0, fx0, _ = V.camera_window("push", 0.0)
        s1, _, _ = V.camera_window("push", 1.0)
        self.assertGreater(s0, s1)                                                 # push zooms in: the visible window shrinks
        _, fx_start, _ = V.camera_window("pan_left", 0.0)
        _, fx_end, _ = V.camera_window("pan_left", 1.0)
        self.assertGreater(fx_start, fx_end)
        self.assertEqual(V.camera_window("static", 0.3)[1:], (0.5, 0.5))

    def test_keyframes_are_deterministic_and_seed_dependent(self):
        a = V.procedural_key(320, 180, 5)
        b = V.procedural_key(320, 180, 5)
        c = V.procedural_key(320, 180, 6)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, c))
        self.assertEqual(a.shape, (180, 320, 3))

    def test_green_screen_is_replaced_and_the_subject_kept(self):
        fg = np.zeros((120, 160, 3), np.uint8)
        fg[:] = (0, 200, 0)                                                        # BGR green
        cv2.rectangle(fg, (50, 30), (110, 90), (30, 30, 200), -1)                  # red-ish subject
        bg = np.zeros_like(fg)
        bg[:] = (200, 60, 20)
        out = V.chroma_composite(fg, bg)
        self.assertTrue(np.all(np.abs(out[5, 5].astype(int) - np.array([200, 60, 20])) <= 12))     # background corner replaced
        self.assertGreater(out[60, 80, 2], 150)                                                    # subject kept (red channel high)

    def test_lut_and_subtitles_have_the_formats_the_tools_read(self):
        with tempfile.TemporaryDirectory() as d:
            lut = os.path.join(d, "g.cube")
            V.write_lut(lut, "mono")
            lines = [l for l in open(lut).read().splitlines() if l and not l.startswith(("TITLE", "LUT"))]
            self.assertEqual(len(lines), 17 ** 3)
            r, g, b = map(float, lines[1000].split())
            self.assertAlmostEqual(r, g, places=5)
            self.assertAlmostEqual(g, b, places=5)
            srt = os.path.join(d, "s.srt")
            V.write_srt(srt, [{"text": "one", "seconds": 2.0}, {"text": "two", "seconds": 2.0}], 24)
            txt = open(srt).read()
            self.assertIn("00:00:00,000 --> 00:00:01,500", txt)                    # a cue ends where its dissolve begins
            self.assertIn("00:00:01,500 --> 00:00:03,500", txt)                    # the next cue starts there

    def test_camera_render_produces_the_requested_frame_count(self):
        key = V.procedural_key(400, 225, 3)
        frames = list(V.render_frames(key, "pull", 30, 320, 180))
        self.assertEqual(len(frames), 30)
        self.assertEqual(frames[0].shape, (180, 320, 3))


class FilmTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.svc = Service(self.tmp.name, env={})
        self.addCleanup(self.svc.store.close)

    def job(self, kind, params, timeout=250):
        async def go():
            j = self.svc.scheduler.submit(kind, params, use_cache=False)
            return await self.svc.scheduler.wait(j["id"], timeout)
        return run(go())

    def test_two_shot_film_is_final_with_measured_audio_and_sync(self):
        done = self.job("video", {"prompt": "Sunrise over hills. Birds return.", "duration_s": 4, "resolution": "360p", "grade": "warm", "formats": ["mp4", "gif"], "seed": 4})
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        self.assertEqual(r["qa"]["frames"]["written"], r["qa"]["frames"]["expected"])
        m = r["qa"]["measured"]
        self.assertEqual((m["width"], m["height"], m["fps"]), (640, 360, 24.0))
        self.assertLess(abs(m["duration_s"] - r["timeline"]["film_seconds"]), 0.1)
        self.assertLess(abs(m["av_offset_ms"]), 80)
        self.assertLessEqual(m["true_peak_dbtp"], -1.0)
        self.assertAlmostEqual(m["loudness_lufs"], -14.0, delta=1.0)
        self.assertIn("gif", r["assets"])
        self.assertIn("mp4", r["assets"])
        tags = probe(self.svc.store.get_asset(r["assets"]["mp4"])["path"])["format"].get("tags", {})
        self.assertIn("AI-generated", tags.get("comment", ""))
        self.assertIsNone(r["qa"]["checks"]["identity_drift"]["pass"])           # not measured, and reported as such
        self.assertIsNone(r["qa"]["checks"]["lip_sync"]["pass"])

    def test_motion_qa_retries_are_counted_and_a_failing_film_is_a_draft(self):
        old = V.JITTER_LIMIT
        V.JITTER_LIMIT = -1.0                                                     # every proxy fails
        try:
            p = V.parse_params({"prompt": "One. Two.", "duration_s": 4, "resolution": "360p", "seed": 2})
            shots = V.plan_shots(p, 24)
            extras = {"resolve_upload": self.svc.resolve_upload, "image_forge": None, "workdir": self.tmp.name, "notes": []}
            q = V.qa_shot(shots[0], extras)
            self.assertFalse(q["passed"])
            self.assertEqual(q["retries"], V.SHOT_RETRIES)
            self.assertEqual(len(q["tries"]), V.SHOT_RETRIES + 1)
        finally:
            V.JITTER_LIMIT = old

    def test_uploaded_keyframes_and_region_removal_and_background_swap(self):
        pic = np.zeros((90, 160, 3), np.uint8)
        pic[:, :80] = (40, 160, 230)
        pic[:, 80:] = (230, 80, 40)
        ok, buf = cv2.imencode(".png", pic)
        up = self.svc.save_upload(buf.tobytes(), "pic.png")
        ok2, buf2 = cv2.imencode(".png", np.full((90, 160, 3), (0, 255, 0), np.uint8))
        green = self.svc.save_upload(buf2.tobytes(), "green.png")
        ok3, buf3 = cv2.imencode(".png", np.full((90, 160, 3), (250, 250, 250), np.uint8))
        bg = self.svc.save_upload(buf3.tobytes(), "bg.png")
        extras = {"resolve_upload": self.svc.resolve_upload, "image_forge": None, "workdir": self.tmp.name, "notes": []}
        s_up = {"idx": 0, "seconds": 2, "camera": "static", "seed": 1, "upload_id": up["upload_id"], "text": "", "colour": None, "region": None}
        key, src = V.keyframe(s_up, 160, 90, extras)
        self.assertEqual(src, "upload")
        s_reg = dict(s_up, region={"box": [0.0, 0.0, 0.5, 0.5]})
        key2, src2 = V.keyframe(s_reg, 160, 90, extras)
        self.assertIn("region removed", src2)
        self.assertFalse(np.array_equal(key, key2))
        s_bg = {"idx": 0, "seconds": 2, "camera": "static", "seed": 1, "green_upload_id": green["upload_id"], "background_upload_id": bg["upload_id"], "text": "", "colour": None, "region": None}
        key3, src3 = V.keyframe(s_bg, 160, 90, extras)
        self.assertEqual(src3, "green-screen composite")
        self.assertGreater(float(key3.mean()), 200)                               # the white background replaced the green screen

    def test_post_processing_changes_the_measured_output(self):
        done = self.job("video", {"prompt": "Light moves across water. Reeds bend in the wind.", "duration_s": 3, "resolution": "360p", "aspect": "16:9", "seed": 5,
                                  "interpolate_fps": 48, "upscale_height": 720, "deflicker": True, "stabilise": True, "formats": ["mp4"]}, timeout=280)
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        m = r["qa"]["measured"]
        self.assertEqual((m["width"], m["height"]), (1280, 720))
        self.assertAlmostEqual(m["fps"], 48.0, places=2)
        self.assertLess(abs(m["duration_s"] - r["timeline"]["film_seconds"]), 0.1)

    def test_invalid_post_processing_is_refused(self):
        with self.assertRaises(BadParams):
            V.parse_params({"prompt": "x", "interpolate_fps": 30})
        with self.assertRaises(BadParams):
            V.parse_params({"prompt": "x", "upscale_height": 4320})

    def test_timeline_edits_validate_and_keep_unchanged_shots_identical(self):
        done = self.job("video", {"prompt": "Dawn. Noon.", "duration_s": 4, "resolution": "360p", "seed": 9, "formats": ["mp4"]})
        self.assertEqual(done["state"], "done", done.get("error"))
        tl = done["result"]["timeline"]
        async def go(ops):
            j = self.svc.scheduler.submit("video_edit", {"timeline": tl, "ops": ops}, use_cache=False)
            return await self.svc.scheduler.wait(j["id"], 250)
        e = run(go([{"op": "camera", "shot": 1, "camera": "pull"}]))
        self.assertEqual(e["state"], "done", e.get("error"))
        self.assertTrue(e["result"]["edit"]["unchanged_keyframes_identical"])
        self.assertEqual(e["result"]["edit"]["changed_shots"], [1])
        self.assertEqual(run(go([{"op": "fly", "shot": 0}]))["state"], "failed")
        self.assertEqual(run(go([{"op": "trim", "shot": 9, "seconds": 2}]))["state"], "failed")
        self.assertEqual(run(go([{"op": "region", "shot": 0, "box": [0, 0, 2, 2]}]))["state"], "failed")

    def test_image_command_backend_runs_only_when_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "img.py")
            open(script, "w").write("import sys, numpy as np, cv2\nout = sys.argv[-1]\nimg = np.zeros((int(sys.argv[sys.argv.index('--h') + 1]), int(sys.argv[sys.argv.index('--w') + 1]), 3), np.uint8)\nimg[:] = (90, 30, 200)\ncv2.imwrite(out, img)\n")
            cmd = f"{sys.executable} {script} --w {{w}} --h {{h}} --seed {{seed}} --out {{out}}"
            allowed = Service(os.path.join(d, "a"), env={"ZEROS_WORKER_IMAGE_CMD": cmd, "ZEROS_WORKER_IMAGE_MODEL": "z-image-turbo", "ZEROS_COMMERCIAL_SAFE": "1"})
            self.addCleanup(allowed.store.close)
            self.assertIsNone(allowed.image_forge)                                # z-image-turbo is not verified: refused
            self.assertTrue(any("keyframes" in x for x in allowed.degraded))
            plain = Service(os.path.join(d, "b"), env={"ZEROS_WORKER_IMAGE_CMD": cmd, "ZEROS_WORKER_IMAGE_MODEL": "z-image-turbo"})
            self.addCleanup(plain.store.close)
            self.assertEqual(plain.image_forge.name, "command:z-image-turbo")
            pic = plain.image_forge.picture("a hill", 3, 160, 90, d)
            self.assertEqual(pic.shape, (90, 160, 3))
            self.assertEqual(int(pic[0, 0, 0]), 90)                               # the command wrote (90, 30, 200) as BGR, so blue is 90

    def test_studio_music_video_is_final_and_section_aligned(self):
        done = self.job("studio", {"prompt": "a night drive through neon rain", "genre": "synthwave", "duration_s": 12, "resolution": "360p", "formats": ["mp4"], "seed": 21})
        self.assertEqual(done["state"], "done", done.get("error"))
        r = done["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        names = [s["name"] for s in r["studio"]["sections"]]
        self.assertEqual(names[0], "intro")
        self.assertIn("chorus", names)
        self.assertLess(abs(r["qa"]["measured"]["duration_s"] - r["studio"]["film_seconds"]), 0.1)
        self.assertIn("song", r["studio"])
        self.assertTrue(r["studio"]["note"].startswith("the film is the song"))


if __name__ == "__main__":
    unittest.main()
