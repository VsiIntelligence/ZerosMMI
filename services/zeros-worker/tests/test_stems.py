"""Stem separation: exact reconstruction, separation measured on synthetic material, and the job end to end.
Run: python3 -m unittest tests.test_stems -v"""
import asyncio
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from zeros_worker.dsp import stems as S
from zeros_worker.dsp import wavio
from zeros_worker.service import Service

FS = 48000


def material(seconds=3.0):
    t = np.arange(int(FS * seconds)) / FS
    tone = 0.3 * np.sin(2 * np.pi * 440 * t)                       # centred, sustained
    clicks = np.zeros_like(t)
    for k in range(int(seconds / 0.25)):
        clicks[int(k * 0.25 * FS): int(k * 0.25 * FS) + 60] = 0.8   # centred, percussive
    left_only = 0.2 * np.sin(2 * np.pi * 660 * t)                  # panned left
    L = tone + clicks + left_only
    R = tone + clicks
    return np.stack([L, R], 1), clicks, tone


class SeparationTests(unittest.TestCase):
    def test_both_decompositions_reconstruct_the_input_exactly(self):
        x, _, _ = material()
        H, P = S.hpss(x, FS)
        self.assertLess(float(np.max(np.abs(H + P - x))), 1e-6)
        mid, side = S.centre_side(x)
        self.assertLess(float(np.max(np.abs(np.stack([mid + side, mid - side], 1) - x))), 1e-12)

    def test_clicks_go_to_the_percussive_part_and_tones_to_the_harmonic_part(self):
        x, clicks, tone = material()
        H, P = S.hpss(x, FS)
        click_zone = np.abs(clicks) > 0
        steady = np.zeros(len(x), bool)
        steady[FS // 2: FS // 2 + FS] = True
        steady &= ~np.convolve(click_zone, np.ones(4800), "same").astype(bool)
        e_p_click = float(np.sum(P[click_zone, 0] ** 2))
        e_h_click = float(np.sum(H[click_zone, 0] ** 2))
        self.assertGreater(e_p_click, 2.0 * e_h_click, (e_p_click, e_h_click))
        e_h_steady = float(np.sum(H[steady, 0] ** 2))
        e_p_steady = float(np.sum(P[steady, 0] ** 2))
        self.assertGreater(e_h_steady, 2.0 * e_p_steady, (e_h_steady, e_p_steady))

    def test_a_centred_tone_leaves_the_side_and_a_panned_one_does_not(self):
        t = np.arange(FS * 2) / FS
        centred = np.stack([np.sin(2 * np.pi * 440 * t)] * 2, 1)
        _, side_c = S.centre_side(centred)
        self.assertLess(float(np.sum(side_c ** 2)) / float(np.sum(centred[:, 0] ** 2)), 0.01)
        panned = np.stack([np.sin(2 * np.pi * 660 * t), np.zeros_like(t)], 1)
        _, side_p = S.centre_side(panned)
        frac = float(np.sum(side_p ** 2)) / float(np.sum(panned[:, 0] ** 2 + panned[:, 1] ** 2) / 2)
        self.assertGreater(frac, 0.4)
        self.assertLess(frac, 1.1)


class JobTests(unittest.TestCase):
    def test_stems_job_returns_four_stems_and_exact_reconstruction(self):
        with tempfile.TemporaryDirectory() as d:
            svc = Service(os.path.join(d, "w"), env={})
            self.addCleanup(svc.store.close)
            x, _, _ = material(2.0)
            path = os.path.join(d, "mix.wav")
            wavio.write_wav(path, x, FS, 24)
            up = svc.save_upload(open(path, "rb").read(), "mix.wav")

            async def go():
                j = svc.scheduler.submit("stems", {"upload_id": up["upload_id"]}, use_cache=False)
                return await svc.scheduler.wait(j["id"], 120)
            done = asyncio.run(go())
            self.assertEqual(done["state"], "done", done.get("error"))
            r = done["result"]
            self.assertEqual(r["status"], "final")
            self.assertEqual(sorted(r["assets"]), ["centre", "harmonic", "percussive", "side"])
            rep = r["report"]
            self.assertLess(max(rep["reconstruction_error"].values()), 1e-6)
            self.assertIsNotNone(rep["stems"]["harmonic"]["lufs"])


if __name__ == "__main__":
    unittest.main()
