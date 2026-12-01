"""Song pipeline end to end: plan, lyrics, takes, ranking, quality gate, mastering and exports, section edits, mastering/analysis jobs, command backends."""
import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import ebur128, probe, tone
from zeros_worker.backends import command as C
from zeros_worker.dsp import analysis as A
from zeros_worker.dsp import lyrics as LY
from zeros_worker.dsp import wavio
from zeros_worker.hardware import Hardware
from zeros_worker.pipelines import song
from zeros_worker.pipelines.base import BadParams
from zeros_worker.registry import Registry
from zeros_worker.scheduler import STAGES
from zeros_worker.service import Service

REG = Registry.load()
LYRICS = TestLyrics = "[Verse]\nThe kitchen light is humming low\nA coffee cup, the radio\nYour coat still hangs beside the door\nThe rain keeps writing on the floor\n\n[Chorus]\nNeon rain, neon rain\nWash the city clean again\nNeon rain, neon rain\nI will find you in the lane"


class ParamTests(unittest.TestCase):
    def test_validation(self):
        ok = song.parse_params({"prompt": "a calm piano piece", "duration_s": 20, "key": "A minor"})
        self.assertEqual((ok["genre"], ok["takes"], ok["targets"]["lufs"]), ("pop", 4, -14.0))
        for bad in ({}, {"prompt": "x", "tempo": 300}, {"prompt": "x", "key": "H sharp"}, {"prompt": "x", "key": "A"}, {"prompt": "x", "genre": "polka-metal-9"}, {"prompt": "x", "structure": ["intro", "banana"]},
                    {"prompt": "x" * 3000}, {"prompt": "x", "duration_s": 9999}, {"prompt": "x", "takes": 0}, {"prompt": 5}):
            with self.assertRaises(BadParams, msg=str(bad)):
                song.parse_params(bad)
        self.assertEqual(song.parse_params({"prompt": "x", "max_mode": True, "takes": 2})["takes"], 6)

    def test_blueprint_follows_the_request_and_the_rules(self):
        p = song.parse_params({"prompt": "late night drive", "genre": "synthwave", "duration_s": 60, "tempo": 100, "key": "E minor"})
        bp = song.plan_blueprint(p, None, True)
        self.assertEqual((bp["tempo"], bp["key"]), (100.0, "E minor"))
        bar_s = 240 / 100
        self.assertLess(abs(sum(s["bars"] for s in bp["sections"]) * bar_s - 60), bar_s)
        self.assertEqual([s["name"] for s in bp["sections"]], song.DEFAULT_STRUCTURE)
        self.assertTrue(all(0 < s["energy"] <= 1 for s in bp["sections"]))
        self.assertTrue(all(s["vocals"] == (s["name"] in song.SUNG) for s in bp["sections"]))
        self.assertGreater(max(s["energy"] for s in bp["sections"] if s["name"] == "chorus"), max(s["energy"] for s in bp["sections"] if s["name"] == "intro"))
        inst = song.plan_blueprint(p, None, False)
        self.assertFalse(any(s["vocals"] for s in inst["sections"]))
        self.assertEqual(inst["vocal_direction"], "instrumental")
        again = song.plan_blueprint(p, None, True)
        self.assertEqual(json.dumps(bp, sort_keys=True), json.dumps(again, sort_keys=True))                # deterministic

    def test_a_language_model_may_colour_the_prose_but_never_the_tempo_key_or_sections(self):
        class Evil:
            def json(self, system, user, max_tokens=0):
                return {"hook_concept": "a chant of two words", "tempo": 999, "key": "Z major", "sections": [], "instrumentation": ["piano"] * 20}
        p = song.parse_params({"prompt": "x", "tempo": 120, "key": "C major"})
        bp = song.plan_blueprint(p, Evil(), False)
        self.assertEqual((bp["tempo"], bp["key"]), (120.0, "C major"))
        self.assertGreater(len(bp["sections"]), 2)
        self.assertEqual(bp["hook_concept"], "a chant of two words")
        self.assertLessEqual(len(bp["instrumentation"]), 6)


class LyricsFlowTests(unittest.TestCase):
    def setUp(self):
        self.p = song.parse_params({"prompt": "neon rain", "language": "en"})
        self.bp = song.plan_blueprint(self.p, None, True)

    def test_user_lyrics_are_used_as_written_and_only_scored(self):
        p = song.parse_params({"prompt": "x", "lyrics": "[Verse]\nbroken heart fire in my soul"})
        text, rep, notes = song.produce_lyrics(p, self.bp, None)
        self.assertEqual(text, "[Verse]\nbroken heart fire in my soul")
        self.assertFalse(rep["passes"])
        self.assertIn("exactly as written", notes[0])

    def test_no_lyrics_and_no_model_means_an_honest_instrumental(self):
        text, rep, notes = song.produce_lyrics(self.p, self.bp, None)
        self.assertIsNone(text)
        self.assertIn("instrumental", notes[0])

    def test_the_model_revises_until_the_rubric_passes(self):
        class Fake:
            calls = []
            def json(self, system, user, max_tokens=0):
                d = json.loads(user)
                self.calls.append(d["fix_these"])
                return {"lyrics": "[Verse]\nYou are my shining star\nBroken heart, set me free" if not d["fix_these"] else LYRICS}
        f = Fake()
        text, rep, notes = song.produce_lyrics(self.p, self.bp, f)
        self.assertEqual(text, LYRICS)
        self.assertTrue(rep["passes"])
        self.assertEqual(f.calls[0], "")
        self.assertTrue(f.calls[1])                      # the second attempt was told what to fix
        self.assertIn("rubric score", notes[-1])


class JobTests(unittest.IsolatedAsyncioTestCase):
    def make(self, env=None, **kw):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        svc = Service(self.tmp.name, env=env or {}, **kw)
        self.addCleanup(svc.store.close)
        return svc

    async def run_job(self, svc, kind, params, timeout=120, **kw):
        j = svc.scheduler.submit(kind, params, **kw)
        return await svc.scheduler.wait(j["id"], timeout)

    async def test_a_song_job_delivers_verified_audio_and_records_everything(self):
        svc = self.make()
        params = {"prompt": "neon rain over a quiet city", "genre": "synthwave", "duration_s": 14, "takes": 2, "key": "A minor", "tempo": 110, "lyrics": LYRICS}
        job = await self.run_job(svc, "song", params)
        self.assertEqual(job["state"], "done", job.get("error"))
        r = job["result"]
        self.assertEqual(r["status"], "final", r["failed_checks"])
        a = {k: svc.store.get_asset(v) for k, v in r["assets"].items()}
        self.assertEqual(set(a), {"wav", "mp3", "stems", "lrc", "report"})
        wav = a["wav"]["path"]
        s = probe(wav)["streams"][0]
        self.assertEqual((s["codec_name"], s["sample_rate"], s["channels"]), ("pcm_s24le", "48000", 2))                 # 48 kHz / 24-bit
        lufs, tp = ebur128(wav)                                                                                           # ffmpeg judges, not our own meter
        self.assertAlmostEqual(lufs, -14.0, delta=0.4)
        self.assertLessEqual(tp, -0.9)
        x, fs = wavio.read_wav(wav)
        self.assertEqual(A.clipping(x)["runs"], 0)
        self.assertLess(abs(A.tempo_bpm(x, fs)["bpm"] - 110) / 110, 0.03)
        info = wavio.read_info(wav)
        self.assertIn("AI-generated", info["ICMT"])
        self.assertIn("unsigned", json.load(open(a["report"]["path"]))["provenance"]["c2pa"])
        self.assertIn("AI-generated", probe(a["mp3"]["path"])["format"]["tags"]["comment"])
        with zipfile.ZipFile(a["stems"]["path"]) as z:
            self.assertEqual(sorted(z.namelist()), ["bass.wav", "chords.wav", "drums.wav", "lead.wav"])
        lrc = LY.parse_lrc(open(a["lrc"]["path"], encoding="utf-8").read())
        self.assertEqual(len(lrc), 8)
        self.assertEqual([t for t, _ in lrc], sorted(t for t, _ in lrc))
        meta = a["wav"]["meta"]                                                                                          # prompt, plan, seeds, models, critic scores
        self.assertEqual(meta["prompt"], params["prompt"])
        self.assertEqual(meta["plan"]["key"], "A minor")
        self.assertIn("seed", meta["seeds"])
        self.assertEqual(meta["backend"], "procedural-draft")
        self.assertGreater(meta["critic"]["score"], 0.7)
        self.assertTrue(any("instrumentals only" in n for n in r["notes"]))                                               # honest about the lyrics not being sung
        self.assertEqual([c["score"] for c in r["candidates"]], sorted((c["score"] for c in r["candidates"]), reverse=True))
        evs = svc.store.events(job["id"])
        self.assertTrue(set(STAGES) <= {e["stage"] for e in evs})
        self.assertEqual(r["critic"]["unavailable"][0]["metric"], "text_audio_alignment")
        self.assertTrue(any(u["metric"] == "lyric_match" for u in r["critic"]["unavailable"]))                            # ASR not configured: said so, not faked

    async def test_identical_requests_hit_the_cache_and_a_new_seed_is_a_different_song(self):
        svc = self.make()
        params = {"prompt": "calm piano", "duration_s": 8, "takes": 1, "seed": 11}
        first = await self.run_job(svc, "song", params)
        again = svc.scheduler.submit("song", params)
        self.assertEqual((again["state"], again["cache_hit"]), ("done", 1))
        other = await self.run_job(svc, "song", {**params, "seed": 12})
        self.assertEqual(other["cache_hit"], 0)
        a = wavio.read_wav(svc.store.get_asset(first["result"]["assets"]["wav"])["path"])[0]
        b = wavio.read_wav(svc.store.get_asset(other["result"]["assets"]["wav"])["path"])[0]
        n = min(len(a), len(b))
        self.assertGreater(float(np.mean(np.abs(a[:n] - b[:n]))), 0.01)

    async def test_a_take_that_cannot_pass_is_delivered_as_a_labelled_draft_with_the_reason(self):
        svc = self.make()
        job = await self.run_job(svc, "song", {"prompt": "x", "duration_s": 8, "takes": 2, "seed": 5, "targets": {"tempo_tol": 0.0}})
        r = job["result"]
        self.assertEqual(r["status"], "draft")
        self.assertTrue(any("tempo is" in f for f in r["failed_checks"]))
        self.assertEqual(len(r["candidates"]), 6)                                  # three rounds of two takes before giving up
        self.assertTrue(svc.store.get_asset(r["assets"]["wav"]))

    async def test_cancel_and_resume_do_not_render_finished_takes_again(self):
        svc = self.make()
        renders = []

        class Slow(song.ProceduralMusic):
            def render(self, blueprint, seed, lyrics="", prompt="", workdir=None):
                renders.append(seed); time.sleep(0.4)
                return super().render(blueprint, seed)
        svc.scheduler.extras["music"] = Slow()
        j = svc.scheduler.submit("song", {"prompt": "x", "duration_s": 8, "takes": 3, "seed": 21}, use_cache=False)
        while len(renders) < 2:                       # the first take has finished and the second has started
            await asyncio.sleep(0.05)
        svc.scheduler.cancel(j["id"])
        got = await svc.scheduler.wait(j["id"], 30)
        self.assertEqual(got["state"], "cancelled")
        done = [s for s in got["checkpoint"]["done"] if s.startswith("take-")]
        self.assertGreaterEqual(len(done), 1)
        before = len(renders)
        self.assertTrue(svc.scheduler.resume(j["id"]))
        final = await svc.scheduler.wait(j["id"], 120)
        self.assertEqual(final["state"], "done")
        for s in done:
            self.assertEqual(renders.count(int(s.split("-")[1])), 1, f"{s} was rendered again")
        self.assertGreater(len(renders), before)

    async def test_section_edit_changes_only_that_section(self):
        svc = self.make()
        song_job = await self.run_job(svc, "song", {"prompt": "x", "duration_s": 20, "takes": 1, "seed": 3, "structure": ["intro", "verse", "chorus", "outro"]})
        bp, seed = song_job["result"]["blueprint"], song_job["result"]["chosen_seed"]
        edit = await self.run_job(svc, "song_edit", {"blueprint": bp, "seed": seed, "section": "chorus", "instruction": "make the chorus bigger"})
        self.assertEqual(edit["state"], "done", edit.get("error"))
        e = edit["result"]["edit"]
        self.assertTrue(e["unchanged_outside_the_section"], e["max_change_outside"])
        self.assertGreater(e["max_change_inside"], 0.01)
        ci = [s["name"] for s in bp["sections"]].index("chorus")
        self.assertGreater(edit["result"]["blueprint"]["sections"][ci]["energy"], bp["sections"][ci]["energy"])
        self.assertIn("strings", edit["result"]["blueprint"]["sections"][ci]["extra"])
        silent = await self.run_job(svc, "song_edit", {"blueprint": bp, "seed": seed, "section": 1, "instruction": "no drums here"})
        self.assertTrue(silent["result"]["edit"]["unchanged_outside_the_section"])
        self.assertEqual(silent["result"]["blueprint"]["sections"][1]["muted"], ["drums"])
        unclear = await self.run_job(svc, "song_edit", {"blueprint": bp, "seed": seed, "section": 1, "instruction": "make it feel like autumn"})
        self.assertEqual(unclear["state"], "failed")
        self.assertIn("could not map that instruction", unclear["error"])

    async def test_master_and_analyze_jobs_work_on_uploaded_audio(self):
        svc = self.make()
        p = os.path.join(self.tmp.name, "quiet.wav")
        wavio.write_wav(p, tone(10, 48000, 0.02), 48000, 24)
        up = svc.save_upload(open(p, "rb").read(), "quiet.wav")
        self.assertEqual(up["kind"], "wav")
        m = await self.run_job(svc, "master", {"upload_id": up["upload_id"]})
        self.assertEqual((m["state"], m["result"]["status"]), ("done", "final"))
        wav = svc.store.get_asset(m["result"]["assets"]["wav"])["path"]
        lufs, tp = ebur128(wav)
        self.assertAlmostEqual(lufs, -14.0, delta=0.4)
        self.assertLessEqual(tp, -0.9)
        a = await self.run_job(svc, "analyze", {"upload_id": up["upload_id"]})
        self.assertAlmostEqual(a["result"]["loudness"]["lufs"], ebur128(p)[0], delta=0.15)
        self.assertEqual(a["result"]["clipping"]["runs"], 0)
        bad = await self.run_job(svc, "analyze", {"upload_id": "0123456789abcdef"})
        self.assertEqual(bad["state"], "failed")

    def test_uploads_are_validated(self):
        svc = self.make()
        for data, why in ((b"", "empty"), (b"MZ\x90\x00 this is an executable", "not recognised"), (b"#!/bin/sh\nrm -rf /", "not recognised")):
            with self.assertRaises(ValueError, msg=why):
                svc.save_upload(data, "x")
        ok = svc.save_upload(b"RIFF" + b"\x00" * 100, "../../etc/passwd")
        self.assertNotIn("/", ok["filename"])
        self.assertTrue(svc.resolve_upload(ok["upload_id"]).startswith(svc.upload_dir))
        for bad in ("../x", "short", "G" * 16, ""):
            with self.assertRaises(ValueError):
                svc.resolve_upload(bad)


class CommandBackendTests(unittest.IsolatedAsyncioTestCase):
    def script(self, d, body):
        p = os.path.join(d, "fake_model.py")
        open(p, "w").write("import sys, numpy as np\nsys.path.insert(0, %r)\nfrom zeros_worker.dsp import wavio\n" % os.path.join(os.path.dirname(__file__), "..") + body)
        return p

    async def test_a_configured_command_becomes_the_music_backend_and_never_sees_a_shell(self):
        with tempfile.TemporaryDirectory() as d:
            canary = os.path.join(d, "pwned")
            sc = self.script(d, "import json\nargs = dict(zip(sys.argv[1::2], sys.argv[2::2]))\nsec = float(args['--seconds'])\nt = np.arange(int(48000*sec))/48000\nx = 0.3*np.sin(2*np.pi*220*t)*(1+0.3*np.sin(2*np.pi*2*t))\nwavio.write_wav(args['--out'], np.stack([x, x], 1), 48000, 24)\nopen(args['--out'] + '.prompt', 'w').write(args['--prompt'])\n")
            env = {"ZEROS_WORKER_MUSIC_CMD": f"{sys.executable} {sc} --prompt {{prompt}} --seconds {{seconds}} --seed {{seed}} --out {{out}}", "ZEROS_WORKER_MUSIC_MODEL": "ace-step-1.5", "ZEROS_COMMERCIAL_SAFE": "1"}
            cpu = Service(os.path.join(d, "cpu"), env=env)                                    # a CPU-only machine cannot hold the model: the job fails fast and says why
            self.addCleanup(cpu.store.close)
            refused = await cpu.scheduler.wait(cpu.scheduler.submit("song", {"prompt": "x", "duration_s": 6, "takes": 1})["id"], 30)
            self.assertEqual(refused["state"], "failed")
            self.assertIn("needs 4.0 GB of VRAM; this machine has 0.0 GB (tier T0)", refused["error"])
            svc = Service(os.path.join(d, "data"), env=env, hardware=Hardware("cuda", "test gpu", 24, 1, 32, 8, "T2"))
            self.addCleanup(svc.store.close)
            self.assertEqual(svc.music.name, "command:ace-step-1.5")
            nasty = f"rain; touch {canary} $(touch {canary}) `touch {canary}` 'quote"
            j = svc.scheduler.submit("song", {"prompt": nasty, "duration_s": 6, "takes": 1, "seed": 4})
            done = await svc.scheduler.wait(j["id"], 120)
            self.assertEqual(done["state"], "done", done.get("error"))
            self.assertFalse(os.path.exists(canary), "a client-supplied prompt was interpreted by a shell")
            self.assertEqual(done["result"]["critic"]["scores"].keys() >= {"tempo", "key"}, True)
            wav = svc.store.get_asset(done["result"]["assets"]["wav"])
            self.assertEqual(wav["meta"]["models"], ["ace-step-1.5"])
            self.assertEqual(wav["meta"]["backend"], "command:ace-step-1.5")

    async def test_commercial_safe_mode_refuses_a_blocked_model_before_anything_runs(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"ZEROS_WORKER_MUSIC_CMD": "echo hi", "ZEROS_WORKER_MUSIC_MODEL": "yue", "ZEROS_COMMERCIAL_SAFE": "1"}
            svc = Service(os.path.join(d, "data"), env=env)
            self.addCleanup(svc.store.close)
            self.assertEqual(svc.music.name, "procedural-draft")
            self.assertTrue(any("blocked by Commercial-safe mode" in m for m in svc.degraded))
            self.assertTrue(svc.status()["degraded"])
            with self.assertRaises(C.ModelBlocked):
                C.CommandMusic("echo hi", "yue", REG, {"ZEROS_COMMERCIAL_SAFE": "1"})
            C.CommandMusic("echo hi", "yue", REG, {"ZEROS_COMMERCIAL_SAFE": "1", "ZEROS_COMMERCIAL_ALLOW": "yue"})        # the owner can clear it
            C.CommandMusic("echo hi", "yue", REG, {})                                                                          # and the mode off allows it

    def test_failures_say_what_went_wrong(self):
        with self.assertRaisesRegex(C.BackendError, "cannot start"):
            C.run("definitely-not-a-program {x}", {"x": "1"})
        with self.assertRaisesRegex(C.BackendError, "exit code 3"):
            C.run(f"{sys.executable} -c \"import sys; sys.stderr.write('boom'); sys.exit(3)\"", {})
        with self.assertRaisesRegex(C.BackendError, "longer than"):
            C.run(f"{sys.executable} -c \"import time; time.sleep(5)\"", {}, timeout=0.3)


if __name__ == "__main__":
    unittest.main()
