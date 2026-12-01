"""DSP: WAV I/O, loudness against ffmpeg, mastering targets, analysis and lyrics. Run: python3 -m unittest discover -s tests -v"""
import os
import subprocess
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import ebur128, probe, tmpdir, tone
from zeros_worker.backends import procedural_music as PM
from zeros_worker.dsp import analysis as A
from zeros_worker.dsp import loudness as L
from zeros_worker.dsp import lyrics as LY
from zeros_worker.dsp import master as M
from zeros_worker.dsp import wavio
from zeros_worker.pipelines.song import stitch


class WavTests(unittest.TestCase):
    def test_roundtrip_16_24_32_and_info_chunk(self):
        x = tone(1.0, 48000, 0.5)
        with tmpdir() as d:
            for bits, tol in ((16, 2e-4), (24, 2e-6), (32, 1e-8)):
                p = os.path.join(d, f"a{bits}.wav")
                wavio.write_wav(p, x, 48000, bits=bits, dither=False, info={"ICMT": "AI-generated test", "ISFT": "zeros"})
                y, fs = wavio.read_wav(p)
                self.assertEqual((fs, y.shape), (48000, x.shape))
                self.assertLess(float(np.max(np.abs(y - x))), tol, bits)
                self.assertEqual(wavio.read_info(p)["ICMT"], "AI-generated test")

    def test_ffmpeg_decodes_what_we_write_and_we_read_ffmpegs_float_wav(self):
        x = tone(1.5, 44100, 0.4)
        with tmpdir() as d:
            p = os.path.join(d, "a.wav")
            wavio.write_wav(p, x, 44100, bits=24)
            s = probe(p)["streams"][0]
            self.assertEqual((s["codec_name"], s["sample_rate"], s["channels"]), ("pcm_s24le", "44100", 2))
            self.assertAlmostEqual(float(probe(p)["format"]["duration"]), 1.5, places=2)
            f = os.path.join(d, "f.wav")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", p, "-c:a", "pcm_f32le", f], check=True)
            y, fs = wavio.read_wav(f)
            self.assertEqual(fs, 44100)
            self.assertLess(float(np.max(np.abs(y - x))), 1e-5)
            mp3 = os.path.join(d, "a.mp3")
            M.export_mp3(p, mp3, "192k", "AI-generated test")
            z, fs2 = wavio.read_any(mp3)
            self.assertEqual(z.shape[1], 2)
            self.assertIn("AI-generated", probe(mp3)["format"]["tags"].get("comment", ""))

    def test_dither_decorrelates_quantisation_noise(self):
        x = np.stack([0.001 * np.sin(2 * np.pi * 1000 * np.arange(48000) / 48000)] * 2, axis=1)
        with tmpdir() as d:
            a, b = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
            wavio.write_wav(a, x, 48000, 16, dither=False); wavio.write_wav(b, x, 48000, 16, dither=True)
            ya, _ = wavio.read_wav(a); yb, _ = wavio.read_wav(b)
            ea, eb = ya - x, yb - x
            self.assertGreater(abs(np.corrcoef(ea[:, 0], x[:, 0])[0, 1]), 0.1)          # undithered error follows the signal (distortion)
            self.assertLess(abs(np.corrcoef(eb[:, 0], x[:, 0])[0, 1]), 0.05)            # dithered error is noise


class LoudnessTests(unittest.TestCase):
    def test_matches_ffmpeg_ebur128_on_varied_signals(self):
        rng = np.random.default_rng(1)
        t = np.arange(48000 * 8) / 48000
        sigs = {
            "tones": (tone(8, 48000, 0.3), 48000),
            "gated noise": (np.stack([np.where(t < 4, 0.1 * rng.standard_normal(t.size), 0.0005 * rng.standard_normal(t.size))] * 2, axis=1), 48000),
            "hot": (np.stack([np.clip(0.9 * np.sin(2 * np.pi * 220 * t) + 0.3 * np.sin(2 * np.pi * 3300 * t), -1, 1)] * 2, axis=1), 48000),
            "mono 44.1k": (tone(8, 44100, 0.2, stereo=False, mod=False), 44100),
            "quiet": (tone(8, 48000, 0.01), 48000),
        }
        with tmpdir() as d:
            for name, (x, fs) in sigs.items():
                p = os.path.join(d, name.replace(" ", "_") + ".wav")
                wavio.write_wav(p, x, fs, 24, dither=False)
                ref_i, ref_tp = ebur128(p)
                y, f2 = wavio.read_wav(p)
                self.assertAlmostEqual(L.integrated_lufs(y, f2), ref_i, delta=0.12, msg=f"{name}: LUFS")
                self.assertAlmostEqual(L.true_peak_db(y, f2), ref_tp, delta=0.12, msg=f"{name}: true peak")

    def test_true_peak_sees_what_sample_peak_misses(self):
        fs = 48000
        n = np.arange(fs)
        x = np.sin(2 * np.pi * (fs / 4) * n / fs + np.pi / 4)            # samples sit at +-0.707 but the waveform between them reaches 1.0
        x = (x * 0.9 / 0.7071)[:, None]
        self.assertLess(L.sample_peak_db(x), -0.9)
        self.assertGreater(L.true_peak_db(x, fs), L.sample_peak_db(x) + 1.5)

    def test_silence_has_no_loudness(self):
        self.assertEqual(L.integrated_lufs(np.zeros((48000, 2)), 48000), -np.inf)


class MasterTests(unittest.TestCase):
    def sources(self):
        rng = np.random.default_rng(2)
        t = np.arange(48000 * 8) / 48000
        dyn = np.stack([0.12 * np.sin(2 * np.pi * 110 * t) * (1 + 0.5 * np.sin(2 * np.pi * 0.4 * t)) + 0.05 * rng.standard_normal(t.size) * (np.sin(2 * np.pi * 2 * t) > 0.6), 0.1 * np.sin(2 * np.pi * 165 * t)], axis=1)
        return {"quiet": (tone(8, 48000, 0.01), 48000), "dynamic": (dyn, 48000), "hot and clipped": (np.clip(tone(8, 48000, 1.6), -1, 1), 48000), "mono 44.1k": (tone(8, 44100, 0.2, stereo=False), 44100),
                "procedural song": (PM.render({"tempo": 110, "key": "D minor", "sections": PM.default_sections(8)}, 5)["mix"], 48000)}

    def test_reaches_minus_14_lufs_and_minus_1_dbtp_without_clipping_and_ffmpeg_agrees(self):
        with tmpdir() as d:
            for name, (x, fs) in self.sources().items():
                y, rep = M.master(x, fs)
                self.assertTrue(rep["reached_target"], f"{name}: {rep['after']} {rep['notes']}")
                self.assertAlmostEqual(rep["after"]["lufs"], -14.0, delta=0.3, msg=name)
                self.assertLessEqual(rep["after"]["true_peak_db"], -1.0 + 0.011, name)
                self.assertEqual(A.clipping(y)["runs"], 0, name)
                p = os.path.join(d, name.replace(" ", "_") + ".wav")
                M.export_wav(p, y, fs, "test")
                ref_i, ref_tp = ebur128(p)                                         # ffmpeg, not our own code, judges the exported file
                self.assertAlmostEqual(ref_i, -14.0, delta=0.4, msg=f"{name}: ffmpeg LUFS")
                self.assertLessEqual(ref_tp, -0.9, f"{name}: ffmpeg true peak {ref_tp}")

    def test_limiter_never_exceeds_its_ceiling(self):
        rng = np.random.default_rng(4)
        x = rng.standard_normal((48000 * 3, 2)) * 0.6
        for ceil in (-0.1, -1.0, -3.0):
            y, red = M.limit(x, 48000, ceil, 8.0)
            self.assertLessEqual(float(np.max(np.abs(y))), 10 ** (ceil / 20) + 1e-12)
            self.assertGreater(red, 0)

    def test_compressor_reduces_loud_parts_more_than_quiet_ones(self):
        fs = 48000
        t = np.arange(fs * 4) / fs
        x = (np.sin(2 * np.pi * 220 * t) * np.where(t < 2, 0.05, 0.8))[:, None]
        y, red = M.compress(x, fs, M.MasterSettings(comp_threshold_db=-24, comp_ratio=3.0))
        quiet_ratio = np.max(np.abs(y[: fs])) / np.max(np.abs(x[: fs]))
        loud_ratio = np.max(np.abs(y[3 * fs:])) / np.max(np.abs(x[3 * fs:]))
        self.assertGreater(quiet_ratio, 0.95)
        self.assertLess(loud_ratio, 0.7)
        self.assertGreater(red, 3.0)

    def test_silence_is_reported_not_boosted_into_noise(self):
        y, rep = M.master(np.zeros((48000, 2)), 48000)
        self.assertFalse(rep["reached_target"])
        self.assertIn("silent", rep["notes"][0])


class AnalysisTests(unittest.TestCase):
    def test_clipping_counts_runs_not_single_peaks(self):
        x = np.zeros((1000, 1)); x[100:110] = 1.0; x[500] = 1.0; x[700:703] = -1.0
        self.assertEqual(A.clipping(x)["runs"], 2)

    def test_glitches_found_in_smooth_audio_and_ignored_in_noise_and_drums(self):
        fs = 48000; t = np.arange(fs * 6) / fs; rng = np.random.default_rng(3)
        smooth = 0.3 * np.sin(2 * np.pi * 220 * t) + 0.2 * np.sin(2 * np.pi * 330 * t)
        clicked = smooth.copy()
        for p in (0.5, 1.7, 2.9, 4.1, 5.3):
            clicked[int(p * fs)] += 0.5
        drums = np.zeros_like(t)
        for b in range(12):
            s = int(b * 0.5 * fs); n = 4000
            drums[s:s + n] += rng.standard_normal(n) * np.exp(-np.arange(n) / 700) * 0.5
        self.assertEqual(A.glitches(smooth, fs)["count"], 0)
        self.assertEqual(A.glitches(clicked, fs)["count"], 5)
        self.assertEqual(A.glitches(0.1 * rng.standard_normal(t.size), fs)["count"], 0)
        self.assertEqual(A.glitches(smooth * 0.4 + drums, fs)["count"], 0)

    def test_tempo_and_key_of_rendered_songs(self):
        for tempo, key, seed in ((100, "A minor", 3), (124, "C major", 3), (84, "F# minor", 3), (110, "D minor", 7)):
            r = PM.render({"tempo": tempo, "key": key, "sections": PM.default_sections(16)}, seed)
            bpm = A.tempo_bpm(r["mix"], r["fs"])["bpm"]
            self.assertLess(abs(bpm - tempo) / tempo, 0.02, f"{key} {tempo}: {bpm}")
            self.assertGreaterEqual(A.key_adherence(r["mix"], r["fs"], key), 0.7, key)
            NN = A.NOTE_NAMES
            r0, m = key.split()
            away = f"{NN[(NN.index(r0) + 6) % 12]} {m}"
            self.assertLess(A.key_adherence(r["mix"], r["fs"], away), 0.3, f"{key} vs {away}")

    def test_silence_gaps(self):
        x = np.concatenate([np.sin(np.arange(48000) * 0.1) * 0.3, np.zeros(48000), np.sin(np.arange(48000) * 0.1) * 0.3])[:, None]
        gaps = A.silence_gaps(x, 48000)
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0][0], 1.0, delta=0.05)


class LyricsTests(unittest.TestCase):
    GOOD = "[Verse]\nThe kitchen light is humming low\nA coffee cup, the radio\nYour coat still hangs beside the door\nThe rain keeps writing on the floor\n\n[Chorus]\nNeon rain, neon rain\nWash the city clean again\nNeon rain, neon rain\nI will find you in the lane\n\n[Chorus]\nNeon rain, neon rain\nWash the city clean again"

    def test_lyric_match_is_one_minus_word_error_rate(self):
        ref = "neon rain wash the city clean again tonight"
        self.assertEqual(LY.lyric_match(ref, "Neon rain, wash the city clean again tonight!")["match"], 1.0)
        self.assertAlmostEqual(LY.lyric_match(ref, "neon rain wash the city clean again tomorrow")["match"], 0.875, places=3)
        self.assertEqual(LY.lyric_match(ref, "")["match"], 0.0)
        self.assertEqual(LY.lyric_match("[Chorus] hello (ooh) world", "hello world")["match"], 1.0)

    def test_rubric_rewards_hooks_imagery_and_flags_cliches_and_wrong_language(self):
        good = LY.rubric(self.GOOD, "en")
        self.assertTrue(good["passes"], good)
        self.assertGreater(good["scores"]["hook"], 0.6)
        self.assertEqual(good["hook_line"], "neon rain neon rain")
        bad = LY.rubric("[Verse]\nYou are my shining star and I will never let you go\nBroken heart, fire in my soul, set me free\nForever and ever until the end of time", "en")
        self.assertFalse(bad["passes"])
        self.assertTrue(any("clichés" in i for i in bad["issues"]))
        self.assertLess(bad["scores"]["originality"], 0.2)
        self.assertFalse(LY.rubric(self.GOOD, "ja")["passes"])
        self.assertTrue(LY.rubric("[Verse]\n夜の雨が街を洗う\n窓の外に光が揺れる\n君の声を思い出す\n静かな部屋で歌う\n\n[Chorus]\n雨よ降れ 雨よ降れ\n雨よ降れ 夜を洗え", "ja")["scores"]["language"] > 0.95)
        self.assertEqual(LY.rubric("", "en")["passes"], False)

    def test_lrc_roundtrip_and_timestamps_follow_the_vocal_windows(self):
        lines = ["one two three four", "five six seven eight", "nine ten eleven twelve", "thirteen fourteen fifteen sixteen"]
        timed = LY.spread_lines(lines, [(10.0, 20.0), (30.0, 40.0)])
        ts = [t for t, _ in timed]
        self.assertEqual(ts, sorted(ts))
        self.assertGreaterEqual(ts[0], 10.0)
        self.assertTrue(all(10 <= t < 20 or 30 <= t < 40 for t in ts), ts)
        back = LY.parse_lrc(LY.to_lrc(timed, "Title", "Artist"))
        self.assertEqual([b[1] for b in back], lines)
        for (t, _), (b, _) in zip(timed, back):
            self.assertAlmostEqual(t, b, places=2)


class StitchTests(unittest.TestCase):
    def test_crossfade_is_continuous_and_length_is_sum_minus_overlaps(self):
        fs = 48000
        t = np.arange(fs * 2) / fs
        a = np.stack([0.5 * np.sin(2 * np.pi * 220 * t)] * 2, axis=1)
        b = np.stack([0.5 * np.sin(2 * np.pi * 220 * t + 0.3)] * 2, axis=1)
        y = stitch([a, b, a], fs, 0.5)
        self.assertEqual(len(y), 3 * len(a) - 2 * int(0.5 * fs))
        self.assertLess(float(np.max(np.abs(np.diff(y[:, 0])))), 0.06)           # no jump at the seams
        self.assertLess(A.glitches(y, fs)["count"], 1)


if __name__ == "__main__":
    unittest.main()
